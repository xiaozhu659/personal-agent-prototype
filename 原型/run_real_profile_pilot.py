"""Owner-operated qualitative pilot using the frozen real profile."""

from __future__ import annotations

import argparse
from collections import Counter
import getpass
from pathlib import Path

from core import STAGE_C_PREFLIGHT_CALLABLE, stage_c_pair_preflight
from local_reranker import LocalRetrievalUnavailable, load_local_retrieval_provider
from profile_fields import SCENE
from retrieval import VectorRetrievalUnavailable
from run_stage_c import (
    CATEGORIES, FROZEN_V1, PreflightSummary, ReadOnlyEvaluationStore, _PREFLIGHT_REASON_ORDER,
    _appdata_dir, _print_preflight_summary, external_settings_disabled, frozen_readonly_copy,
    live_confirmation_summary, run_live,
)


ROOT = Path(__file__).resolve().parents[1]
PILOT_QUESTIONS = ROOT / "评测" / "真实画像小样" / "题目-v1.md"
PILOT_QUESTION_COUNT = 5
PILOT_TAG = "真实画像小样"


def read_pilot_questions(path: Path = PILOT_QUESTIONS) -> list[dict[str, str]]:
    questions = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line in source:
            if not line.startswith("| P"):
                continue
            row = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(row) == 4:
                questions.append({
                    "id": row[0],
                    "category": row[1],
                    "text": row[2],
                    "tag": row[3],
                })
    expected_ids = [f"P{i:02}" for i in range(1, PILOT_QUESTION_COUNT + 1)]
    if [question["id"] for question in questions] != expected_ids:
        raise ValueError("真实画像小样必须按顺序包含 P01-P05")
    if any(
        question["category"] != CATEGORIES[index]
        or question["tag"] != PILOT_TAG
        or not question["text"]
        for index, question in enumerate(questions)
    ):
        raise ValueError("真实画像小样字段无效")
    return questions


def _print_questions(questions: list[dict[str, str]]) -> None:
    for question in questions:
        print(f"{question['id']} [{question['category']}] {question['text']}")


def _read_preflight(
    questions: list[dict[str, str]], *, embedding_provider,
) -> tuple[PreflightSummary, dict[str, str]]:
    if not FROZEN_V1.is_file():
        raise RuntimeError("冻结画像 v1 不存在；停止")
    print("local_preflight=start profile_read=readonly", flush=True)
    with frozen_readonly_copy(FROZEN_V1) as profile_entries:
        reasons = {}
        for question in questions:
            print(f"{question['id']} local_preflight=running", flush=True)
            stores = {
                "甲": ReadOnlyEvaluationStore([], point4_live=True),
                "乙": ReadOnlyEvaluationStore(profile_entries, point4_live=True),
            }
            reasons[question["id"]] = stage_c_pair_preflight(
                stores, question["text"], scene=SCENE,
                embedding_provider=embedding_provider,
            )
            print(f"{question['id']} local_preflight=done", flush=True)
    counts = Counter(reasons.values())
    summary = PreflightSummary(
        total_questions=len(questions),
        callable_questions=counts[STAGE_C_PREFLIGHT_CALLABLE],
        local_takeover_questions=len(questions) - counts[STAGE_C_PREFLIGHT_CALLABLE],
        reason_counts={reason: counts[reason] for reason in _PREFLIGHT_REASON_ORDER},
    )
    return summary, reasons


def _print_preflight_reasons(reasons: dict[str, str]) -> None:
    for question_id, reason in reasons.items():
        print(
            f"{question_id} preflight_route="
            f"{'callable' if reason == STAGE_C_PREFLIGHT_CALLABLE else reason}"
        )


def _print_buffered_results(
    questions: list[dict[str, str]], results: list[dict[str, str]],
) -> None:
    by_question: dict[str, dict[str, dict[str, str]]] = {}
    for result in results:
        by_question.setdefault(result["question_id"], {})[result["condition"]] = result

    print("\n================ 真实画像小样集中结果 ================", flush=True)
    for question in questions:
        print(
            f"\n{question['id']} [{question['category']}] {question['text']}",
            flush=True,
        )
        for condition, fallback_label in (
            ("甲", "甲-无画像"),
            ("乙", "乙-有画像"),
        ):
            result = by_question.get(question["id"], {}).get(condition)
            if result is None:
                print(f"[{fallback_label}] 未生成（本次运行提前停止）", flush=True)
            else:
                print(f"[{result['label']}] {result['answer']}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="真实画像定性小样；不读取留出答案，不用于正式评分",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="显示五道小样题，不读取画像")
    mode.add_argument("--preflight", action="store_true",
                      help="只读画像并运行本地 Qwen 预检，不调用外部模型")
    mode.add_argument("--live", action="store_true",
                      help="负责人本机确认条款并隐藏输入 Key 后运行")
    args = parser.parse_args(argv)

    if args.list:
        _print_questions(read_pilot_questions())
        return 0
    if not args.preflight and not args.live:
        print(
            f"mode=real-profile-pilot-dry-run questions={PILOT_QUESTION_COUNT} "
            "requests=0 profile_reads=0 answer_files=0 model_loaded=no"
        )
        return 0

    if args.live and not external_settings_disabled(_appdata_dir() / "profile.sqlite3"):
        raise RuntimeError("正式应用外部许可缺失、开启或无法只读核实；停止")

    questions = read_pilot_questions()
    try:
        embedding_provider = load_local_retrieval_provider()
    except LocalRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}", flush=True)
        return 2
    print(
        "retrieval_mode=vector "
        "provider=Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索"
        " local_models=loaded"
    )
    try:
        summary, reasons = _read_preflight(questions, embedding_provider=embedding_provider)
    except VectorRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}", flush=True)
        return 2
    _print_preflight_reasons(reasons)
    _print_preflight_summary(summary)
    if args.preflight:
        return 0 if summary.callable_questions else 1
    if not summary.callable_questions:
        print("live_status=stopped reason=no_callable_questions", flush=True)
        return 1

    print("真实画像小样：5 道非留出题 × 无画像/有画像两条件，最多 10 次请求。")
    print("答复正文只显示在当前终端；运行日志只保存题号、条件、依据编号/状态和结果元数据。")
    print(live_confirmation_summary())
    if input("已复核并接受以上运行条件及数据条款？输入 LIVE 继续： ") != "LIVE":
        raise RuntimeError("未确认 live 前置条件；未发起请求")
    api_key = getpass.getpass("DeepSeek API Key (hidden input): ")
    if not api_key:
        raise RuntimeError("未提供 API Key；未发起请求")

    buffered_results: list[dict[str, str]] = []
    print("live_output=deferred answers=all_at_end", flush=True)
    run_summary = run_live(
        questions,
        api_key,
        _appdata_dir() / "real_profile_pilot_budget_ledger.json",
        embedding_provider=embedding_provider,
        run_log_path=_appdata_dir() / "real_profile_pilot_runs.jsonl",
        reveal_conditions=True,
        buffered_results=buffered_results,
    )
    _print_buffered_results(questions, buffered_results)
    return run_summary.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
