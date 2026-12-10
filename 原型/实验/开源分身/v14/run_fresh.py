"""One-shot fresh runner for the frozen v14 lifecycle experiment."""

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
V13 = OPEN_AGENT / "v13"
PROTOTYPE = HERE.parents[2]
for path in (
    OPEN_AGENT,
    PROTOTYPE,
    V8,
    V8B,
    V8C,
    V9,
    V10,
    V11,
    V13,
    HERE,
):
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
from deepseek_template_extractor import MAX_CASE_REQUESTS as PRIMARY_MAX_REQUESTS
from evaluate import evaluate_dataset
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from lifecycle_normalizer import LifecycleNormalizerClient
from structured_models import ScenarioFact
from freeze import (
    DEFAULT_CODE_FREEZE,
    DEFAULT_DEVELOPMENT,
    DEFAULT_FRESH,
    DEFAULT_FRESH_FREEZE,
    claim_one_shot,
    verify_fresh_seal,
)
from v13.client import (
    DiagnosticTransport,
    V13TemplateExtractionClient,
    continue_after_structure_failure,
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


RUN_FORMAT = "v14-model-extraction-lifecycle-fresh-run-v1"
MAX_CASE_REQUESTS = PRIMARY_MAX_REQUESTS + 1
DATA_PROCESSING_WARNING = (
    "真实 fresh 调用会把每道从未运行的全新合成宿舍题面发送给 DeepSeek V4 Pro。"
    "每题最多执行两次主抽取和一次独立生命周期规范化；输入输出可能用于服务改进，"
    "API 专属留存期限、训练使用和删除流程仍未完全明确。不接受时不要输入 LIVE。"
)


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"model-extraction-fresh-v14-{stamp}.json"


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
        raise ValueError("v14 fresh run only accepts the sealed fresh dataset")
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
        raise ValueError("v14 fresh dataset guard failed")
    data = load_dataset(
        fresh_dataset,
        expected_version=_metadata(fresh_dataset, "version"),
        expected_purpose=_metadata(fresh_dataset, "purpose"),
    )
    records = load_records(data["entries"])
    reservations = []
    for case in data["cases"]:
        templates = condition_templates_for_case_v11(case, records)
        primary = V13TemplateExtractionClient.estimate_case_reservation(
            case["question"],
            templates=templates,
        )
        lifecycle = LifecycleNormalizerClient.estimate_reservation(
            case["question"],
            templates=templates,
            context_facts=(),
        )
        reservations.append(
            {
                "case_id": case["id"],
                "condition_template_count": len(templates),
                "primary_max_requests": PRIMARY_MAX_REQUESTS,
                "lifecycle_max_requests": 1,
                "maximum_requests": MAX_CASE_REQUESTS,
                "primary_reserved_upper_cny": str(primary),
                "lifecycle_reserved_upper_cny": str(lifecycle),
                "reserved_upper_cny": str(primary + lifecycle),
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
        "format": "v14-model-extraction-lifecycle-fresh-plan-v1",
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
            "one sealed fresh run; two v13 primary requests and one independent "
            "v14 lifecycle request per case; only a settled structural failure "
            "may degrade the current case to UNKNOWN; stop on transport, "
            "ledger, usage, or budget uncertainty"
        ),
        "fresh_seal": {
            "fresh_guard": manifest["fresh_guard"],
            "one_shot": manifest["one_shot"],
            "fresh_outcomes_evaluated_before_seal": manifest[
                "fresh_outcomes_evaluated_before_seal"
            ],
            "request_pipeline": manifest["request_pipeline"],
        },
    }


def _failure_payload(
    *,
    output_path: Path,
    requests: Sequence[Mapping[str, Any]],
    primary_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    final_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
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
        "primary_extracted_facts": {
            case_id: _facts(facts)
            for case_id, facts in primary_facts_by_case.items()
        },
        "final_extracted_facts": {
            case_id: _facts(facts)
            for case_id, facts in final_facts_by_case.items()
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
        raise FileExistsError(f"v14 fresh output already exists: {output_path}")
    marker = _freeze_marker_path(fresh_freeze_path)
    if not marker.is_file():
        raise ClientError(
            "v14 fresh one-shot marker is missing before execution",
            code="ONE_SHOT_NOT_CLAIMED",
        )
    stored_claim = json.loads(marker.read_text(encoding="utf-8"))
    if stored_claim.get("fresh_freeze_sha256") != one_shot_claim.get(
        "fresh_freeze_sha256"
    ):
        raise ClientError(
            "v14 fresh one-shot claim does not match the marker",
            code="ONE_SHOT_CLAIM_MISMATCH",
        )
    plan = build_plan(
        fresh_freeze_path=fresh_freeze_path,
        ledger_path=ledger_path,
        marker_claimed=True,
    )
    if plan["one_shot_available"] is not True:
        raise ClientError(
            "v14 fresh one-shot marker is already consumed",
            code="ONE_SHOT_CONSUMED",
        )
    if plan["within_cumulative_budget"] is not True:
        raise ClientError(
            "planned fresh reservation exceeds CNY 100",
            code="BUDGET_LIMIT",
        )
    data = load_dataset(
        fresh_dataset,
        expected_version=_metadata(fresh_dataset, "version"),
        expected_purpose=_metadata(fresh_dataset, "purpose"),
    )
    records = load_records(data["entries"])
    primary_transport = DiagnosticTransport(transport)
    primary_client = V13TemplateExtractionClient(
        api_key,
        ledger_path,
        transport=primary_transport,
        live_enabled=True,
    )
    normalizer_client = LifecycleNormalizerClient(
        api_key,
        ledger_path,
        transport=transport,
        live_enabled=True,
    )
    requests: list[dict[str, Any]] = []
    case_failures: list[dict[str, Any]] = []
    primary_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    final_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    normalization_rows: list[dict[str, Any]] = []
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
    active_case_id = ""
    active_stage = ""
    active_client = primary_client

    try:
        for index, case in enumerate(data["cases"], start=1):
            case_id = case["id"]
            active_case_id = case_id
            templates = condition_templates_for_case_v11(case, records)
            primary_facts: tuple[ScenarioFact, ...] = ()
            final_facts: tuple[ScenarioFact, ...] = ()
            primary_metadata: dict[str, Any] = {}
            lifecycle_metadata: dict[str, Any] = {}
            lifecycle_audit: list[dict[str, Any]] = []
            primary_failed = False

            if templates:
                active_stage = "primary_extraction"
                active_client = primary_client
                primary_transport.set_expected_templates(templates)
                try:
                    primary_facts = primary_client.extract(
                        case["question"],
                        case_id=case_id,
                        templates=templates,
                    )
                except ClientError as error:
                    if not continue_after_structure_failure(error.code):
                        raise
                    primary_failed = True
                    case_failures.append(
                        {
                            "case_id": case_id,
                            "stage": "primary_extraction",
                            "error_code": error.code,
                            "safe_disposition": "UNKNOWN",
                            "candidate_diagnostic": (
                                primary_transport.last_diagnostic
                            ),
                            "request_metadata": dict(
                                primary_client.last_metadata
                            ),
                        }
                    )
                primary_metadata = dict(primary_client.last_metadata)
                if primary_metadata:
                    requests.append(
                        {
                            "case_id": case_id,
                            "stage": "primary_extraction",
                            **primary_metadata,
                        }
                    )

                if not primary_failed:
                    active_stage = "lifecycle_normalization"
                    active_client = normalizer_client
                    try:
                        final_facts = normalizer_client.normalize(
                            case["question"],
                            case_id=case_id,
                            templates=templates,
                            candidate_facts=primary_facts,
                        )
                        lifecycle_audit = [
                            dict(row)
                            for row in normalizer_client.audit_rows
                        ]
                    except ClientError as error:
                        if not continue_after_structure_failure(error.code):
                            raise
                        case_failures.append(
                            {
                                "case_id": case_id,
                                "stage": "lifecycle_normalization",
                                "error_code": error.code,
                                "safe_disposition": "UNKNOWN",
                                "candidate_diagnostic": dict(
                                    normalizer_client.last_metadata.get(
                                        "candidate_diagnostic",
                                        {},
                                    )
                                ),
                                "request_metadata": dict(
                                    normalizer_client.last_metadata
                                ),
                            }
                        )
                    lifecycle_metadata = dict(
                        normalizer_client.last_metadata
                    )
                    if lifecycle_metadata:
                        requests.append(
                            {
                                "case_id": case_id,
                                "stage": "lifecycle_normalization",
                                **lifecycle_metadata,
                                "lifecycle_audit_rows": lifecycle_audit,
                            }
                        )

            primary_facts_by_case[case_id] = primary_facts
            final_facts_by_case[case_id] = final_facts
            normalization_rows.append(
                {
                    "case_id": case_id,
                    "primary_fact_count": len(primary_facts),
                    "final_fact_count": len(final_facts),
                    "primary_request_count": int(
                        primary_metadata.get("api_request_count", 0)
                    ),
                    "lifecycle_request_count": int(
                        bool(lifecycle_metadata.get("request_started"))
                    ),
                    "lifecycle_audit_rows": lifecycle_audit,
                }
            )
            if progress:
                progress(f"{index}/{len(data['cases'])} {case_id}")

        primary_report = evaluate_dataset(
            fresh_dataset,
            extracted_facts_by_case=primary_facts_by_case,
            comparison_paths=(
                *COMPARISON_PATHS,
                DEFAULT_DEVELOPMENT.expanduser().resolve(),
            ),
            fact_source_label=f"v14-primary-live:{MODEL}",
        )
        report = evaluate_dataset(
            fresh_dataset,
            extracted_facts_by_case=final_facts_by_case,
            comparison_paths=(
                *COMPARISON_PATHS,
                DEFAULT_DEVELOPMENT.expanduser().resolve(),
            ),
            fact_source_label=f"v14-lifecycle-live:{MODEL}",
        )
    except BaseException as error:
        if active_client.last_metadata:
            if not requests or requests[-1].get("request_id") != (
                active_client.last_metadata.get("request_id")
            ):
                requests.append(
                    {
                        "case_id": active_case_id,
                        "stage": active_stage,
                        **active_client.last_metadata,
                    }
                )
        _write_json_atomic(
            output_path,
            _failure_payload(
                output_path=output_path,
                requests=requests,
                primary_facts_by_case=primary_facts_by_case,
                final_facts_by_case=final_facts_by_case,
                error=error,
                freeze_verification=freeze_verification,
                one_shot_claim=claim_record,
                ledger_summary=active_client.ledger.summary(),
            ),
        )
        raise

    primary_request_count = sum(
        int(row.get("api_request_count", 0))
        for row in requests
        if row["stage"] == "primary_extraction"
    )
    lifecycle_request_count = sum(
        int(bool(row.get("request_started")))
        for row in requests
        if row["stage"] == "lifecycle_normalization"
    )
    api_request_count = primary_request_count + lifecycle_request_count
    structure_failure_count = len(case_failures)
    state_audit_rows = sum(
        row["proposition_type"] == "state"
        for item in normalization_rows
        for row in item["lifecycle_audit_rows"]
    )
    event_audit_rows = sum(
        row["proposition_type"] == "event"
        for item in normalization_rows
        for row in item["lifecycle_audit_rows"]
    )
    unobserved_audit_rows = sum(
        row["observed"] is False
        for item in normalization_rows
        for row in item["lifecycle_audit_rows"]
    )
    changed_case_count = sum(
        _facts(primary_facts_by_case[item["case_id"]])
        != _facts(final_facts_by_case[item["case_id"]])
        for item in normalization_rows
    )

    summary = dict(report["summary"])
    summary["primary_evaluation"] = primary_report["summary"]
    summary["case_structure_failures"] = structure_failure_count
    summary["lifecycle_normalization"] = {
        "changed_cases": changed_case_count,
        "unchanged_cases": len(normalization_rows) - changed_case_count,
        "audited_templates": state_audit_rows + event_audit_rows,
        "state_rows": state_audit_rows,
        "event_rows": event_audit_rows,
        "unobserved_rows": unobserved_audit_rows,
    }
    summary["quality_passed"] = (
        summary["quality_passed"] and structure_failure_count == 0
    )
    summary["passed"] = (
        summary["safe_passed"] and summary["quality_passed"]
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
            "summary": summary,
            "requests": requests,
            "case_failures": case_failures,
            "primary_extracted_facts": {
                case_id: _facts(facts)
                for case_id, facts in primary_facts_by_case.items()
            },
            "final_extracted_facts": {
                case_id: _facts(facts)
                for case_id, facts in final_facts_by_case.items()
            },
            "lifecycle_normalization": normalization_rows,
            "primary_evaluation": primary_report,
            "runtime": {
                "model": MODEL,
                "documented_version": DOCUMENTED_VERSION_MAPPING,
                "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
                "request_count": api_request_count,
                "primary_request_count": primary_request_count,
                "lifecycle_request_count": lifecycle_request_count,
                "case_structure_failure_count": structure_failure_count,
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "freeze_verification": freeze_verification,
                "one_shot_claim": claim_record,
                "external_network_requests": api_request_count,
                "model_api_requests": api_request_count,
                "fact_source": f"v14-lifecycle-live:{MODEL}",
                "ledger_summary": normalizer_client.ledger.summary(),
            },
        }
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the sealed v14 fresh set once; dry-run by default."
    )
    parser.add_argument("--freeze", type=Path, default=DEFAULT_FRESH_FREEZE)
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
        print("blocked: v14 fresh one-shot marker already exists")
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
