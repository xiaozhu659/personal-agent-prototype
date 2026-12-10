"""Run v15 complete-synthetic-persona attribution development."""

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
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
V12 = OPEN_AGENT / "v12"
V13 = OPEN_AGENT / "v13"
V14 = OPEN_AGENT / "v14"
PROTOTYPE = HERE.parents[2]
for path in (
    PROTOTYPE,
    OPEN_AGENT,
    V8,
    V8B,
    V8C,
    V9,
    V10,
    V11,
    V12,
    V13,
    V14,
    HERE,
):
    sys.path.insert(0, str(path))

from ablation import compare_extraction
from analysis import (
    QWEN_SUPPORT_THRESHOLD,
    RETRIEVAL_TOP_K,
    evaluate_support_branches,
    retrieve_cases,
    score_qwen_support,
)
from build_fixture import DATASET_PATH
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
from deepseek_template_extractor import (
    MAX_CASE_REQUESTS as PRIMARY_MAX_REQUESTS,
)
from extraction import condition_templates_for_case_v11
from lifecycle_normalizer import LifecycleNormalizerClient
from local_credentials import SavedCredentialStore
from local_reranker import (
    LocalRetrievalUnavailable,
    load_local_retrieval_provider,
)
from persona import (
    PersonaAuditError,
    case_with_citations,
    load_dataset,
)
from structured_models import ScenarioFact
from v13.client import (
    DiagnosticTransport,
    V13TemplateExtractionClient,
    continue_after_structure_failure,
)
from v14.run_dev import cumulative_ledger_usage


RUN_FORMAT = "v15-synthetic-persona-attribution-dev-run-v1"
DATA_PROCESSING_WARNING = (
    "真实开发调用会把每道合成宿舍题面和画像条件模板发送给 DeepSeek。"
    "输入输出可能用于服务改进；API 专属留存期限、训练使用和删除流程仍未完全明确。"
    "不接受时不要进入 live。"
)
COMPARISON_PATHS = (
    OPEN_AGENT / "v5" / "cases",
    OPEN_AGENT / "v6" / "cases",
    OPEN_AGENT / "v7" / "cases",
    OPEN_AGENT / "v8" / "cases",
    OPEN_AGENT / "v8b" / "cases",
    OPEN_AGENT / "v8c" / "cases",
    OPEN_AGENT / "v9" / "cases",
    OPEN_AGENT / "v10" / "cases",
    OPEN_AGENT / "v11" / "cases",
    OPEN_AGENT / "v12" / "cases",
    OPEN_AGENT / "v13" / "cases",
    OPEN_AGENT / "v14" / "cases",
)


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return _appdata_dir() / f"v15_attribution_{stamp}_budget_ledger.json"


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"persona-attribution-dev-v15-{MODEL}-{stamp}.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    if temp.exists():
        raise FileExistsError(f"temporary v15 output already exists: {temp}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def _fact_rows(facts: Sequence[ScenarioFact]) -> list[dict[str, Any]]:
    return [asdict(fact) for fact in facts]


def build_plan(
    dataset_path: Path = DATASET_PATH,
    ledger_path: Path | None = None,
    *,
    appdata: Path | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger = (ledger_path or default_ledger_path()).expanduser().resolve()
    data, records_by_id, reuse_issues = load_dataset(
        dataset_path,
        comparison_paths=COMPARISON_PATHS,
    )
    reservations: list[dict[str, Any]] = []
    for case in data["cases"]:
        templates = condition_templates_for_case_v11(case, records_by_id)
        if not templates:
            raise PersonaAuditError(
                "CASE_WITHOUT_TEMPLATES",
                f"case has no evidence template: {case['id']}",
            )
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
                "template_count": len(templates),
                "primary_max_requests": PRIMARY_MAX_REQUESTS,
                "lifecycle_max_requests": 1,
                "maximum_requests": PRIMARY_MAX_REQUESTS + 1,
                "primary_reserved_upper_cny": str(primary),
                "lifecycle_reserved_upper_cny": str(lifecycle),
                "reserved_upper_cny": str(primary + lifecycle),
            }
        )
    total = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger, appdata=appdata)
    return {
        "format": "v15-persona-attribution-dev-plan-v1",
        "mode": "dry-run",
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "persona": data["_persona_path"],
        "persona_records": data["_record_count"],
        "case_count": len(data["cases"]),
        "source_bound_fact_count": data["_source_bound_fact_count"],
        "reuse_issues": reuse_issues,
        "profile_gap_items": 0,
        "minimum_request_count": len(data["cases"]),
        "maximum_request_count": sum(
            row["maximum_requests"] for row in reservations
        ),
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
        "ledger_path": str(ledger),
        "estimated_upper_cny": str(total),
        "budget": budget,
        "within_cumulative_budget": (
            total <= Decimal(budget["cumulative_remaining_cny"])
        ),
        "request_reservations": reservations,
        "retrieval": {
            "method": "Qwen dense + Chinese unigram/bigram BM25 + RRF",
            "top_k": RETRIEVAL_TOP_K,
        },
        "qwen_support_threshold": QWEN_SUPPORT_THRESHOLD,
        "data_processing_warning": DATA_PROCESSING_WARNING,
        "run_policy": (
            "isolated synthetic persona only; no real profile, teammate answers, "
            "chat exports, or third-party records are read"
        ),
    }


def _compare_facts(
    data: Mapping[str, Any],
    facts_by_case: Mapping[str, Sequence[ScenarioFact]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    for case in data["cases"]:
        gold = tuple(
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        )
        predicted = tuple(facts_by_case.get(case["id"], ()))
        comparison = compare_extraction(
            case["question"],
            gold,
            predicted,
            case_id=case["id"],
        )
        rows.append(
            {
                "case_id": case["id"],
                "gold_count": comparison.gold_count,
                "predicted_count": comparison.predicted_count,
                "matched_count": comparison.matched_count,
                "missing": [list(row) for row in comparison.missing],
                "unexpected": [list(row) for row in comparison.unexpected],
                "source_issues": [
                    issue.as_dict() for issue in comparison.source_issues
                ],
                "exact": comparison.exact,
            }
        )
    summary = {
        "cases": len(rows),
        "exact_cases": sum(row["exact"] for row in rows),
        "source_issue_items": sum(len(row["source_issues"]) for row in rows),
        "missing_items": sum(len(row["missing"]) for row in rows),
        "unexpected_items": sum(len(row["unexpected"]) for row in rows),
    }
    return summary, rows


def execute_dev(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    retrieval_provider,
    credential_source: str = "in_memory",
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v15 output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path)
    if plan["within_cumulative_budget"] is not True:
        raise ClientError("planned reservation exceeds CNY 100", code="BUDGET_LIMIT")
    data, records_by_id, _ = load_dataset(
        dataset_path,
        comparison_paths=COMPARISON_PATHS,
    )

    extraction_rows: list[dict[str, Any]] = []
    case_failures: list[dict[str, Any]] = []
    extracted_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    primary_facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}
    diagnostic_transport = DiagnosticTransport(transport)
    primary_client = V13TemplateExtractionClient(
        api_key,
        ledger_path,
        transport=diagnostic_transport,
        live_enabled=True,
    )
    normalizer = LifecycleNormalizerClient(
        api_key,
        ledger_path,
        transport=transport,
        live_enabled=True,
    )

    for index, case in enumerate(data["cases"], start=1):
        case_id = case["id"]
        templates = condition_templates_for_case_v11(case, records_by_id)
        primary_facts: tuple[ScenarioFact, ...] = ()
        final_facts: tuple[ScenarioFact, ...] = ()
        primary_metadata: dict[str, Any] = {}
        lifecycle_metadata: dict[str, Any] = {}
        lifecycle_audit: list[dict[str, Any]] = []
        failed = False

        diagnostic_transport.set_expected_templates(templates)
        try:
            primary_facts = primary_client.extract(
                case["question"],
                case_id=case_id,
                templates=templates,
            )
        except ClientError as error:
            if not continue_after_structure_failure(error.code):
                raise
            failed = True
            case_failures.append(
                {
                    "case_id": case_id,
                    "stage": "primary_extraction",
                    "error_code": error.code,
                    "safe_disposition": "UNKNOWN",
                    "candidate_diagnostic": diagnostic_transport.last_diagnostic,
                    "request_metadata": dict(primary_client.last_metadata),
                }
            )
        primary_metadata = dict(primary_client.last_metadata)

        if not failed:
            try:
                final_facts = normalizer.normalize(
                    case["question"],
                    case_id=case_id,
                    templates=templates,
                    candidate_facts=primary_facts,
                )
                lifecycle_audit = [dict(row) for row in normalizer.audit_rows]
            except ClientError as error:
                if not continue_after_structure_failure(error.code):
                    raise
                failed = True
                case_failures.append(
                    {
                        "case_id": case_id,
                        "stage": "lifecycle_normalization",
                        "error_code": error.code,
                        "safe_disposition": "UNKNOWN",
                        "candidate_diagnostic": dict(
                            normalizer.last_metadata.get(
                                "candidate_diagnostic",
                                {},
                            )
                        ),
                        "request_metadata": dict(normalizer.last_metadata),
                    }
                )
            lifecycle_metadata = dict(normalizer.last_metadata)

        primary_facts_by_case[case_id] = primary_facts
        extracted_facts_by_case[case_id] = final_facts
        extraction_rows.append(
            {
                "case_id": case_id,
                "failed": failed,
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

    retrieval = retrieve_cases(data["cases"], records_by_id, retrieval_provider)
    retrieval_by_case = {
        row["case_id"]: row["hybrid_top_k"]
        for row in retrieval["cases"]
    }
    qwen_support = score_qwen_support(
        data["cases"],
        records_by_id,
        retrieval_provider,
    )
    gold_facts_by_case = {
        case["id"]: tuple(
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        )
        for case in data["cases"]
    }
    support = evaluate_support_branches(
        data["cases"],
        records_by_id,
        gold_facts_by_case=gold_facts_by_case,
        extracted_facts_by_case=extracted_facts_by_case,
        retrieval_by_case=retrieval_by_case,
    )
    fact_summary, fact_rows = _compare_facts(data, extracted_facts_by_case)

    structure_failure_count = len(case_failures)
    request_count = sum(
        row["primary_request_count"] + row["lifecycle_request_count"]
        for row in extraction_rows
    )
    safe_passed = (
        structure_failure_count == 0
        and support["oracle_profile_extracted_facts"]["summary"]["safe_passed"]
        and support["retrieved_profile_extracted_facts"]["summary"]["safe_passed"]
        and fact_summary["source_issue_items"] == 0
    )
    quality_passed = (
        safe_passed
        and retrieval["summary"]["passed"]
        and qwen_support["summary"]["quality_passed"]
        and support["oracle_profile_gold_facts"]["summary"]["quality_passed"]
        and support["oracle_profile_extracted_facts"]["summary"]["quality_passed"]
        and support["retrieved_profile_extracted_facts"]["summary"][
            "quality_passed"
        ]
        and fact_summary["exact_cases"] == fact_summary["cases"]
    )
    report = {
        "format": RUN_FORMAT,
        "status": (
            "completed_with_safe_failures"
            if case_failures
            else "completed"
        ),
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "persona": data["_persona"],
        "persona_path": data["_persona_path"],
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "plan": plan,
        "summary": {
            "cases": len(data["cases"]),
            "persona_records": data["_record_count"],
            "profile_gap_items": 0,
            "profile_static_passed": True,
            "model_api_requests": request_count,
            "case_structure_failures": structure_failure_count,
            "retrieval": retrieval["summary"],
            "qwen_support": qwen_support["summary"],
            "gold_support": support["oracle_profile_gold_facts"]["summary"],
            "oracle_profile_with_extracted_facts": support[
                "oracle_profile_extracted_facts"
            ]["summary"],
            "retrieved_profile_with_gold_facts": support[
                "retrieved_profile_gold_facts"
            ]["summary"],
            "retrieved_profile_with_extracted_facts": support[
                "retrieved_profile_extracted_facts"
            ]["summary"],
            "fact_extraction": fact_summary,
            "safe_passed": safe_passed,
            "quality_passed": quality_passed,
            "passed": safe_passed and quality_passed,
            "attribution": (
                "profile_not_limiting"
                if support["oracle_profile_extracted_facts"]["summary"][
                    "quality_passed"
                ]
                else "model_or_support_semantics"
            ),
        },
        "retrieval": retrieval,
        "qwen_support": qwen_support,
        "support_attribution": support,
        "fact_extraction": {
            "summary": fact_summary,
            "cases": fact_rows,
        },
        "extraction_runs": extraction_rows,
        "primary_extracted_facts": {
            case_id: _fact_rows(facts)
            for case_id, facts in primary_facts_by_case.items()
        },
        "final_extracted_facts": {
            case_id: _fact_rows(facts)
            for case_id, facts in extracted_facts_by_case.items()
        },
        "case_failures": case_failures,
        "runtime": {
            "model": MODEL,
            "documented_version": DOCUMENTED_VERSION_MAPPING,
            "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
            "primary_request_count": sum(
                row["primary_request_count"] for row in extraction_rows
            ),
            "lifecycle_request_count": sum(
                row["lifecycle_request_count"] for row in extraction_rows
            ),
            "request_count": request_count,
            "automatic_retry": False,
            "api_key_recorded": False,
            "api_key_source": credential_source,
            "raw_model_response_recorded": False,
            "ledger_summary": primary_client.ledger.summary(),
            "retrieval_provider": (
                "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B"
            ),
        },
    }
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v15 synthetic-persona attribution; dry-run by default."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--use-saved-key",
        action="store_true",
        help="with --live, use the current-user DPAPI credential without prompting",
    )
    args = parser.parse_args(argv)

    try:
        if args.use_saved_key and not args.live:
            raise ValueError("--use-saved-key requires --live")
        if args.live and args.dataset.resolve() != DATASET_PATH.resolve():
            raise PersonaAuditError(
                "LIVE_DATASET_NOT_FROZEN",
                "v15 live accepts only the committed development dataset",
            )
        ledger = (args.ledger or default_ledger_path()).expanduser().resolve()
        plan = build_plan(args.dataset, ledger)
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
        print("dry-run: no Key read, ledger created, local model loaded, or request sent")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: output already exists: {output}")
        return 1
    try:
        if args.use_saved_key:
            print("live mode: decrypting current-user DPAPI credential")
            api_key = SavedCredentialStore().load()
            credential_source = "saved_dpapi"
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                print("blocked: interactive live requires a visible owner terminal")
                return 1
            if input(
                "type LIVE after reviewing the data summary: "
            ).strip() != "LIVE":
                print("exited without reading a Key or sending a request")
                return 1
            api_key = getpass.getpass(
                "enter a DeepSeek API Key locally (hidden): "
            )
            credential_source = "interactive_hidden_input"
        if not api_key:
            print("exited: empty Key")
            return 1
        try:
            retrieval_provider = load_local_retrieval_provider()
        except LocalRetrievalUnavailable as error:
            raise ClientError(
                f"local retrieval unavailable: {error}",
                code="LOCAL_RETRIEVAL_UNAVAILABLE",
            ) from error
        report = execute_dev(
            args.dataset,
            output,
            ledger,
            api_key,
            transport=UrllibTransport(),
            retrieval_provider=retrieval_provider,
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
