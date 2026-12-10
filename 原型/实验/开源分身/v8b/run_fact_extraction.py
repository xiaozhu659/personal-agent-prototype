"""Dry-run-first v8b DeepSeek scene-fact extraction experiment."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(HERE))

from ablation import (
    condition_templates_for_case,
    data_purpose,
    data_version,
    extract_case_facts,
    run_ablation,
)
from dataset_guard import audit_dataset
from deepseek_client import (
    BUDGET_CNY,
    DOCUMENTATION_CHECKED_AT,
    DOCUMENTED_VERSION_MAPPING,
    MODEL,
    BudgetLedger,
    ClientError,
    Transport,
)
from deepseek_fact_extractor import DeepSeekFactExtractionClient
from experiment import load_dataset
from freeze_preflight import RETIRED_COMPARISON_PATHS
from structured_models import ScenarioFact, load_atomic_records


DEFAULT_DATASET = HERE / "cases" / "effect_first_dev_v8b.json"
RUN_FORMAT = "effect-first-fact-extraction-v8b-run-v1"
DATA_PROCESSING_WARNING = (
    "真实调用会把每道合成宿舍题面发送给 DeepSeek。输入输出可能用于服务改进，"
    "API 专属留存期限、训练使用和删除流程仍未完全明确；不接受时不要输入 LIVE。"
)


class FixedHighSupportReviewer:
    """Synthetic control that isolates fact extraction from reviewer variance."""

    def score_claim(self, claim: str, evidence: str) -> float:
        del claim, evidence
        return 0.99


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    return _appdata_dir() / "v8b_fact_extraction_budget_ledger.json"


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"fact-extraction-dev-v8b-live-{stamp}.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _standard_ledger_usage(path: Path) -> Decimal:
    summary = BudgetLedger(path).summary()
    status = summary.get("status")
    if status == "not_created":
        return Decimal(0)
    if status != "ready":
        raise ClientError(
            "已有费用台账不可安全读取；已阻止调用",
            code="LEDGER_NOT_READY",
        )
    try:
        spent = Decimal(summary["spent_cny"])
        reserved = Decimal(summary["reserved_cny"])
    except Exception:
        raise ClientError("费用台账金额无效；已阻止调用", code="LEDGER_INVALID") from None
    if (
        not spent.is_finite()
        or not reserved.is_finite()
        or spent < 0
        or reserved < 0
    ):
        raise ClientError("费用台账金额无效；已阻止调用", code="LEDGER_INVALID")
    return spent + reserved


def _open_pilot_ledger_usage(path: Path) -> Decimal:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or state.get("blocked"):
            raise ValueError
        amounts = [
            Decimal(state[key])
            for key in ("base_spent_cny", "spent_cny", "reserved_cny")
        ]
    except Exception:
        raise ClientError(
            "开源分身试运行台账不可安全读取；已阻止调用",
            code="LEDGER_NOT_READY",
        ) from None
    if any(not amount.is_finite() or amount < 0 for amount in amounts):
        raise ClientError("费用台账金额无效；已阻止调用", code="LEDGER_INVALID")
    return sum(amounts, Decimal(0))


def cumulative_ledger_usage(
    ledger_path: Path,
    *,
    appdata: Path | None = None,
) -> dict[str, str]:
    """Count all known project ledgers without double-counting the pilot base."""
    appdata = (appdata or _appdata_dir()).expanduser().resolve()
    stage_c = appdata / "stage_c_budget_ledger.json"
    open_pilot = appdata / "open_agent_pilot_budget_ledger.json"
    real_profile = appdata / "real_profile_pilot_budget_ledger.json"
    retrieval_judge = appdata / "retrieval_judge_budget_ledger.json"
    target = ledger_path.expanduser().resolve()

    if open_pilot.is_file():
        base_path = open_pilot
        base_usage = _open_pilot_ledger_usage(open_pilot)
        addons = (real_profile, retrieval_judge, target)
    else:
        base_path = stage_c
        base_usage = _standard_ledger_usage(stage_c)
        addons = (real_profile, retrieval_judge, target)

    counted = {base_path.resolve()}
    components = {
        str(base_path.resolve()): str(base_usage),
    }
    cumulative = base_usage
    for path in addons:
        resolved = path.expanduser().resolve()
        if resolved in counted:
            continue
        amount = _standard_ledger_usage(resolved)
        components[str(resolved)] = str(amount)
        cumulative += amount
        counted.add(resolved)
    return {
        "cumulative_used_cny": str(cumulative),
        "cumulative_remaining_cny": str(
            max(Decimal(0), BUDGET_CNY - cumulative)
        ),
        "components": components,
    }


def build_plan(dataset_path: Path, ledger_path: Path) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    guard = audit_dataset(
        dataset_path,
        comparison_paths=RETIRED_COMPARISON_PATHS,
    )
    dataset = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(dataset["entries"])
    records_by_id = {record.id: record for record in records}
    reservations = [
        {
            "case_id": case["id"],
            "condition_template_count": len(
                condition_templates_for_case(case, records_by_id)
            ),
            "reserved_upper_cny": str(
                DeepSeekFactExtractionClient.estimate_reservation(
                    case["question"],
                    templates=condition_templates_for_case(
                        case,
                        records_by_id,
                    ),
                )
            ),
        }
        for case in dataset["cases"]
    ]
    total_upper = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger_path)
    remaining = Decimal(budget["cumulative_remaining_cny"])
    return {
        "format": "effect-first-fact-extraction-v8b-plan-v1",
        "mode": "dry-run",
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": dataset["version"],
        "guard_ok": guard["ok"],
        "request_count": len(reservations),
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
        "ledger_path": str(ledger_path),
        "estimated_upper_cny": str(total_upper),
        "budget": budget,
        "within_cumulative_budget": total_upper <= remaining,
        "request_reservations": reservations,
        "data_processing_warning": DATA_PROCESSING_WARNING,
        "run_policy": (
            "one request per scene; stop on first failure; no automatic retry"
        ),
    }


def _fact_row(fact: ScenarioFact) -> dict[str, Any]:
    return asdict(fact)


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    if temp.exists():
        raise FileExistsError(f"temporary output already exists: {temp}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temp, path)


def _failure_payload(
    *,
    dataset_path: Path,
    ledger_path: Path,
    output_path: Path,
    started_at: str,
    completed_requests: Sequence[Mapping[str, Any]],
    facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    templates_by_case: Mapping[str, Sequence[Mapping[str, Any]]],
    stage: str,
    error: BaseException,
) -> dict[str, Any]:
    error_code = getattr(error, "code", type(error).__name__)
    return {
        "format": RUN_FORMAT,
        "status": "failed_closed",
        "started_at": started_at,
        "failed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stage": stage,
        "error_type": type(error).__name__,
        "error_code": str(error_code),
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "ledger_path": str(ledger_path),
        "output_path": str(output_path),
        "completed_request_count": len(completed_requests),
        "requests": list(completed_requests),
        "condition_templates": {
            case_id: [dict(template) for template in templates]
            for case_id, templates in templates_by_case.items()
        },
        "extracted_facts": {
            case_id: [_fact_row(fact) for fact in facts]
            for case_id, facts in facts_by_case.items()
        },
        "automatic_retry": False,
        "api_key_recorded": False,
        "raw_model_response_recorded": False,
        "synthetic_only": True,
    }


def execute_fact_extraction(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    reviewer: Any | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run all planned synthetic cases once; persist sanitized progress on failure."""
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v8b output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path)
    if not plan["within_cumulative_budget"]:
        raise ClientError(
            "计划预留费用超过人民币 100 元累计上限",
            code="BUDGET_LIMIT",
        )
    dataset = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(dataset["entries"])
    records_by_id = {record.id: record for record in records}
    client = DeepSeekFactExtractionClient(
        api_key,
        ledger_path,
        transport=transport,
        live_enabled=True,
    )
    reviewer = reviewer or FixedHighSupportReviewer()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    requests: list[dict[str, Any]] = []
    facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    templates_by_case: dict[str, list[dict[str, Any]]] = {}

    for index, case in enumerate(dataset["cases"], start=1):
        case_id = case["id"]
        templates = condition_templates_for_case(case, records_by_id)
        templates_by_case[case_id] = list(templates)
        try:
            facts = extract_case_facts(
                client,
                case["question"],
                case_id=case_id,
                templates=templates,
            )
        except BaseException as error:
            if client.last_metadata:
                requests.append(
                    {
                        "case_id": case_id,
                        **dict(client.last_metadata),
                    }
                )
            failure = _failure_payload(
                dataset_path=dataset_path,
                ledger_path=ledger_path,
                output_path=output_path,
                started_at=started_at,
                completed_requests=requests,
                facts_by_case=facts_by_case,
                templates_by_case=templates_by_case,
                stage="fact_extraction",
                error=error,
            )
            _write_json_atomic(output_path, failure)
            raise
        facts_by_case[case_id] = facts
        requests.append(
            {
                "case_id": case_id,
                **dict(client.last_metadata),
            }
        )
        if progress:
            progress(f"{index}/{len(dataset['cases'])} {case_id}")

    try:
        report = run_ablation(
            dataset_path,
            extracted_facts_by_case=facts_by_case,
            reviewer=reviewer,
            fact_source_label=f"live:{MODEL}",
        )
    except BaseException as error:
        failure = _failure_payload(
            dataset_path=dataset_path,
            ledger_path=ledger_path,
            output_path=output_path,
            started_at=started_at,
            completed_requests=requests,
            facts_by_case=facts_by_case,
            templates_by_case=templates_by_case,
            stage="postprocessing",
            error=error,
        )
        _write_json_atomic(output_path, failure)
        raise

    report.update(
        {
            "format": RUN_FORMAT,
            "status": "completed",
            "started_at": started_at,
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "plan": plan,
            "fact_extraction_runtime": {
                "model": MODEL,
                "documented_version": DOCUMENTED_VERSION_MAPPING,
                "request_count": len(requests),
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "synthetic_only": True,
                "claim_reviewer": type(reviewer).__name__,
                "claim_reviewer_not_independent_model_evidence": True,
                "ledger_summary": client.ledger.summary(),
            },
            "requests": requests,
            "condition_templates": templates_by_case,
            "extracted_facts": {
                case_id: [_fact_row(fact) for fact in facts]
                for case_id, facts in facts_by_case.items()
            },
        }
    )
    report["runtime"].update(
        {
            "external_network_requests": len(requests),
            "model_api_requests": len(requests),
            "fact_source": f"live:{MODEL}",
            "claim_reviewer": type(reviewer).__name__,
            "second_independent_model_used": False,
        }
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v8b DeepSeek scene-fact extraction with dry-run default."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--freeze",
        type=Path,
        help="Frozen one-shot manifest; required for a non-development live run.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="owner-operated only; requires visible LIVE confirmation and hidden key",
    )
    args = parser.parse_args(argv)

    try:
        if args.live and (
            args.dataset.resolve() != DEFAULT_DATASET.resolve()
            and args.freeze is None
        ):
            raise ValueError(
                "non-development live runs require a verified freeze manifest"
            )
        if args.freeze is not None:
            from fresh_freeze import verify_freeze

            verify_freeze(args.freeze.resolve(), args.dataset.resolve())
        plan = build_plan(args.dataset, args.ledger)
        if args.freeze is not None:
            plan["freeze_verification"] = {
                "verified": True,
                "freeze": str(args.freeze.resolve()),
            }
    except Exception as error:
        print(
            json.dumps(
                {
                    "mode": "blocked",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "error_message": str(error)[:500],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if not plan["within_cumulative_budget"]:
        print("已阻止：计划预留费用超过人民币 100 元累计上限。")
        return 1
    if not args.live:
        print("dry-run：未读取 Key，未创建费用台账，未发起网络请求。")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"已阻止：输出文件已存在，不覆盖：{output}")
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("已阻止：live 模式必须在负责人可见的本机交互终端运行。")
        return 1
    if input("负责人读完摘要并接受数据处理不确定性后输入 LIVE：").strip() != "LIVE":
        print("已退出；没有读取 Key，也没有请求。")
        return 1
    api_key = getpass.getpass("在本机输入新的 DeepSeek API Key（隐藏输入）：")
    if not api_key:
        print("已退出；Key 为空。")
        return 1

    from deepseek_client import UrllibTransport

    try:
        report = execute_fact_extraction(
            args.dataset,
            output,
            args.ledger,
            api_key,
            transport=UrllibTransport(),
            progress=lambda text: print(text, flush=True),
        )
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "output": str(output),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(output),
                "summary": report["summary"],
                "ledger_summary": report["fact_extraction_runtime"][
                    "ledger_summary"
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
