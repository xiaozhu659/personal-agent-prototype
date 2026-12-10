"""Dry-run-first runner for the synthetic retrieval-judge development path."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import re
from pathlib import Path

from deepseek_client import (
    BUDGET_CNY, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    INPUT_USD_PER_MILLION, MODEL, OUTPUT_USD_PER_MILLION, RESERVE_MULTIPLIER,
    USD_TO_CNY_CEILING, BudgetLedger, ClientError,
)
from local_reranker import LocalRetrievalUnavailable, load_local_retrieval_provider
from profile_fields import SCENE, SENSITIVITIES, Entry
from retrieval import VectorRetrievalUnavailable, recall_semantic_candidates
from retrieval_judge import (
    DeepSeekRetrievalJudge, JUDGE_MAX_CANDIDATES, JUDGE_MAX_OUTPUT_TOKENS,
    JudgeAdapterError, build_judge_payload, judge_candidates,
    judge_request_upper_cost,
)
from run_stage_c import _appdata_dir, external_settings_disabled


HERE = Path(__file__).resolve().parent
DEFAULT_DATASET = (
    HERE / "实验" / "开源分身" / "cases" / "reranker_retrieval_dev_v4.json"
)
STAGE_BUDGET_CNY = Decimal("20")
JUDGE_FIELDS = (
    "question",
    "candidates[].id",
    "candidates[].status",
    "candidates[].category",
    "candidates[].condition",
    "candidates[].content",
)


class RetrievalJudgeRunError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PlannedCase:
    case_id: str
    question: str
    expected_ids: tuple[str, ...]
    candidates: tuple[Entry, ...]
    active_condition: str
    seed: int
    payload: dict
    request_bytes: int
    upper_cny: Decimal


@dataclass(frozen=True)
class LedgerSnapshot:
    stage_used_cny: Decimal
    cumulative_used_cny: Decimal
    stage_remaining_cny: Decimal
    cumulative_remaining_cny: Decimal


def _load_dataset(path: Path) -> dict:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ValueError("dataset does not exist")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("synthetic_only") is not True:
        raise ValueError("dataset must be explicitly synthetic-only")
    if data.get("purpose") not in {
        "reranker_development_diagnostic_only",
        "reranker_validation_once_v4_only",
    }:
        raise ValueError("dataset purpose is invalid for the judge runner")
    entries = data.get("entries")
    cases = data.get("cases")
    if not isinstance(entries, list) or not entries or not isinstance(cases, list) or not cases:
        raise ValueError("dataset entries and cases are required")
    entry_ids = [row.get("id") for row in entries if isinstance(row, dict)]
    case_ids = [row.get("id") for row in cases if isinstance(row, dict)]
    if (
        len(entry_ids) != len(entries)
        or not all(
            isinstance(identifier, str)
            and re.fullmatch(r"R[A-Z0-9]+-E\d+", identifier)
            for identifier in entry_ids
        )
        or len(entry_ids) != len(set(entry_ids))
    ):
        raise ValueError("entry IDs are invalid")
    if (
        len(case_ids) != len(cases)
        or not all(
            isinstance(identifier, str)
            and re.fullmatch(r"R[A-Z0-9]+-Q\d+", identifier)
            for identifier in case_ids
        )
        or len(case_ids) != len(set(case_ids))
    ):
        raise ValueError("case IDs are invalid")
    known_ids = set(entry_ids)
    for row in entries:
        if (
            not all(
                isinstance(row.get(key), str) and row[key]
                for key in ("id", "content", "category", "status")
            )
            or not isinstance(row.get("condition"), str)
            or row.get("sensitivity", "低") not in SENSITIVITIES
        ):
            raise ValueError("entry fields are invalid")
    for case in cases:
        expected = case.get("expected_ids")
        if (
            not isinstance(case.get("question"), str)
            or not case["question"].strip()
            or not isinstance(expected, list)
            or not all(isinstance(identifier, str) for identifier in expected)
            or not set(expected).issubset(known_ids)
            or not isinstance(case.get("category", "全部"), str)
            or not isinstance(case.get("status", "全部"), str)
            or not isinstance(case.get("active_condition", ""), str)
        ):
            raise ValueError("case fields are invalid")
    return data | {"_path": path}


def _entry(row: dict) -> Entry:
    return Entry(
        id=row["id"],
        content=row["content"],
        category=row["category"],
        status=row["status"],
        source_type="合成资料",
        source_ref=row["id"],
        recorded_at=row.get("recorded_at", ""),
        scene=row.get("scene", SCENE),
        condition=row["condition"],
        confidence=row.get("confidence", "中"),
        sensitivity=row.get("sensitivity", "低"),
        last_confirmed_at=row.get("last_confirmed_at", ""),
        source_scope="仅本次虚构检索判定运行",
    )


def _seed(case_id: str) -> int:
    digest = hashlib.sha256(case_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % (2**31)


def _candidate_bytes(entry: Entry) -> int:
    row = {
        "id": entry.id,
        "status": entry.status,
        "category": entry.category,
        "condition": entry.condition,
        "content": entry.content,
    }
    return len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _preview_candidates(entries: list[Entry], case: dict) -> list[Entry]:
    category = case.get("category", "全部")
    status = case.get("status", "全部")
    eligible = [
        entry for entry in _judge_sendable_entries(entries)
        if entry.scene in ("通用", SCENE)
        and (category == "全部" or entry.category == category)
        and (status == "全部" or entry.status == status)
    ]
    eligible.sort(key=lambda entry: (-_candidate_bytes(entry), entry.id))
    return eligible[:JUDGE_MAX_CANDIDATES]


def _judge_sendable_entries(entries: list[Entry]) -> list[Entry]:
    return [entry for entry in entries if entry.sensitivity != "高"]


def _planned_case(case: dict, candidates: list[Entry]) -> PlannedCase:
    seed = _seed(case["id"])
    payload, _ordered = build_judge_payload(
        case["question"], candidates, seed=seed,
    )
    request_bytes, upper_cny = judge_request_upper_cost(payload)
    return PlannedCase(
        case_id=case["id"],
        question=case["question"],
        expected_ids=tuple(case["expected_ids"]),
        candidates=tuple(candidates),
        active_condition=case.get("active_condition", ""),
        seed=seed,
        payload=payload,
        request_bytes=request_bytes,
        upper_cny=upper_cny,
    )


def _preview_batch(entries: list[Entry], cases: list[dict]) -> tuple[list[PlannedCase], list[str]]:
    planned = []
    skipped = []
    for case in cases:
        candidates = _preview_candidates(entries, case)
        if not candidates:
            skipped.append(case["id"])
            continue
        planned.append(_planned_case(case, candidates))
    return planned, skipped


def _actual_batch(
    entries: list[Entry], cases: list[dict], provider,
) -> tuple[list[PlannedCase], list[str]]:
    sendable_entries = _judge_sendable_entries(entries)
    planned = []
    skipped = []
    for case in cases:
        _eligible, recalled, _trace = recall_semantic_candidates(
            sendable_entries,
            case["question"],
            provider,
            scene=SCENE,
            category=case.get("category", "全部"),
            status=case.get("status", "全部"),
            active_condition=case.get("active_condition", ""),
            condition_gate=False,
        )
        candidates = [entry for entry, _score in recalled]
        if not candidates:
            skipped.append(case["id"])
            continue
        planned.append(_planned_case(case, candidates))
    return planned, skipped


def _ledger_amount(path: Path) -> Decimal:
    summary = BudgetLedger(path).summary()
    status = summary.get("status")
    if status == "not_created":
        return Decimal(0)
    if status != "ready":
        raise RetrievalJudgeRunError(
            "existing ledger is not safely readable",
            code="LEDGER_NOT_READY",
        )
    try:
        spent = Decimal(summary["spent_cny"])
        reserved = Decimal(summary["reserved_cny"])
    except Exception:
        raise RetrievalJudgeRunError(
            "existing ledger amounts are invalid",
            code="LEDGER_INVALID",
        ) from None
    if (
        not spent.is_finite()
        or not reserved.is_finite()
        or spent < 0
        or reserved < 0
    ):
        raise RetrievalJudgeRunError(
            "existing ledger amounts are invalid",
            code="LEDGER_INVALID",
        )
    return spent + reserved


def _pilot_ledger_amount(path: Path) -> Decimal:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or state.get("blocked"):
            raise ValueError
        values = [
            Decimal(state[key])
            for key in ("base_spent_cny", "spent_cny", "reserved_cny")
        ]
    except Exception:
        raise RetrievalJudgeRunError(
            "open pilot ledger is not safely readable",
            code="LEDGER_NOT_READY",
        ) from None
    if any(not value.is_finite() or value < 0 for value in values):
        raise RetrievalJudgeRunError(
            "open pilot ledger amounts are invalid",
            code="LEDGER_INVALID",
        )
    return sum(values, Decimal(0))


def _ledger_snapshot(stage_ledger: Path, appdata: Path) -> LedgerSnapshot:
    stage_ledger = stage_ledger.expanduser().resolve()
    appdata = appdata.expanduser().resolve()
    stage_c_ledger = appdata / "stage_c_budget_ledger.json"
    pilot_ledger = appdata / "open_agent_pilot_budget_ledger.json"
    real_profile_ledger = appdata / "real_profile_pilot_budget_ledger.json"

    stage_used = _ledger_amount(stage_ledger)
    if pilot_ledger.is_file():
        # The pilot's base amount already includes the legacy Stage C spend.
        cumulative = _pilot_ledger_amount(pilot_ledger)
        base_ledger = pilot_ledger
    else:
        cumulative = _ledger_amount(stage_c_ledger)
        base_ledger = stage_c_ledger

    counted = {base_ledger.resolve()}
    for path in (real_profile_ledger, stage_ledger):
        resolved = path.resolve()
        if resolved in counted:
            continue
        cumulative += _ledger_amount(resolved)
        counted.add(resolved)

    return LedgerSnapshot(
        stage_used_cny=stage_used,
        cumulative_used_cny=cumulative,
        stage_remaining_cny=max(Decimal(0), STAGE_BUDGET_CNY - stage_used),
        cumulative_remaining_cny=max(Decimal(0), BUDGET_CNY - cumulative),
    )


def _check_budget(snapshot: LedgerSnapshot, estimate_cny: Decimal) -> None:
    if estimate_cny > snapshot.stage_remaining_cny:
        raise RetrievalJudgeRunError(
            "planned upper cost exceeds the 20 CNY stage limit",
            code="BUDGET_STAGE_LIMIT",
        )
    if estimate_cny > snapshot.cumulative_remaining_cny:
        raise RetrievalJudgeRunError(
            "planned upper cost exceeds the 100 CNY cumulative limit",
            code="BUDGET_CUMULATIVE_LIMIT",
        )


def _settle_pending_judge_reservation(ledger_path: Path) -> dict | None:
    ledger = BudgetLedger(ledger_path)
    if ledger.summary().get("status") != "pending_reconciliation":
        return None
    return ledger.settle_pending_at_reserved_upper()


def _total_upper(plans: list[PlannedCase]) -> Decimal:
    return sum((plan.upper_cny for plan in plans), Decimal(0))


def _print_dry_run(
    dataset: dict, plans: list[PlannedCase], skipped: list[str],
) -> None:
    print(
        "mode=dry-run "
        f"dataset={dataset['_path'].name} "
        f"planned_requests={len(plans)} "
        f"skipped_cases={len(skipped)} "
        f"candidate_limit={JUDGE_MAX_CANDIDATES} "
        f"estimated_upper_cny={_total_upper(plans):.6f} "
        "fields=question,candidates[].id,candidates[].status,"
        "candidates[].category,candidates[].condition,candidates[].content "
        "model_loaded=no profile_reads=0 api_requests=0 network_requests=0"
    )


def live_confirmation_summary(
    dataset: dict, plans: list[PlannedCase], snapshot: LedgerSnapshot,
) -> str:
    return "\n".join((
        "检索判定真实调用前检查（以下为当前实际参数）",
        f"模型别名：{MODEL}",
        f"官方文档映射（{DOCUMENTATION_CHECKED_AT}）：{DOCUMENTED_VERSION_MAPPING}",
        f"官方英文页峰时价格：输入未命中缓存 ${INPUT_USD_PER_MILLION}/百万 token，"
        f"输出 ${OUTPUT_USD_PER_MILLION}/百万 token",
        "预算换算：按 1 美元 = "
        f"{USD_TO_CNY_CEILING} 元、{RESERVE_MULTIPLIER} 倍预留估算；"
        f"输出上限 {JUDGE_MAX_OUTPUT_TOKENS} token/请求",
        f"数据集：{dataset['_path'].name}（synthetic_only=true）",
        f"计划请求数：{len(plans)}；预计保守上限：人民币 {_total_upper(plans):.6f} 元",
        f"阶段独立上限：人民币 {STAGE_BUDGET_CNY:.2f} 元（待负责人确认）",
        f"累计硬上限：人民币 {BUDGET_CNY} 元",
        f"本阶段台账已用：人民币 {snapshot.stage_used_cny:.6f} 元；"
        f"剩余 {snapshot.stage_remaining_cny:.6f} 元",
        f"已核实累计台账占用：人民币 {snapshot.cumulative_used_cny:.6f} 元；"
        f"剩余 {snapshot.cumulative_remaining_cny:.6f} 元",
        "将发送字段：" + "、".join(JUDGE_FIELDS) + "；每题最多 8 条候选。",
        "不会发送 expected_ids、题目标签、真实画像、画像数据库内容、队友答案或评分正文。",
        "数据条款不确定性：DeepSeek API 专属留存期限、删除流程及是否用于模型改进仍未完全核实；"
        "“Improve the model for everyone”退出设置是否适用于 API 未核实。",
        "若不接受上述条件，请退出，不输入 LIVE。",
    ))


def _append_safe_log(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _entry_status_refs(entries: list[Entry], ids) -> list[dict]:
    selected = set(ids)
    return [
        {"id": entry.id, "status": entry.status}
        for entry in entries
        if entry.id in selected
    ]


def _safe_case_record(plan: PlannedCase, result, adapter_metadata: dict) -> dict:
    candidate_ids = [entry.id for entry in plan.candidates]
    accepted_ids = list(result.accepted_ids)
    gap_ids = list(result.gap_ids)
    expected = set(plan.expected_ids)
    recalled = set(candidate_ids)
    accepted = set(accepted_ids)
    decision_codes = result.metadata()["judge_decision_codes"]
    return {
        "event": "judge_case",
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "question_id": plan.case_id,
        "expected_ids": list(plan.expected_ids),
        "candidate_ids": candidate_ids,
        "candidate_entries": _entry_status_refs(
            list(plan.candidates), candidate_ids,
        ),
        "accepted_ids": accepted_ids,
        "accepted_entries": _entry_status_refs(
            list(plan.candidates), accepted_ids,
        ),
        "gap_routed_ids": gap_ids,
        "gap_entries": _entry_status_refs(
            list(plan.candidates), gap_ids,
        ),
        "recall_missed_ids": sorted(expected - recalled),
        "acceptance_missed_ids": sorted((expected & recalled) - accepted),
        "false_positive_ids": sorted(accepted - expected),
        "exact": accepted == expected,
        "judge_code": result.code,
        "judge_seed": result.seed,
        "judge_jointly_sufficient": result.jointly_sufficient,
        "judge_fallback_required": result.fallback_required,
        "judge_format_valid": result.format_valid,
        "judge_valid_judgment_count": result.valid_judgment_count,
        "judge_legacy_fallback_allowed": result.legacy_fallback_allowed,
        "judge_decision_codes": decision_codes,
        "prompt_tokens": adapter_metadata.get("prompt_tokens"),
        "completion_tokens": adapter_metadata.get("completion_tokens"),
        "request_state": adapter_metadata.get("request_state", ""),
        "candidate_status": adapter_metadata.get("candidate_status", ""),
        "failure_code": adapter_metadata.get("failure_code", ""),
        "adapter_format_valid": adapter_metadata.get("judge_format_valid"),
        "adapter_valid_judgment_count": adapter_metadata.get(
            "judge_valid_judgment_count",
        ),
    }


def _acceptance_metrics(records: list[dict]) -> dict:
    multi = [record for record in records if len(record["expected_ids"]) >= 2]
    exact_multi = sum(record["exact"] for record in multi)
    return {
        "cases": len(records),
        "exact_cases": sum(record["exact"] for record in records),
        "recall_missed_items": sum(
            len(record["recall_missed_ids"]) for record in records
        ),
        "acceptance_missed_items": sum(
            len(record["acceptance_missed_ids"]) for record in records
        ),
        "false_acceptance_cases": sum(
            bool(record["false_positive_ids"]) for record in records
        ),
        "false_acceptance_items": sum(
            len(record["false_positive_ids"]) for record in records
        ),
        "gap_routed_cases": sum(
            bool(record["gap_routed_ids"]) for record in records
        ),
        "gap_routed_items": sum(
            len(record["gap_routed_ids"]) for record in records
        ),
        "multi_evidence": {
            "reported": len(multi) >= 5,
            "case_count": len(multi),
            "exact_cases": exact_multi,
            "pass_rate": (
                round(exact_multi / len(multi), 6)
                if len(multi) >= 5 else None
            ),
        },
    }


def _evaluation_summary(records: list[dict]) -> dict:
    format_valid = [
        record for record in records
        if record.get("judge_format_valid") is True
    ]
    format_failed = [
        record for record in records
        if record.get("judge_format_valid") is not True
    ]
    partial = [
        record for record in format_failed
        if record.get("judge_legacy_fallback_allowed") is False
        and record.get("judge_code") != "JUDGE_TECHNICAL_FAILURE"
    ]
    failure_codes: dict[str, int] = {}
    for record in format_failed:
        code = record.get("judge_code", "")
        if isinstance(code, str) and code:
            failure_codes[code] = failure_codes.get(code, 0) + 1
    return {
        **_acceptance_metrics(records),
        "format": {
            "cases": len(records),
            "valid_cases": len(format_valid),
            "failed_cases": len(format_failed),
            "pass_rate": (
                round(len(format_valid) / len(records), 6) if records else None
            ),
        },
        "format_valid_metrics": _acceptance_metrics(format_valid),
        "judge_failures": {
            "cases": len(format_failed),
            "by_judge_code": dict(sorted(failure_codes.items())),
        },
        "partial_recovery": {
            "cases": len(partial),
            "accepted_evidence_cases": sum(
                bool(record.get("accepted_ids")) for record in partial
            ),
        },
    }


def _run_batch(
    plans: list[PlannedCase], adapter, log_path: Path,
) -> tuple[list[dict], dict]:
    records = []
    for plan in plans:
        try:
            result = judge_candidates(
                plan.question,
                list(plan.candidates),
                adapter,
                active_condition=plan.active_condition,
                seed=plan.seed,
                partial_recovery=True,
            )
        except JudgeAdapterError as error:
            metadata = getattr(adapter, "last_metadata", {})
            detail = getattr(error, "detail", "")
            if not detail and isinstance(metadata, dict):
                detail = metadata.get("response_diagnostic", "")
            print(
                f"{plan.case_id} judge_error={error.code} "
                f"diagnostic={detail or 'unavailable'}",
                flush=True,
            )
            raise
        metadata = getattr(adapter, "last_metadata", {})
        metadata = metadata if isinstance(metadata, dict) else {}
        record = _safe_case_record(plan, result, metadata)
        _append_safe_log(log_path, record)
        records.append(record)
        print(
            f"{plan.case_id} judge_code={result.code} "
            f"accepted={len(result.accepted_ids)} "
            f"gaps={len(result.gap_ids)}",
            flush=True,
        )
    return records, _evaluation_summary(records)


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Retrieval judge runner; dry-run is the default",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="local planning only")
    mode.add_argument("--live", action="store_true",
                      help="owner-confirmed real judge calls")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--limit", type=int,
        help="use only the first N cases for budget-limited diagnostics",
    )
    args = parser.parse_args(argv)

    try:
        dataset = _load_dataset(args.dataset)
        if args.limit is not None and args.limit < 1:
            raise ValueError("case limit must be positive")
        cases = (
            dataset["cases"]
            if args.limit is None
            else dataset["cases"][:args.limit]
        )
        entries = [_entry(row) for row in dataset["entries"]]
        appdata = _appdata_dir()
        ledger_path = (
            args.ledger.expanduser().resolve()
            if args.ledger is not None
            else appdata / "retrieval_judge_budget_ledger.json"
        )

        if not args.live:
            preview, skipped = _preview_batch(entries, cases)
            _print_dry_run(dataset, preview, skipped)
            return 0

        if not external_settings_disabled(appdata / "profile.sqlite3"):
            raise RetrievalJudgeRunError(
                "formal application external settings are not verified closed",
                code="SETTINGS_NOT_CLOSED",
            )

        preview, preview_skipped = _preview_batch(entries, cases)
        settled = _settle_pending_judge_reservation(ledger_path)
        if settled is not None:
            print(
                "pending_reconciliation=settled_at_reserved_upper "
                f"amount_cny={settled['settled_cny']} "
                f"code={settled['error_code']}",
                flush=True,
            )
        snapshot = _ledger_snapshot(ledger_path, appdata)
        _check_budget(snapshot, _total_upper(preview))
        print(live_confirmation_summary(dataset, preview, snapshot), flush=True)
        if input("已复核并接受以上运行条件及数据条款？输入 LIVE 继续：").strip() != "LIVE":
            print("live_status=cancelled api_requests=0")
            return 1

        try:
            provider = load_local_retrieval_provider()
        except LocalRetrievalUnavailable as error:
            print(f"local_retrieval=unavailable reason={error}", flush=True)
            return 2
        plans, skipped = _actual_batch(entries, cases, provider)
        if not plans:
            print("live_status=stopped reason=no_candidates api_requests=0")
            return 1
        snapshot = _ledger_snapshot(ledger_path, appdata)
        estimate = _total_upper(plans)
        _check_budget(snapshot, estimate)
        print(
            f"local_retrieval=ready model_loaded=yes planned_requests={len(plans)} "
            f"skipped_cases={len(skipped) + len(preview_skipped)} "
            f"estimated_upper_cny={estimate:.6f}",
            flush=True,
        )

        api_key = getpass.getpass("DeepSeek API Key (hidden input): ")
        if not api_key:
            print("live_status=stopped reason=missing_api_key api_requests=0")
            return 1
        adapter = DeepSeekRetrievalJudge(
            api_key,
            ledger_path,
            live_enabled=True,
            partial_recovery=True,
        )
        log_path = appdata / "retrieval_judge_v4_runs.jsonl"
        records, evaluation = _run_batch(plans, adapter, log_path)
        report_path = (
            args.output.expanduser().resolve()
            if args.output is not None
            else appdata / "retrieval_judge_v4_results.json"
        )
        report = {
            "dataset": dataset["_path"].name,
            "dataset_version": dataset.get("version", ""),
            "purpose": dataset.get("purpose", ""),
            "synthetic_only": True,
            "planned_requests": len(plans),
            "skipped_cases": skipped,
            "estimated_upper_cny": f"{estimate:.6f}",
            "actual_ledger": BudgetLedger(ledger_path).summary(),
            "runtime": {
                "model": MODEL,
                "model_loaded": True,
                "external_network_requests": len(records),
                "profile_reads": 0,
            },
            "evaluation": evaluation,
            "cases": records,
        }
        _write_report(report_path, report)
        print(
            f"run_status=completed cases={len(records)} "
            f"report={report_path} log={log_path}"
        )
        return 0
    except RetrievalJudgeRunError as error:
        print(f"run_status=stopped reason={error.code}")
        return 1
    except (JudgeAdapterError, ClientError) as error:
        code = getattr(error, "code", "CLIENT_ERROR")
        print(f"run_status=stopped reason={code}")
        return 1
    except VectorRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}")
        return 2
    except KeyboardInterrupt:
        print("run_status=stopped reason=INTERRUPTED_PENDING")
        return 130
    except (OSError, ValueError, json.JSONDecodeError):
        print("run_status=stopped reason=RUNTIME_ERROR")
        return 1
    except Exception:
        print("run_status=stopped reason=RUNTIME_ERROR")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
