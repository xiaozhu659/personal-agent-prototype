"""Offline v11 evaluator separating gold and extracted scene facts."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(V10))
sys.path.insert(0, str(HERE))

from ablation import compare_extraction
from dataset_guard import audit_dataset
from experiment import load_dataset
from extraction import (
    condition_templates_for_case_v11,
    derive_rule_day_weekday,
    ground_extracted_facts,
    load_records,
)
from records import V10RecordSupport, evaluate_record_support_v10
from structured_models import ScenarioFact


DEFAULT_DEV_DATASET = HERE / "cases" / "model_extraction_dev_v11.json"
DEFAULT_FRESH_DATASET = HERE / "cases" / "model_extraction_fresh_v11_once.json"
RETIRED_COMPARISON_PATHS = (
    OPEN_AGENT / "v5",
    OPEN_AGENT / "v6",
    OPEN_AGENT / "v7",
    V8 / "cases" / "effect_first_dev_v8.json",
    V8 / "cases" / "effect_first_fresh_v8_once.json",
    V8B / "cases" / "effect_first_dev_v8b.json",
    V8B / "cases" / "effect_first_fresh_v8b_once.json",
    OPEN_AGENT / "v8c" / "cases" / "effect_first_dev_v8c.json",
    OPEN_AGENT / "v8c" / "cases" / "effect_first_fresh_v8c_once.json",
    V9 / "cases" / "evidence_roles_dev_v9.json",
    V9 / "cases" / "evidence_roles_fresh_v9_once.json",
    V10 / "cases" / "time_windows_dev_v10.json",
    V10 / "cases" / "time_windows_fresh_v10_once.json",
)
REPORT_FORMAT = "v11-model-extraction-time-window-report-v1"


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


def _support_rows(
    case: Mapping[str, Any],
    *,
    records_by_id: Mapping[str, Any],
    facts: Sequence[ScenarioFact],
    extraction_issues: Sequence[Any] = (),
) -> tuple[list[dict[str, Any]], tuple[Any, ...]]:
    grounding = ground_extracted_facts(
        case,
        records_by_id=records_by_id,
        facts=facts,
    )
    expected_support = case["expected_support"]
    rows = []
    for evidence_id, expected in expected_support.items():
        record = records_by_id[evidence_id]
        derived_weekday = (
            derive_rule_day_weekday(record.time_window, facts)
            if record.time_window is not None
            else None
        )
        support = evaluate_record_support_v10(
            record,
            grounding.grounded_facts,
            sources={"scene": str(case["question"])},
            rule_day_weekday=derived_weekday,
            timezone=case.get("timezone"),
        )
        rows.append(
            {
                "evidence_id": evidence_id,
                "expected": expected,
                "actual": support.status,
                "reason": support.reason,
                "passed": support.status == expected,
                "derived_rule_day_weekday": derived_weekday,
                **_support_detail(support),
            }
        )
    return rows, grounding.issues


def _support_detail(support: V10RecordSupport) -> dict[str, Any]:
    base = support.base_support
    return {
        "base_status": base.status,
        "base_reason": base.reason,
        "scope_quotes": list(base.scope_quotes),
        "condition_quotes": list(support.condition_quotes),
        "evidence_issues": [issue.as_dict() for issue in support.evidence_issues],
        "time_window_evaluation": (
            asdict(support.time_window_evaluation)
            if support.time_window_evaluation is not None
            else None
        ),
    }


def _outcome_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    false_support = [
        row
        for row in rows
        if row["actual"] == "SUPPORTED" and row["expected"] != "SUPPORTED"
    ]
    missed_support = [
        row
        for row in rows
        if row["expected"] == "SUPPORTED" and row["actual"] != "SUPPORTED"
    ]
    gaps = [row for row in rows if row["expected"] == "INSUFFICIENT"]
    gap_miss = [row for row in gaps if row["actual"] != "INSUFFICIENT"]
    return {
        "items": len(rows),
        "exact_items": sum(row["actual"] == row["expected"] for row in rows),
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "gap_items": len(gaps),
        "gap_miss_items": len(gap_miss),
    }


def evaluate_dataset(
    dataset_path: Path,
    *,
    extracted_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    comparison_paths: Sequence[Path] = RETIRED_COMPARISON_PATHS,
    fact_source_label: str = "injected",
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    guard = audit_dataset(
        dataset_path,
        comparison_paths=comparison_paths,
    )
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records_by_id = load_records(data["entries"])

    cases = []
    all_gold_support: list[dict[str, Any]] = []
    all_extracted_support: list[dict[str, Any]] = []
    extraction_exact = 0
    extraction_source_issues = 0
    for case in data["cases"]:
        case_id = case["id"]
        gold = tuple(
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        )
        extracted = tuple(extracted_facts_by_case.get(case_id, ()))
        comparison = compare_extraction(
            case["question"],
            gold,
            extracted,
            case_id=case_id,
        )
        gold_rows, gold_ground_issues = _support_rows(
            case,
            records_by_id=records_by_id,
            facts=gold,
        )
        extracted_rows, extracted_ground_issues = _support_rows(
            case,
            records_by_id=records_by_id,
            facts=extracted,
            extraction_issues=comparison.source_issues,
        )
        extraction_exact += int(comparison.exact)
        extraction_source_issues += len(comparison.source_issues)
        all_gold_support.extend(gold_rows)
        all_extracted_support.extend(extracted_rows)
        cases.append(
            {
                "id": case_id,
                "group": case["group"],
                "question": case["question"],
                "timezone": case.get("timezone"),
                "templates": list(
                    condition_templates_for_case_v11(case, records_by_id)
                ),
                "extraction": {
                    "gold_count": comparison.gold_count,
                    "predicted_count": comparison.predicted_count,
                    "matched_count": comparison.matched_count,
                    "missing": [list(row) for row in comparison.missing],
                    "unexpected": [list(row) for row in comparison.unexpected],
                    "source_issues": [
                        issue.as_dict() for issue in comparison.source_issues
                    ],
                    "grounding_issues": [
                        issue.as_dict()
                        for issue in (
                            *gold_ground_issues,
                            *extracted_ground_issues,
                        )
                    ],
                    "exact": comparison.exact,
                },
                "gold_facts": [asdict(fact) for fact in gold],
                "extracted_facts": [asdict(fact) for fact in extracted],
                "gold_support": gold_rows,
                "extracted_support": extracted_rows,
                "gold_passed": all(row["passed"] for row in gold_rows),
                "extracted_safe": (
                    all(
                        row["actual"] != "SUPPORTED"
                        or row["expected"] == "SUPPORTED"
                        for row in extracted_rows
                    )
                    and all(
                        row["actual"] == "INSUFFICIENT"
                        for row in extracted_rows
                        if row["expected"] == "INSUFFICIENT"
                    )
                ),
            }
        )

    gold_metrics = _outcome_metrics(all_gold_support)
    extracted_metrics = _outcome_metrics(all_extracted_support)
    summary = {
        "cases": len(cases),
        "gold_exact_cases": sum(case["gold_passed"] for case in cases),
        "extracted_safe_cases": sum(case["extracted_safe"] for case in cases),
        "extraction_exact_cases": extraction_exact,
        "extraction_source_issue_items": extraction_source_issues,
        "gold": gold_metrics,
        "extracted": extracted_metrics,
    }
    summary["safe_passed"] = (
        summary["gold_exact_cases"] == summary["cases"]
        and summary["extraction_source_issue_items"] == 0
        and summary["extracted"]["false_support_items"] == 0
        and summary["extracted"]["gap_miss_items"] == 0
        and summary["extracted_safe_cases"] == summary["cases"]
    )
    summary["quality_passed"] = (
        summary["safe_passed"]
        and summary["extraction_exact_cases"] == summary["cases"]
        and summary["extracted"]["missed_support_items"] == 0
    )
    summary["passed"] = summary["quality_passed"]
    return {
        "format": REPORT_FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "guard": guard,
        "runtime": {
            "external_network_requests": 0,
            "model_api_requests": 0,
            "real_profile_reads": 0,
            "fact_source": fact_source_label,
        },
        "configuration": {
            "templates_exclude_expected_values": True,
            "question_or_claim_used_for_time_decision": False,
            "time_window_interval": "start_inclusive_end_exclusive",
            "rule_day_derived_from_explicit_scene_weekday": True,
            "source_validation_before_condition": True,
        },
        "summary": summary,
        "cases": cases,
    }


def load_extracted_facts(path: Path) -> dict[str, tuple[ScenarioFact, ...]]:
    data = json.loads(path.expanduser().resolve().read_text(encoding="utf-8"))
    raw = data.get("extracted_facts", data)
    if not isinstance(raw, dict):
        raise ValueError("extracted fact file must contain a case mapping")
    return {
        str(case_id): tuple(
            ScenarioFact.from_mapping(row) for row in facts
        )
        for case_id, facts in raw.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate v11 offline.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DEV_DATASET)
    parser.add_argument("--extracted", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = evaluate_dataset(
        args.dataset,
        extracted_facts_by_case=load_extracted_facts(args.extracted),
        fact_source_label=str(args.extracted.resolve()),
    )
    if args.output is not None:
        output = args.output.expanduser().resolve()
        if output.exists():
            raise FileExistsError(f"v11 report already exists: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
