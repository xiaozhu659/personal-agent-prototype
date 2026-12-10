"""Dry-run-first v8c template-major fact extraction experiment."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V7_DIR = HERE.parent / "v7"
V8_DIR = HERE.parent / "v8"
V8B_DIR = HERE.parent / "v8b"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(V8B_DIR))
sys.path.insert(0, str(HERE))

from ablation import (
    condition_templates_for_case,
    data_purpose,
    data_version,
    extract_case_facts,
    run_ablation,
)
from dataset_guard import audit_dataset, validate_fact_source
from deepseek_client import (
    BUDGET_CNY,
    DOCUMENTATION_CHECKED_AT,
    DOCUMENTED_VERSION_MAPPING,
    MODEL,
    ClientError,
    Transport,
)
from deepseek_template_extractor import (
    MAX_CASE_REQUESTS,
    DeepSeekTemplateExtractionClient,
)
from experiment import load_dataset, parse_draft
from run_fact_extraction import (
    DATA_PROCESSING_WARNING,
    FixedHighSupportReviewer,
    _open_pilot_ledger_usage,
    _standard_ledger_usage,
)
from structured_models import AtomicMemoryRecord, ScenarioFact, load_atomic_records


DEFAULT_DATASET = HERE / "cases" / "effect_first_dev_v8c.json"
RUN_FORMAT = "effect-first-template-extraction-v8c-run-v1"
COMPARISON_PATHS = (
    V7_DIR,
    V8_DIR / "cases" / "effect_first_dev_v8.json",
    V8_DIR / "cases" / "effect_first_fresh_v8_once.json",
    V8B_DIR / "cases" / "effect_first_dev_v8b.json",
    V8B_DIR / "cases" / "effect_first_fresh_v8b_once.json",
)


@dataclass(frozen=True)
class SceneScopeContract:
    """A cited record's user-defined exclusive scope, bound to its clauses."""

    record: AtomicMemoryRecord
    clause_cores: tuple[tuple[str, str, str, str, str], ...]

    def matches_fact_core(self, fact: ScenarioFact) -> bool:
        signature = (
            fact.kind,
            fact.subject,
            fact.predicate,
            fact.object,
            fact.unit,
        )
        return signature in self.clause_cores

    def scope_matches(self, source_span: str) -> bool:
        return self.record.scope_matches(source_span)


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    return _appdata_dir() / "v8c_template_extraction_budget_ledger.json"


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"template-extraction-dev-v8c-live-{stamp}.json"


def _local_fresh_freeze_module():
    """Load v8c freeze helpers without reusing v8b's module name."""
    path = HERE / "fresh_freeze.py"
    spec = importlib.util.spec_from_file_location(
        "v8c_fresh_freeze",
        path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load v8c fresh freeze: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cumulative_ledger_usage(
    ledger_path: Path,
    *,
    appdata: Path | None = None,
) -> dict[str, str]:
    """Count every known project ledger, including retired v8b experiments."""
    appdata = (appdata or _appdata_dir()).expanduser().resolve()
    stage_c = appdata / "stage_c_budget_ledger.json"
    open_pilot = appdata / "open_agent_pilot_budget_ledger.json"
    real_profile = appdata / "real_profile_pilot_budget_ledger.json"
    retrieval_judge = appdata / "retrieval_judge_budget_ledger.json"
    v8b = appdata / "v8b_fact_extraction_budget_ledger.json"
    target = ledger_path.expanduser().resolve()

    if open_pilot.is_file():
        base_path = open_pilot
        base_usage = _open_pilot_ledger_usage(open_pilot)
        addons = (real_profile, retrieval_judge, v8b, target)
    else:
        base_path = stage_c
        base_usage = _standard_ledger_usage(stage_c)
        addons = (real_profile, retrieval_judge, v8b, target)

    counted = {base_path.resolve()}
    components = {str(base_path.resolve()): str(base_usage)}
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
        "cumulative_remaining_cny": str(max(Decimal(0), BUDGET_CNY - cumulative)),
        "components": components,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def build_plan(dataset_path: Path, ledger_path: Path) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    guard = audit_dataset(
        dataset_path,
        comparison_paths=COMPARISON_PATHS,
    )
    dataset = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(dataset["entries"])
    records_by_id = {record.id: record for record in records}
    reservations = []
    for case in dataset["cases"]:
        templates = condition_templates_for_case(case, records_by_id)
        reservations.append(
            {
                "case_id": case["id"],
                "condition_template_count": len(templates),
                "minimum_requests": 1,
                "maximum_requests": MAX_CASE_REQUESTS,
                "reserved_upper_cny": str(
                    DeepSeekTemplateExtractionClient.estimate_case_reservation(
                        case["question"],
                        templates=templates,
                    )
                ),
            }
        )
    total_upper = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger_path)
    remaining = Decimal(budget["cumulative_remaining_cny"])
    return {
        "format": "effect-first-template-extraction-v8c-plan-v1",
        "mode": "dry-run",
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": dataset["version"],
        "guard_ok": guard["ok"],
        "planned_case_count": len(reservations),
        "minimum_request_count": len(reservations),
        "maximum_request_count": len(reservations) * MAX_CASE_REQUESTS,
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
            "one primary request per scene plus at most one candidate-audit "
            "request for the same templates; exactly one structured result per "
            "template in each request; stop on first failure; no transport retry"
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
    api_request_count = sum(
        int(row.get("api_request_count", 0))
        for row in completed_requests
    )
    return {
        "format": RUN_FORMAT,
        "status": "failed_closed",
        "started_at": started_at,
        "failed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stage": stage,
        "error_type": type(error).__name__,
        "error_code": str(getattr(error, "code", type(error).__name__)),
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "ledger_path": str(ledger_path),
        "output_path": str(output_path),
        "completed_case_count": len(completed_requests),
        "completed_request_count": api_request_count,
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


def condition_valid_facts(
    question: str,
    facts: Sequence[ScenarioFact],
    *,
    case_id: str,
    scope_contracts: Sequence[SceneScopeContract] = (),
) -> tuple[tuple[ScenarioFact, ...], list[dict[str, str]]]:
    """Keep source-valid facts for decisions and preserve invalid rows for audit."""
    valid: list[ScenarioFact] = []
    issues: list[dict[str, str]] = []
    for index, fact in enumerate(facts):
        fact_issues = validate_fact_source(
            question,
            fact,
            location=f"{case_id}.condition_facts[{index}]",
        )
        if fact_issues:
            issues.extend(issue.as_dict() for issue in fact_issues)
        else:
            valid.append(fact)

    failed_record_ids: set[str] = set()
    for contract in scope_contracts:
        matching = [
            fact for fact in valid if contract.matches_fact_core(fact)
        ]
        if matching and not any(
            contract.scope_matches(fact.source_span) for fact in matching
        ):
            failed_record_ids.add(contract.record.id)

    retained: list[ScenarioFact] = []
    for index, fact in enumerate(valid):
        applicable = [
            contract
            for contract in scope_contracts
            if contract.matches_fact_core(fact)
        ]
        if applicable and all(
            contract.record.id in failed_record_ids
            for contract in applicable
        ):
            issues.append(
                {
                    "code": "scope_mismatch",
                    "location": f"{case_id}.condition_facts[{index}]",
                    "message": (
                        "source span does not match the cited record's "
                        "exclusive scope"
                    ),
                }
            )
            continue
        retained.append(fact)
    return tuple(retained), issues


def scene_scope_contracts_for_case(
    case: Mapping[str, Any],
    records_by_id: Mapping[str, AtomicMemoryRecord],
) -> tuple[SceneScopeContract, ...]:
    """Build validation rules only from user-authored cited-record scopes."""
    draft = parse_draft(case["draft"])
    evidence_ids = {
        evidence_id
        for claim in draft.claims
        for evidence_id in claim.evidence_ids
    }
    contracts = []
    for evidence_id in sorted(evidence_ids):
        record = records_by_id[evidence_id]
        if not record.exclusive_scope or not record.scope_terms:
            continue
        clause_cores = tuple(
            (
                clause.kind,
                clause.subject,
                clause.predicate,
                clause.object,
                clause.unit,
            )
            for clause in record.condition_spec.all_of
        )
        if clause_cores:
            contracts.append(
                SceneScopeContract(
                    record=record,
                    clause_cores=clause_cores,
                )
            )
    return tuple(contracts)


def execute_template_extraction(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    reviewer: Any | None = None,
    progress: Callable[[str], None] | None = None,
    enforce_scope_grounding: bool = True,
    freeze_verification: Mapping[str, Any] | None = None,
    one_shot_claim: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v8c output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path)
    if freeze_verification is not None:
        plan["freeze_verification"] = dict(freeze_verification)
    if one_shot_claim is not None:
        plan["one_shot_claim"] = dict(one_shot_claim)
    if not plan["within_cumulative_budget"]:
        raise ClientError(
            "planned reservation exceeds CNY 100 cumulative budget",
            code="BUDGET_LIMIT",
        )
    dataset = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(dataset["entries"])
    records_by_id = {record.id: record for record in records}
    client = DeepSeekTemplateExtractionClient(
        api_key,
        ledger_path,
        transport=transport,
        live_enabled=True,
    )
    reviewer = reviewer or FixedHighSupportReviewer()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    requests: list[dict[str, Any]] = []
    raw_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    condition_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    source_filter_by_case: dict[str, dict[str, Any]] = {}
    templates_by_case: dict[str, list[dict[str, Any]]] = {}

    for index, case in enumerate(dataset["cases"], start=1):
        case_id = case["id"]
        templates = condition_templates_for_case(case, records_by_id)
        scope_contracts = (
            scene_scope_contracts_for_case(case, records_by_id)
            if enforce_scope_grounding
            else ()
        )
        templates_by_case[case_id] = list(templates)
        try:
            raw_facts = extract_case_facts(
                client,
                case["question"],
                case_id=case_id,
                templates=templates,
            )
        except BaseException as error:
            if client.last_metadata:
                requests.append({"case_id": case_id, **dict(client.last_metadata)})
            failure = _failure_payload(
                dataset_path=dataset_path,
                ledger_path=ledger_path,
                output_path=output_path,
                started_at=started_at,
                completed_requests=requests,
                facts_by_case=raw_facts_by_case,
                templates_by_case=templates_by_case,
                stage="template_extraction",
                error=error,
            )
            _write_json_atomic(output_path, failure)
            raise
        condition_facts, source_issues = condition_valid_facts(
            case["question"],
            raw_facts,
            case_id=case_id,
            scope_contracts=scope_contracts,
        )
        raw_facts_by_case[case_id] = raw_facts
        condition_facts_by_case[case_id] = condition_facts
        source_filter_by_case[case_id] = {
            "raw_fact_count": len(raw_facts),
            "condition_fact_count": len(condition_facts),
            "excluded_fact_count": len(raw_facts) - len(condition_facts),
            "scope_contract_count": len(scope_contracts),
            "scope_grounding_enforced": enforce_scope_grounding,
            "issues": source_issues,
        }
        requests.append({"case_id": case_id, **dict(client.last_metadata)})
        if progress:
            progress(f"{index}/{len(dataset['cases'])} {case_id}")

    try:
        raw_report = run_ablation(
            dataset_path,
            extracted_facts_by_case=raw_facts_by_case,
            reviewer=reviewer,
            fact_source_label=f"live-raw:{MODEL}",
            comparison_paths=COMPARISON_PATHS,
        )
        condition_report = run_ablation(
            dataset_path,
            extracted_facts_by_case=condition_facts_by_case,
            reviewer=reviewer,
            fact_source_label=f"live-source-valid:{MODEL}",
            comparison_paths=COMPARISON_PATHS,
        )
    except BaseException as error:
        failure = _failure_payload(
            dataset_path=dataset_path,
            ledger_path=ledger_path,
            output_path=output_path,
            started_at=started_at,
            completed_requests=requests,
            facts_by_case=raw_facts_by_case,
            templates_by_case=templates_by_case,
            stage="postprocessing",
            error=error,
        )
        _write_json_atomic(output_path, failure)
        raise

    condition_rows = {
        row["id"]: row for row in condition_report["cases"]
    }
    for case_row in raw_report["cases"]:
        condition_row = condition_rows[case_row["id"]]
        case_row["metrics"]["extracted_facts"] = condition_row["metrics"][
            "extracted_facts"
        ]
        case_row["rejected_reasons"]["extracted_facts"] = (
            condition_row["rejected_reasons"]["extracted_facts"]
        )
        case_row["condition_fact_filter"] = source_filter_by_case[
            case_row["id"]
        ]
    raw_report["summary"]["methods"]["extracted_facts"] = (
        condition_report["summary"]["methods"]["extracted_facts"]
    )
    raw_report["source_filter"] = {
        "raw_fact_count": sum(
            row["raw_fact_count"]
            for row in source_filter_by_case.values()
        ),
        "condition_fact_count": sum(
            row["condition_fact_count"]
            for row in source_filter_by_case.values()
        ),
        "excluded_fact_count": sum(
            row["excluded_fact_count"]
            for row in source_filter_by_case.values()
        ),
        "invalid_facts_excluded_before_condition": True,
    }
    report = raw_report
    api_request_count = sum(
        int(row.get("api_request_count", 0))
        for row in requests
    )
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
            "template_extraction_runtime": {
                "model": MODEL,
                "documented_version": DOCUMENTED_VERSION_MAPPING,
                "case_count": len(requests),
                "request_count": api_request_count,
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "synthetic_only": True,
                "claim_reviewer": type(reviewer).__name__,
                "claim_reviewer_not_independent_model_evidence": True,
                "freeze_verification": (
                    dict(freeze_verification)
                    if freeze_verification is not None
                    else None
                ),
                "one_shot_claim": (
                    dict(one_shot_claim)
                    if one_shot_claim is not None
                    else None
                ),
                "ledger_summary": client.ledger.summary(),
            },
            "requests": requests,
            "condition_templates": templates_by_case,
            "extracted_facts": {
                case_id: [_fact_row(fact) for fact in facts]
                for case_id, facts in raw_facts_by_case.items()
            },
            "condition_facts": {
                case_id: [_fact_row(fact) for fact in facts]
                for case_id, facts in condition_facts_by_case.items()
            },
        }
    )
    report["runtime"].update(
        {
            "external_network_requests": api_request_count,
            "model_api_requests": api_request_count,
            "fact_source": f"live-source-valid:{MODEL}",
            "claim_reviewer": type(reviewer).__name__,
            "second_independent_model_used": False,
        }
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v8c template-major extraction with dry-run default."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)

    try:
        if (
            args.live
            and args.dataset.resolve() != DEFAULT_DATASET.resolve()
            and args.freeze is None
        ):
            raise ValueError(
                "non-development live runs require a verified fresh freeze"
            )
        freeze_manifest = None
        if args.freeze is not None:
            freeze_runtime = _local_fresh_freeze_module()
            freeze_manifest = freeze_runtime.verify_freeze(
                args.freeze.resolve(),
                args.dataset.resolve(),
            )
        plan = build_plan(args.dataset, args.ledger)
        if freeze_manifest is not None:
            plan["freeze_verification"] = {
                "verified": True,
                "freeze": str(args.freeze.resolve()),
                "fresh_dataset_sha256": freeze_manifest[
                    "fresh_dataset_sha256"
                ],
                "one_shot": freeze_manifest["one_shot"],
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
        print("blocked: planned reservation exceeds the CNY 100 cumulative budget")
        return 1
    if not args.live:
        print("dry-run: no Key read, ledger created, or network request sent")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: output already exists: {output}")
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("blocked: live mode requires a visible interactive owner terminal")
        return 1
    if input("type LIVE after reviewing and accepting the data summary: ").strip() != "LIVE":
        print("exited without reading a Key or sending a request")
        return 1
    api_key = getpass.getpass("enter a new DeepSeek API Key locally (hidden): ")
    if not api_key:
        print("exited: empty Key")
        return 1

    from deepseek_client import UrllibTransport

    one_shot_claim = None
    if freeze_manifest is not None:
        try:
            one_shot_claim = freeze_runtime.claim_one_shot(
                args.freeze.resolve(),
                args.dataset.resolve(),
            )
        except Exception as error:
            print(
                json.dumps(
                    {
                        "status": "blocked",
                        "error_type": type(error).__name__,
                        "error_message": str(error)[:500],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1

    try:
        report = execute_template_extraction(
            args.dataset,
            output,
            args.ledger,
            api_key,
            transport=UrllibTransport(),
            progress=lambda text: print(text, flush=True),
            freeze_verification=plan.get("freeze_verification"),
            one_shot_claim=one_shot_claim,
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
                "ledger_summary": report["template_extraction_runtime"][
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
