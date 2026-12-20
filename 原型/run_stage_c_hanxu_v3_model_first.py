"""Model-first live entry bound to Han Xu's confirmed v3 profile.

The underlying Stage C runner receives a buffered result list, so displayed
answers never go to the terminal. Each displayed answer is persisted atomically
under local AppData; the project tree and run log contain metadata only.
"""

from __future__ import annotations

import argparse
import getpass
from pathlib import Path

from local_reranker import LocalRetrievalUnavailable, load_local_retrieval_provider
from retrieval import VectorRetrievalUnavailable
import run_stage_c as stagec
import run_stage_c_hanxu_v3 as profile_run
import stage_c_formal_eval_hanxu_v3_model_first as contract


def execute_live(
    questions: list[dict[str, str]],
    api_key: str,
    ledger_path: Path,
    profile: Path,
    *,
    manifest_path: Path,
    marker_path: Path,
    answers_path: Path,
    embedding_provider=None,
):
    manifest_sha256 = contract.base._sha256(manifest_path)
    marker = contract.read_owned_marker(
        marker_path,
        manifest_sha256=manifest_sha256,
    )
    archive = contract.ModelAnswerArchive(
        answers_path,
        manifest_sha256=manifest_sha256,
        marker_claimed_at=str(marker["claimed_at"]),
    )
    summary = profile_run.run_live_for_profile(
        questions,
        api_key,
        ledger_path,
        profile,
        embedding_provider=embedding_provider,
        run_log_path=contract.default_run_log_path(),
        buffered_results=archive,
    )
    archive.finalize(summary)
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "韩旭 v3 模型先答入口；默认只显示计划，不读取画像或凭据"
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
        help="必须同时具备有效的模型先答冻结清单和已占用一次性标记",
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
    parser.add_argument(
        "--answers",
        type=Path,
        default=contract.default_answer_archive_path(),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.live and not args.preflight:
        retrieval_mode = "keyword" if args.keyword_retrieval else "vector"
        print(
            "mode=dry-run planned=20 reserve=0 requests=0 profile_reads=0 "
            "answer_files=0 model_answers_exposed=no "
            f"profile_owner={contract.PROFILE_OWNER} "
            f"profile_version={contract.PROFILE_VERSION} "
            f"retrieval_mode={retrieval_mode} model_loaded=no"
        )
        return 0

    profile = contract.profile_contract.profile_path()
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    answers_path = contract._outside_project(
        args.answers, label="模型回答封存",
    )
    if args.live:
        contract.verify_manifest(manifest_path)
        contract.read_owned_marker(
            marker_path,
            manifest_path=manifest_path,
        )
        temporary = answers_path.with_suffix(answers_path.suffix + ".tmp")
        if answers_path.exists() or temporary.exists():
            raise FileExistsError(f"模型回答封存或临时文件已存在：{answers_path}")
    profile_details = contract.profile_contract.validate_profile(profile)
    questions = stagec.read_questions(contract.profile_contract.question_path())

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
            summary = profile_run.read_preflight_for_profile(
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
        preflight = profile_run.read_preflight_for_profile(
            questions,
            profile,
            embedding_provider=embedding_provider,
        )
    except VectorRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}", flush=True)
        return 2
    stagec._print_preflight_summary(preflight)
    if not preflight.callable_questions:
        print("live_status=stopped reason=no_callable_questions", flush=True)
        return 1
    print(
        f"profile_owner={contract.PROFILE_OWNER} "
        f"profile_version={contract.PROFILE_VERSION} "
        f"profile_entries={profile_details['entry_count']} "
        f"confirmed_entries={profile_details['confirmed_entry_count']}",
        flush=True,
    )
    print(stagec.live_confirmation_summary(embedding_mode))
    print(
        "输出顺序：模型先完成两套匿名回答并封存在本机；"
        "韩旭完成自己的私人作答前，不显示或发送模型回答。"
    )
    if input("已复核并接受以上运行条件及数据条款？输入 LIVE 继续： ") != "LIVE":
        raise RuntimeError("未确认 live 前置条件；未发起请求")
    api_key = getpass.getpass("DeepSeek API Key (hidden input): ")
    if not api_key:
        raise RuntimeError("未提供 API Key；未发起请求")
    summary = execute_live(
        questions,
        api_key,
        stagec._appdata_dir() / "stage_c_budget_ledger.json",
        profile,
        manifest_path=manifest_path,
        marker_path=marker_path,
        answers_path=answers_path,
        embedding_provider=embedding_provider,
    )
    print(
        f"model_answers_status={'complete' if summary.completed_questions == 20 else 'incomplete'} "
        f"model_answers_archive={answers_path} "
        "participant_answers_read=no",
        flush=True,
    )
    return summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
