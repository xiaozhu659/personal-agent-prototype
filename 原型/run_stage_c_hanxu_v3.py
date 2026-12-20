"""Stage C entry bound to Han Xu's confirmed v3 profile.

Live mode refuses to start unless the matching Han Xu v3 manifest verifies and
its dedicated one-shot marker has already been claimed. It never reads
participant answers or reserve questions.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import getpass
from pathlib import Path

from local_reranker import LocalRetrievalUnavailable, load_local_retrieval_provider
from retrieval import VectorRetrievalUnavailable
import run_stage_c as stagec
import stage_c_formal_eval_hanxu_v3 as contract


@contextmanager
def _profile_override(profile: Path):
    original = stagec.FROZEN_V1
    stagec.FROZEN_V1 = profile
    try:
        yield
    finally:
        stagec.FROZEN_V1 = original


def read_preflight_for_profile(
    questions: list[dict[str, str]],
    profile: Path,
    *,
    embedding_provider=None,
):
    with stagec.frozen_readonly_copy(profile) as profile_entries:
        return stagec.preflight_questions(
            questions,
            profile_entries,
            embedding_provider=embedding_provider,
        )


def run_live_for_profile(
    questions: list[dict[str, str]],
    api_key: str,
    ledger_path: Path,
    profile: Path,
    *,
    order_factory=stagec.blind_pair_order,
    embedding_provider=None,
    run_log_path: Path | None = None,
    reveal_conditions: bool = False,
    buffered_results: list[dict[str, str]] | None = None,
):
    with _profile_override(profile):
        return stagec.run_live(
            questions,
            api_key,
            ledger_path,
            order_factory=order_factory,
            embedding_provider=embedding_provider,
            run_log_path=run_log_path or contract.default_run_log_path(),
            reveal_conditions=reveal_conditions,
            buffered_results=buffered_results,
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "韩旭 v3 画像的 Stage C 入口；默认仅输出 dry-run 计划"
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--preflight",
        action="store_true",
        help="只读预检；不读取凭据、不发起外部请求",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="必须同时具备有效的专用冻结清单和已占用一次性标记",
    )
    retrieval = parser.add_mutually_exclusive_group()
    retrieval.add_argument(
        "--keyword-retrieval",
        action="store_true",
        help="显式使用关键词基线而不是默认本地 Qwen 检索",
    )
    retrieval.add_argument(
        "--local-embeddings",
        action="store_true",
        help="兼容别名；本地 Qwen 嵌入与重排本来就是默认模式",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=contract.DEFAULT_MANIFEST,
    )
    parser.add_argument(
        "--marker",
        type=Path,
        default=contract.default_marker_path(),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.live and not args.preflight:
        retrieval_mode = "keyword" if args.keyword_retrieval else "vector"
        print(
            "mode=dry-run planned=20 reserve=0 requests=0 profile_reads=0 "
            "answer_files=0 "
            f"profile_owner={contract.PROFILE_OWNER} "
            f"profile_version={contract.PROFILE_VERSION} "
            f"retrieval_mode={retrieval_mode} model_loaded=no"
        )
        return 0

    profile = contract.profile_path()
    if args.live:
        manifest_path = args.manifest.resolve()
        contract.verify_manifest(manifest_path)
        contract.read_owned_marker(
            args.marker.resolve(),
            manifest_path=manifest_path,
        )
    profile_contract = contract.validate_profile(profile)
    questions = stagec.read_questions(contract.question_path())

    embedding_provider = None
    if args.keyword_retrieval:
        embedding_mode = "关键词检索（显式基线）"
    else:
        try:
            embedding_provider = load_local_retrieval_provider()
        except LocalRetrievalUnavailable as error:
            print(f"local_retrieval=unavailable reason={error}", flush=True)
            return 2
        embedding_mode = (
            "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索"
        )
    print(
        f"retrieval_mode={'vector' if embedding_provider is not None else 'keyword'} "
        f"provider={embedding_mode}",
        flush=True,
    )

    if args.preflight:
        try:
            summary = read_preflight_for_profile(
                questions,
                profile,
                embedding_provider=embedding_provider,
            )
        except VectorRetrievalUnavailable as error:
            print(f"local_retrieval=unavailable reason={error}", flush=True)
            return 2
        stagec._print_preflight_summary(summary)
        return 0 if summary.callable_questions else 1

    if not stagec.external_settings_disabled(
        stagec._appdata_dir() / "profile.sqlite3"
    ):
        raise RuntimeError("正式应用外部许可缺失、开启或无法只读核实；停止")
    try:
        summary = read_preflight_for_profile(
            questions,
            profile,
            embedding_provider=embedding_provider,
        )
    except VectorRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}", flush=True)
        return 2
    stagec._print_preflight_summary(summary)
    if not summary.callable_questions:
        print("live_status=stopped reason=no_callable_questions", flush=True)
        return 1
    print(
        f"profile_owner={contract.PROFILE_OWNER} "
        f"profile_version={contract.PROFILE_VERSION} "
        f"profile_entries={profile_contract['entry_count']} "
        f"confirmed_entries={profile_contract['confirmed_entry_count']}",
        flush=True,
    )
    print(stagec.live_confirmation_summary(embedding_mode))
    if input("已复核并接受以上运行条件及数据条款？输入 LIVE 继续： ") != "LIVE":
        raise RuntimeError("未确认 live 前置条件；未发起请求")
    api_key = getpass.getpass("DeepSeek API Key (hidden input): ")
    if not api_key:
        raise RuntimeError("未提供 API Key；未发起请求")
    summary = run_live_for_profile(
        questions,
        api_key,
        stagec._appdata_dir() / "stage_c_budget_ledger.json",
        profile,
        embedding_provider=embedding_provider,
        run_log_path=contract.default_run_log_path(),
    )
    return summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
