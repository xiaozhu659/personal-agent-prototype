"""Dry-run-first v14 primary extraction and lifecycle normalization."""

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
OPEN_AGENT = HERE.parent
V5 = OPEN_AGENT / "v5"
V6 = OPEN_AGENT / "v6"
V7 = OPEN_AGENT / "v7"
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
V12 = OPEN_AGENT / "v12"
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
    V12,
    V13,
    HERE,
):
    sys.path.insert(0, str(path))

from dataset_guard import audit_dataset
from deepseek_client import (
    BUDGET_CNY,
    DOCUMENTATION_CHECKED_AT,
    DOCUMENTED_VERSION_MAPPING,
    MODEL,
    BudgetLedger,
    ClientError,
    Transport,
    UrllibTransport,
)
from deepseek_template_extractor import MAX_CASE_REQUESTS as PRIMARY_MAX_REQUESTS
from evaluate import evaluate_dataset
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from fact_lifecycle import (
    V14_FACT_LIFECYCLE,
    resolve_fact_lifecycle_mode,
)
from lifecycle_normalizer import LifecycleNormalizerClient
from local_credentials import SavedCredentialStore
from structured_models import ScenarioFact
from v13.client import (
    DiagnosticTransport,
    V13TemplateExtractionClient,
    continue_after_structure_failure,
)


DEFAULT_DATASET = HERE / "cases" / "model_extraction_dev_v14.json"
RUN_FORMAT = "v14-model-extraction-lifecycle-dev-run-v1"
DATA_PROCESSING_WARNING = (
    "真实开发调用会把每道合成宿舍题面和画像条件模板发送给 DeepSeek 的同一模型。"
    "输入输出可能用于服务改进；API 专属留存期限、训练使用和删除流程仍未完全明确。"
    "不接受时不要输入 LIVE。"
)
COMPARISON_PATHS = (
    V5 / "cases" / "atomic_claim_dev_v5.json",
    V5 / "cases" / "atomic_claim_fresh_v5_once.json",
    V6 / "cases" / "atomic_scope_dev_v6.json",
    V6 / "cases" / "atomic_scope_fresh_v6_once.json",
    V7 / "cases" / "condition_calibration_dev_v7.json",
    V7 / "cases" / "condition_calibration_fresh_v7_once.json",
    V8 / "cases" / "effect_first_dev_v8.json",
    V8 / "cases" / "effect_first_fresh_v8_once.json",
    V8B / "cases" / "effect_first_dev_v8b.json",
    V8B / "cases" / "effect_first_fresh_v8b_once.json",
    V8C / "cases" / "effect_first_dev_v8c.json",
    V8C / "cases" / "effect_first_fresh_v8c_once.json",
    V9 / "cases" / "evidence_roles_dev_v9.json",
    V9 / "cases" / "evidence_roles_fresh_v9_once.json",
    V10 / "cases" / "time_windows_dev_v10.json",
    V10 / "cases" / "time_windows_fresh_v10_once.json",
    V11 / "cases" / "model_extraction_dev_v11.json",
    V11 / "cases" / "model_extraction_fresh_v11_once.json",
    V12 / "cases" / "model_extraction_dev_v12.json",
    V12 / "cases" / "model_extraction_fresh_v12_once.json",
    V13 / "cases" / "model_extraction_dev_v13.json",
    V13 / "cases" / "model_extraction_fresh_v13_once.json",
)


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return (
        _appdata_dir()
        / f"v14_lifecycle_thinking_{stamp}_budget_ledger.json"
    )


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"model-extraction-dev-v14-{MODEL}-{stamp}.json"


def _historical_ledger_usage(path: Path) -> Decimal:
    """Read settled ledgers written under either reviewed model policy."""
    path = path.expanduser().resolve()
    if not path.exists():
        return Decimal(0)
    try:
        state = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=BudgetLedger._unique_object,
        )
        if not isinstance(state, dict) or set(state) != {
            "policy",
            "budget_cny",
            "spent_cny",
            "reserved_cny",
            "blocked",
            "calls",
        }:
            raise ValueError
        if (
            not isinstance(state["policy"], str)
            or len(state["policy"]) != 64
            or any(character not in "0123456789abcdef" for character in state["policy"])
            or not isinstance(state["blocked"], str)
            or not isinstance(state["calls"], list)
        ):
            raise ValueError
        budget = BudgetLedger._state_money(state["budget_cny"])
        recorded_spent = BudgetLedger._state_money(state["spent_cny"])
        recorded_reserved = BudgetLedger._state_money(state["reserved_cny"])
        calculated_spent = Decimal(0)
        calculated_reserved = Decimal(0)
        request_ids: set[str] = set()
        for call in state["calls"]:
            kind = BudgetLedger._validate_call(call)
            if kind == "legacy":
                calculated_spent += BudgetLedger._state_money(
                    call["estimated_cny_at_ceiling"]
                )
                continue
            if call["request_id"] in request_ids:
                raise ValueError
            request_ids.add(call["request_id"])
            if call["status"] in BudgetLedger._SETTLED_STATES:
                calculated_spent += BudgetLedger._state_money(
                    call["estimated_cny_at_ceiling"]
                )
            elif call["status"] in BudgetLedger._OPEN_STATES:
                calculated_reserved += BudgetLedger._state_money(
                    call["reserved_cny"]
                )
        if (
            budget != BUDGET_CNY
            or calculated_spent != recorded_spent
            or calculated_reserved != recorded_reserved
            or recorded_spent + recorded_reserved > budget
        ):
            raise ValueError
        return recorded_spent + recorded_reserved
    except ClientError:
        raise
    except Exception:
        raise ClientError(
            "historical extraction ledger is not safe to read",
            code="LEDGER_NOT_READY",
        ) from None


def _open_pilot_ledger_usage(path: Path) -> Decimal:
    """Read the older open-agent pilot ledger without rebinding model policy."""
    if not path.exists():
        return Decimal(0)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(state, dict)
            or state.get("blocked") != ""
            or not isinstance(state.get("calls"), list)
        ):
            raise ValueError
        amounts = [
            Decimal(state[key])
            for key in ("base_spent_cny", "spent_cny", "reserved_cny")
        ]
        if any(not amount.is_finite() or amount < 0 for amount in amounts):
            raise ValueError
        return sum(amounts, Decimal(0))
    except Exception:
        raise ClientError(
            "open-agent pilot ledger is not safe to read",
            code="LEDGER_NOT_READY",
        ) from None


def cumulative_ledger_usage(
    ledger_path: Path,
    *,
    appdata: Path | None = None,
) -> dict[str, Any]:
    """Read all known ledgers independently of the selected live model."""
    root = (appdata or _appdata_dir()).expanduser().resolve()
    components: dict[str, str] = {}
    cumulative = Decimal(0)
    open_pilot = root / "open_agent_pilot_budget_ledger.json"
    stage_c = root / "stage_c_budget_ledger.json"
    if open_pilot.is_file():
        value = _open_pilot_ledger_usage(open_pilot)
        components[str(open_pilot.resolve())] = str(value)
        cumulative += value
    else:
        value = _historical_ledger_usage(stage_c)
        components[str(stage_c.resolve())] = str(value)
        cumulative += value
    for path in (
        root / "real_profile_pilot_budget_ledger.json",
        root / "retrieval_judge_budget_ledger.json",
        root / "v8b_fact_extraction_budget_ledger.json",
        root / "v8c_template_extraction_budget_ledger.json",
        root / "v11_model_extraction_budget_ledger.json",
        root / "v12_model_extraction_budget_ledger.json",
        root / "v13_model_extraction_budget_ledger.json",
        # Keep settled spend from the blocked pre-thinking v14 ledger in the
        # cumulative budget without reusing that ledger for new requests.
        root / "v14_model_extraction_budget_ledger.json",
        *sorted(
            root.glob(
                "v14_lifecycle_*_budget_ledger.json"
            )
        ),
        *sorted(
            root.glob(
                "v15_attribution_*_budget_ledger.json"
            )
        ),
        ledger_path,
    ):
        resolved = path.expanduser().resolve()
        if str(resolved) in components:
            continue
        value = _historical_ledger_usage(resolved)
        components[str(resolved)] = str(value)
        cumulative += value
    return {
        "cumulative_used_cny": str(cumulative),
        "cumulative_remaining_cny": str(
            max(Decimal(0), BUDGET_CNY - cumulative)
        ),
        "components": components,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _metadata(path: Path, key: str) -> str:
    row = json.loads(path.read_text(encoding="utf-8"))
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"dataset {key} is required")
    return value


def build_plan(
    dataset_path: Path,
    ledger_path: Path,
    *,
    lifecycle_mode: str | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    mode = resolve_fact_lifecycle_mode(lifecycle_mode)
    guard = audit_dataset(
        dataset_path,
        comparison_paths=COMPARISON_PATHS,
    )
    if guard["ok"] is not True:
        raise ValueError("v14 dataset guard failed")
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records = load_records(data["entries"])
    reservations = []
    for case in data["cases"]:
        templates = condition_templates_for_case_v11(case, records)
        primary_reservation = (
            V13TemplateExtractionClient.estimate_case_reservation(
                case["question"],
                templates=templates,
            )
        )
        lifecycle_enabled = mode == V14_FACT_LIFECYCLE
        lifecycle_reservation = (
            LifecycleNormalizerClient.estimate_reservation(
                case["question"],
                templates=templates,
                context_facts=(),
            )
            if lifecycle_enabled
            else Decimal(0)
        )
        reservations.append(
            {
                "case_id": case["id"],
                "condition_template_count": len(templates),
                "primary_max_requests": PRIMARY_MAX_REQUESTS,
                "lifecycle_enabled": lifecycle_enabled,
                "lifecycle_max_requests": int(lifecycle_enabled),
                "maximum_requests": (
                    PRIMARY_MAX_REQUESTS + int(lifecycle_enabled)
                ),
                "primary_reserved_upper_cny": str(primary_reservation),
                "lifecycle_reserved_upper_cny": str(lifecycle_reservation),
                "reserved_upper_cny": str(
                    primary_reservation + lifecycle_reservation
                ),
            }
        )
    total = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger_path)
    return {
        "format": "v14-model-extraction-lifecycle-dev-plan-v1",
        "mode": "dry-run",
        "fact_lifecycle_mode": mode,
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": data["version"],
        "guard_ok": guard["ok"],
        "case_count": len(reservations),
        "minimum_request_count": len(reservations),
        "maximum_request_count": sum(
            row["maximum_requests"] for row in reservations
        ),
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
            "run the two-request v13 primary extraction, then one independent "
            "lifecycle normalization request; a settled structural failure is "
            "safely routed to UNKNOWN and makes the development run fail quality"
            if mode == V14_FACT_LIFECYCLE
            else (
                "run only the two-request v13 primary extraction; "
                "DORM_AGENT_FACT_LIFECYCLE=legacy keeps the rollback path"
            )
        ),
    }


def _facts(facts: Sequence[ScenarioFact]) -> list[dict[str, Any]]:
    return [asdict(fact) for fact in facts]


def _fact_signature(facts: Sequence[ScenarioFact]) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            fact.kind,
            fact.subject,
            fact.predicate,
            fact.object,
            fact.polarity,
            fact.status,
            fact.weekday,
            fact.clock_minutes,
            fact.quantity,
            fact.unit,
            fact.source_span,
        )
        for fact in facts
    )


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    if temp.exists():
        raise FileExistsError(f"temporary output already exists: {temp}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def _request_row(
    case_id: str,
    stage: str,
    metadata: Mapping[str, Any],
    *,
    audit_rows: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    row = {
        "case_id": case_id,
        "stage": stage,
        **dict(metadata),
    }
    if audit_rows:
        row["lifecycle_audit_rows"] = [dict(item) for item in audit_rows]
    return row


def execute_dev(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    credential_source: str = "in_memory",
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    mode = resolve_fact_lifecycle_mode()
    if output_path.exists():
        raise FileExistsError(f"v14 output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path, lifecycle_mode=mode)
    if plan["within_cumulative_budget"] is not True:
        raise ClientError("planned reservation exceeds CNY 100", code="BUDGET_LIMIT")
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records = load_records(data["entries"])

    primary_transport = DiagnosticTransport(transport)
    primary_client = V13TemplateExtractionClient(
        api_key,
        ledger_path,
        transport=primary_transport,
        live_enabled=True,
    )
    normalizer_client = (
        LifecycleNormalizerClient(
            api_key,
            ledger_path,
            transport=transport,
            live_enabled=True,
        )
        if mode == V14_FACT_LIFECYCLE
        else None
    )

    requests: list[dict[str, Any]] = []
    case_failures: list[dict[str, Any]] = []
    primary_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    final_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    normalization_rows: list[dict[str, Any]] = []

    for index, case in enumerate(data["cases"], start=1):
        case_id = case["id"]
        templates = condition_templates_for_case_v11(case, records)
        primary_facts: tuple[ScenarioFact, ...] = ()
        final_facts: tuple[ScenarioFact, ...] = ()
        primary_metadata: dict[str, Any] = {}
        lifecycle_metadata: dict[str, Any] = {}
        lifecycle_audit: list[dict[str, Any]] = []

        if templates:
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
                case_failures.append(
                    {
                        "case_id": case_id,
                        "stage": "primary_extraction",
                        "error_code": error.code,
                        "safe_disposition": "UNKNOWN",
                        "candidate_diagnostic": primary_transport.last_diagnostic,
                        "request_metadata": dict(primary_client.last_metadata),
                    }
                )
            primary_metadata = dict(primary_client.last_metadata)
            if primary_metadata:
                requests.append(
                    _request_row(case_id, "primary_extraction", primary_metadata)
                )

            if mode == V14_FACT_LIFECYCLE and not any(
                failure["case_id"] == case_id
                and failure["stage"] == "primary_extraction"
                for failure in case_failures
            ):
                assert normalizer_client is not None
                try:
                    final_facts = normalizer_client.normalize(
                        case["question"],
                        case_id=case_id,
                        templates=templates,
                        candidate_facts=primary_facts,
                    )
                    lifecycle_audit = [
                        dict(row) for row in normalizer_client.audit_rows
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
                lifecycle_metadata = dict(normalizer_client.last_metadata)
                if lifecycle_metadata:
                    requests.append(
                        _request_row(
                            case_id,
                            "lifecycle_normalization",
                            lifecycle_metadata,
                            audit_rows=lifecycle_audit,
                        )
                    )
            elif mode != V14_FACT_LIFECYCLE:
                final_facts = primary_facts

        primary_facts_by_case[case_id] = primary_facts
        final_facts_by_case[case_id] = final_facts
        normalization_rows.append(
            {
                "case_id": case_id,
                "primary_fact_count": len(primary_facts),
                "final_fact_count": len(final_facts),
                "changed": (
                    _fact_signature(primary_facts)
                    != _fact_signature(final_facts)
                ),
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
        dataset_path,
        extracted_facts_by_case=primary_facts_by_case,
        comparison_paths=COMPARISON_PATHS,
        fact_source_label=f"v14-primary:{MODEL}",
    )
    report = evaluate_dataset(
        dataset_path,
        extracted_facts_by_case=final_facts_by_case,
        comparison_paths=COMPARISON_PATHS,
        fact_source_label=(
            f"v14-lifecycle:{MODEL}"
            if mode == V14_FACT_LIFECYCLE
            else f"v13-legacy:{MODEL}"
        ),
    )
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
    changed_case_count = sum(row["changed"] for row in normalization_rows)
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

    summary = dict(report["summary"])
    summary["primary_evaluation"] = primary_report["summary"]
    summary["case_structure_failures"] = structure_failure_count
    summary["fact_lifecycle_mode"] = mode
    summary["lifecycle_normalization"] = {
        "enabled": mode == V14_FACT_LIFECYCLE,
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
                "fact_lifecycle_mode": mode,
                "request_count": api_request_count,
                "primary_request_count": primary_request_count,
                "lifecycle_request_count": lifecycle_request_count,
                "case_structure_failure_count": structure_failure_count,
                "automatic_retry": False,
                "api_key_recorded": False,
                "api_key_source": credential_source,
                "raw_model_response_recorded": False,
                "external_network_requests": api_request_count,
                "model_api_requests": api_request_count,
                "fact_source": (
                    f"v14-lifecycle:{MODEL}"
                    if mode == V14_FACT_LIFECYCLE
                    else f"v13-legacy:{MODEL}"
                ),
                "ledger_summary": primary_client.ledger.summary(),
            },
        }
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v14 lifecycle extraction development; dry-run by default."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--use-saved-key",
        action="store_true",
        help="with --live, decrypt the one-time DPAPI-saved Key without prompting",
    )
    args = parser.parse_args(argv)

    try:
        if args.use_saved_key and not args.live:
            raise ValueError("--use-saved-key requires --live")
        if args.live and args.dataset.resolve() != DEFAULT_DATASET.resolve():
            raise ValueError("v14 live is development-only until dev passes")
        plan = build_plan(args.dataset, args.ledger)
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
        return 1
    if not args.live:
        print("dry-run: no Key read, ledger created, or network request sent")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: output already exists: {output}")
        return 1
    try:
        if args.use_saved_key:
            print("live mode: decrypting the saved current-user DPAPI credential")
            api_key = SavedCredentialStore().load()
            credential_source = "saved_dpapi"
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                print(
                    "blocked: interactive live mode requires a visible owner terminal"
                )
                return 1
            if input(
                "type LIVE after reviewing and accepting the data summary: "
            ).strip() != "LIVE":
                print("exited without reading a Key or sending a request")
                return 1
            api_key = getpass.getpass(
                "enter a new DeepSeek API Key locally (hidden): "
            )
            credential_source = "interactive_hidden_input"
        if not api_key:
            print("exited: empty Key")
            return 1
        report = execute_dev(
            args.dataset,
            output,
            args.ledger,
            api_key,
            transport=UrllibTransport(),
            credential_source=credential_source,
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
