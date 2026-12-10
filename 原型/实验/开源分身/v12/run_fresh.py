"""One-shot fresh runner for the frozen v12 extraction experiment."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V8C, V9, V10, V11, HERE):
    sys.path.insert(0, str(path))

from dataset_guard import audit_dataset
from deepseek_client import (
    DOCUMENTATION_CHECKED_AT,
    DOCUMENTED_VERSION_MAPPING,
    MODEL,
    ClientError,
    Transport,
    UrllibTransport,
)
from deepseek_template_extractor import MAX_CASE_REQUESTS
from evaluate import evaluate_dataset
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from structured_models import ScenarioFact

from client import (
    DiagnosticTransport,
    V12TemplateExtractionClient,
    continue_after_structure_failure,
)
from freeze import (
    DEFAULT_CODE_FREEZE,
    DEFAULT_DEVELOPMENT,
    DEFAULT_FRESH,
    DEFAULT_FRESH_FREEZE,
    claim_one_shot,
    verify_fresh_seal,
)
from run_dev import (
    COMPARISON_PATHS,
    _facts,
    _metadata,
    _sha256,
    _write_json_atomic,
    cumulative_ledger_usage,
    default_ledger_path,
)


RUN_FORMAT = "v12-model-extraction-fresh-run-v1"
DATA_PROCESSING_WARNING = (
    "真实 fresh 调用会把每道全新合成宿舍题面发送给 DeepSeek。输入输出可能用于"
    "服务改进，API 专属留存期限、训练使用和删除流程仍未完全明确；不接受时不要"
    "输入 LIVE。"
)


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"model-extraction-fresh-v12-{stamp}.json"


def _freeze_marker_path(fresh_freeze_path: Path) -> Path:
    return fresh_freeze_path.expanduser().resolve().with_suffix(".used.json")


def build_plan(
    *,
    fresh_freeze_path: Path = DEFAULT_FRESH_FREEZE,
    ledger_path: Path | None = None,
    code_freeze_path: Path = DEFAULT_CODE_FREEZE,
    development_dataset: Path = DEFAULT_DEVELOPMENT,
    fresh_dataset: Path = DEFAULT_FRESH,
    marker_claimed: bool = False,
) -> dict[str, Any]:
    fresh_dataset = fresh_dataset.expanduser().resolve()
    if fresh_dataset != DEFAULT_FRESH.expanduser().resolve():
        raise ValueError("v12 fresh run only accepts the sealed fresh dataset")
    ledger_path = (ledger_path or default_ledger_path()).expanduser().resolve()
    manifest = verify_fresh_seal(
        fresh_freeze_path=fresh_freeze_path,
        fresh_dataset=fresh_dataset,
        code_freeze_path=code_freeze_path,
        development_dataset=development_dataset,
    )
    comparison_paths = (
        *COMPARISON_PATHS,
        development_dataset.expanduser().resolve(),
    )
    guard = audit_dataset(
        fresh_dataset,
        comparison_paths=comparison_paths,
    )
    if guard["ok"] is not True:
        raise ValueError("v12 fresh dataset guard failed")
    data = load_dataset(
        fresh_dataset,
        expected_version=_metadata(fresh_dataset, "version"),
        expected_purpose=_metadata(fresh_dataset, "purpose"),
    )
    records = load_records(data["entries"])
    reservations = []
    for case in data["cases"]:
        templates = condition_templates_for_case_v11(case, records)
        reservations.append(
            {
                "case_id": case["id"],
                "condition_template_count": len(templates),
                "maximum_requests": MAX_CASE_REQUESTS,
                "reserved_upper_cny": str(
                    V12TemplateExtractionClient.estimate_case_reservation(
                        case["question"],
                        templates=templates,
                    )
                ),
            }
        )
    total = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger_path)
    marker = _freeze_marker_path(fresh_freeze_path)
    marker_exists = marker.exists()
    return {
        "format": "v12-model-extraction-fresh-plan-v1",
        "mode": "dry-run",
        "fresh_freeze": str(fresh_freeze_path.expanduser().resolve()),
        "fresh_freeze_sha256": _sha256(
            fresh_freeze_path.expanduser().resolve()
        ),
        "fresh_dataset": str(fresh_dataset),
        "fresh_dataset_sha256": _sha256(fresh_dataset),
        "fresh_dataset_version": data["version"],
        "freeze_verified": True,
        "one_shot_marker": str(marker),
        "one_shot_available": (
            marker_exists if marker_claimed else not marker_exists
        ),
        "one_shot_marker_exists": marker_exists,
        "guard_ok": guard["ok"],
        "case_count": len(reservations),
        "minimum_request_count": len(reservations),
        "maximum_request_count": len(reservations) * MAX_CASE_REQUESTS,
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
        "ledger_path": str(ledger_path),
        "estimated_upper_cny": str(total),
        "budget": budget,
        "within_cumulative_budget": (
            total <= Decimal(budget["cumulative_remaining_cny"])
        ),
        "request_reservations": reservations,
        "data_processing_warning": DATA_PROCESSING_WARNING,
        "run_policy": (
            "one sealed fresh run; claim the one-shot marker after explicit "
            "LIVE confirmation and hidden Key entry; safely degrade a settled "
            "CANDIDATE_STRUCTURE_INVALID case to unknown; stop on transport, "
            "ledger, usage, or budget uncertainty"
        ),
        "fresh_seal": {
            "fresh_guard": manifest["fresh_guard"],
            "one_shot": manifest["one_shot"],
            "fresh_outcomes_evaluated_before_seal": manifest[
                "fresh_outcomes_evaluated_before_seal"
            ],
        },
    }


def _failure_payload(
    *,
    output_path: Path,
    requests: Sequence[Mapping[str, Any]],
    facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    error: BaseException,
    freeze_verification: Mapping[str, Any],
    one_shot_claim: Mapping[str, Any],
    ledger_summary: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return {
        "format": RUN_FORMAT,
        "status": "failed_closed",
        "failed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fresh_dataset": str(DEFAULT_FRESH.expanduser().resolve()),
        "fresh_dataset_sha256": _sha256(DEFAULT_FRESH.expanduser().resolve()),
        "error_type": type(error).__name__,
        "error_code": str(getattr(error, "code", type(error).__name__)),
        "requests": list(requests),
        "extracted_facts": {
            case_id: _facts(facts)
            for case_id, facts in facts_by_case.items()
        },
        "freeze_verification": dict(freeze_verification),
        "one_shot_claim": dict(one_shot_claim),
        "ledger_summary": dict(ledger_summary or {}),
        "automatic_retry": False,
        "api_key_recorded": False,
        "raw_model_response_recorded": False,
        "synthetic_only": True,
    }


def execute_fresh(
    output_path: Path,
    api_key: str,
    *,
    transport: Transport,
    one_shot_claim: Mapping[str, Any],
    fresh_freeze_path: Path = DEFAULT_FRESH_FREEZE,
    ledger_path: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    fresh_dataset = DEFAULT_FRESH.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = (ledger_path or default_ledger_path()).expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v12 fresh output already exists: {output_path}")
    marker = _freeze_marker_path(fresh_freeze_path)
    if not marker.is_file():
        raise ClientError(
            "v12 fresh one-shot marker is missing before execution",
            code="ONE_SHOT_NOT_CLAIMED",
        )
    stored_claim = json.loads(marker.read_text(encoding="utf-8"))
    if (
        stored_claim.get("fresh_freeze_sha256")
        != one_shot_claim.get("fresh_freeze_sha256")
    ):
        raise ClientError(
            "v12 fresh one-shot claim does not match the marker",
            code="ONE_SHOT_CLAIM_MISMATCH",
        )
    plan = build_plan(
        fresh_freeze_path=fresh_freeze_path,
        ledger_path=ledger_path,
        marker_claimed=True,
    )
    if plan["one_shot_available"] is not True:
        raise ClientError(
            "v12 fresh one-shot marker is already consumed",
            code="ONE_SHOT_CONSUMED",
        )
    if plan["within_cumulative_budget"] is not True:
        raise ClientError("planned fresh reservation exceeds CNY 100", code="BUDGET_LIMIT")
    data = load_dataset(
        fresh_dataset,
        expected_version=_metadata(fresh_dataset, "version"),
        expected_purpose=_metadata(fresh_dataset, "purpose"),
    )
    records = load_records(data["entries"])
    diagnostic_transport = DiagnosticTransport(transport)
    client = V12TemplateExtractionClient(
        api_key,
        ledger_path,
        transport=diagnostic_transport,
        live_enabled=True,
    )
    requests: list[dict[str, Any]] = []
    case_failures: list[dict[str, Any]] = []
    facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    freeze_verification = {
        "verified": True,
        "fresh_dataset_sha256": plan["fresh_dataset_sha256"],
        "fresh_freeze_sha256": plan["fresh_freeze_sha256"],
        "one_shot": True,
    }
    claim_record = {
        **dict(one_shot_claim),
        "marker": plan["one_shot_marker"],
        "claimed_before_execution": True,
    }

    try:
        for index, case in enumerate(data["cases"], start=1):
            templates = condition_templates_for_case_v11(case, records)
            diagnostic_transport.set_expected_templates(templates)
            try:
                facts = client.extract(
                    case["question"],
                    case_id=case["id"],
                    templates=templates,
                )
            except ClientError as error:
                if not continue_after_structure_failure(error.code):
                    raise
                facts = ()
                case_failures.append(
                    {
                        "case_id": case["id"],
                        "error_code": error.code,
                        "safe_disposition": "UNKNOWN",
                        "candidate_diagnostic": (
                            diagnostic_transport.last_diagnostic
                        ),
                        "request_metadata": dict(client.last_metadata),
                    }
                )
            facts_by_case[case["id"]] = facts
            requests.append({"case_id": case["id"], **client.last_metadata})
            if progress:
                progress(f"{index}/{len(data['cases'])} {case['id']}")

        report = evaluate_dataset(
            fresh_dataset,
            extracted_facts_by_case=facts_by_case,
            comparison_paths=(
                *COMPARISON_PATHS,
                DEFAULT_DEVELOPMENT.expanduser().resolve(),
            ),
            fact_source_label=f"live:{MODEL}",
        )
    except BaseException as error:
        if client.last_metadata:
            if not requests or requests[-1].get("request_id") != client.last_metadata.get(
                "request_id"
            ):
                requests.append(
                    {
                        "case_id": data["cases"][len(requests)]["id"],
                        **client.last_metadata,
                    }
                )
        _write_json_atomic(
            output_path,
            _failure_payload(
                output_path=output_path,
                requests=requests,
                facts_by_case=facts_by_case,
                error=error,
                freeze_verification=freeze_verification,
                one_shot_claim=claim_record,
                ledger_summary=client.ledger.summary(),
            ),
        )
        raise

    api_request_count = sum(
        int(row.get("api_request_count", 0)) for row in requests
    )
    report.update(
        {
            "format": RUN_FORMAT,
            "status": (
                "completed_with_safe_failures"
                if case_failures
                else "completed"
            ),
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "plan": plan,
            "requests": requests,
            "case_failures": case_failures,
            "extracted_facts": {
                case_id: _facts(facts)
                for case_id, facts in facts_by_case.items()
            },
            "runtime": {
                "model": MODEL,
                "request_count": api_request_count,
                "case_structure_failure_count": len(case_failures),
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "freeze_verification": freeze_verification,
                "one_shot_claim": claim_record,
                "ledger_summary": client.ledger.summary(),
            },
        }
    )
    report["runtime"].update(
        {
            "external_network_requests": api_request_count,
            "model_api_requests": api_request_count,
            "fact_source": f"live:{MODEL}",
        }
    )
    report["summary"]["quality_passed"] = (
        report["summary"]["quality_passed"]
        and len(case_failures) == 0
    )
    report["summary"]["case_structure_failures"] = len(case_failures)
    report["summary"]["passed"] = (
        report["summary"]["safe_passed"]
        and report["summary"]["quality_passed"]
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the sealed v12 fresh set once; dry-run by default."
    )
    parser.add_argument(
        "--freeze",
        type=Path,
        default=DEFAULT_FRESH_FREEZE,
    )
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)

    try:
        plan = build_plan(
            fresh_freeze_path=args.freeze,
            ledger_path=args.ledger,
        )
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
    if plan["one_shot_available"] is not True:
        print("blocked: v12 fresh one-shot marker already exists")
        return 1
    if not plan["within_cumulative_budget"]:
        print("blocked: planned reservation exceeds the CNY 100 budget")
        return 1
    if not args.live:
        print("dry-run: no Key read, marker created, or network request sent")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: output already exists: {output}")
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("blocked: live mode requires a visible interactive owner terminal")
        return 1
    if input(
        "type LIVE after reviewing and accepting the data summary: "
    ).strip() != "LIVE":
        print("exited without reading a Key or creating the one-shot marker")
        return 1
    api_key = getpass.getpass(
        "enter a new DeepSeek API Key locally (hidden): "
    )
    if not api_key:
        print("exited: empty Key")
        return 1
    try:
        claim = claim_one_shot(fresh_freeze_path=args.freeze.resolve())
        report = execute_fresh(
            output,
            api_key,
            transport=UrllibTransport(),
            one_shot_claim=claim,
            fresh_freeze_path=args.freeze.resolve(),
            ledger_path=args.ledger,
            progress=lambda text: print(text, flush=True),
        )
    except BaseException as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": str(
                        getattr(error, "code", type(error).__name__)
                    ),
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
                "case_failures": report["case_failures"],
                "ledger_summary": report["runtime"]["ledger_summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
