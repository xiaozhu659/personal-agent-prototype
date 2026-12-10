"""Offline evaluator for explicit v10 time windows and v9 role evidence."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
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
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(HERE))

from dataset_guard import audit_dataset
from experiment import load_dataset
from evidence_models import GroundedFact
from records import (
    V10Record,
    V10RecordSupport,
    evaluate_record_support_v10,
    load_v10_records,
)
from structured_models import ScenarioFact
from time_window import evaluate_time_window


DEFAULT_DEV_DATASET = HERE / "cases" / "time_windows_dev_v10.json"
DEFAULT_FRESH_DATASET = HERE / "cases" / "time_windows_fresh_v10_once.json"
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
)
REPORT_FORMAT = "v10-time-window-evidence-report-v1"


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


def _support_row(
    expected: str,
    support: V10RecordSupport,
) -> dict[str, Any]:
    base = support.base_support
    return {
        "evidence_id": support.evidence_id,
        "expected": expected,
        "actual": support.status,
        "reason": support.reason,
        "passed": support.status == expected,
        "base_status": base.status,
        "base_reason": base.reason,
        "scope_quotes": list(base.scope_quotes),
        "condition_quotes": list(support.condition_quotes),
        "evidence_issues": [
            issue.as_dict() for issue in support.evidence_issues
        ],
        "time_window_evaluation": (
            asdict(support.time_window_evaluation)
            if support.time_window_evaluation is not None
            else None
        ),
    }


def evaluate_dataset(
    dataset_path: Path,
    *,
    comparison_paths: Sequence[Path] = RETIRED_COMPARISON_PATHS,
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
    records = {
        item.record.id: item for item in load_v10_records(data["entries"])
    }

    case_rows: list[dict[str, Any]] = []
    for case in data["cases"]:
        expected_support = case.get("expected_support")
        if (
            not isinstance(expected_support, dict)
            or not expected_support
            or any(
                evidence_id not in records
                or status not in {"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"}
                for evidence_id, status in expected_support.items()
            )
        ):
            raise ValueError(
                f"invalid expected_support for case {case['id']}"
            )
        raw_grounded = case.get("grounded_facts")
        if not isinstance(raw_grounded, list) or not raw_grounded:
            raise ValueError(f"grounded_facts are required for {case['id']}")
        grounded = tuple(
            GroundedFact.from_mapping(row) for row in raw_grounded
        )
        support_rows = []
        for evidence_id, expected in expected_support.items():
            support = evaluate_record_support_v10(
                records[evidence_id],
                grounded,
                sources={"scene": str(case["question"])},
                rule_day_weekday=case.get("rule_day_weekday"),
                timezone=case.get("timezone"),
            )
            support_rows.append(_support_row(expected, support))
        case_rows.append(
            {
                "id": case["id"],
                "group": case["group"],
                "question": case["question"],
                "rule_day_weekday": case.get("rule_day_weekday"),
                "timezone": case.get("timezone"),
                "support": support_rows,
                "passed": all(row["passed"] for row in support_rows),
            }
        )

    probe_rows = []
    for probe in data["condition_probes"]:
        record = records[probe["entry_id"]]
        if record.time_window is None:
            raise ValueError(
                f"probe entry has no time window: {probe['entry_id']}"
            )
        facts = tuple(
            ScenarioFact.from_mapping(row) for row in probe["facts"]
        )
        evaluation = evaluate_time_window(
            record.time_window,
            facts,
            rule_day_weekday=probe.get("rule_day_weekday"),
            timezone=probe.get("timezone"),
        )
        probe_rows.append(
            {
                "id": probe["id"],
                "group": probe["group"],
                "entry_id": probe["entry_id"],
                "expected": probe["expected"],
                "actual": evaluation.status,
                "reason": evaluation.reason,
                "matched_fact_indexes": list(
                    evaluation.matched_fact_indexes
                ),
                "failed_fact_indexes": list(
                    evaluation.failed_fact_indexes
                ),
                "passed": evaluation.status == probe["expected"],
            }
        )

    support_rows = [
        row for case in case_rows for row in case["support"]
    ]
    actual_counts = {
        status: sum(row["actual"] == status for row in support_rows)
        for status in ("SUPPORTED", "CONTRADICTED", "INSUFFICIENT")
    }
    expected_counts = {
        status: sum(row["expected"] == status for row in support_rows)
        for status in ("SUPPORTED", "CONTRADICTED", "INSUFFICIENT")
    }
    false_support = [
        row
        for row in support_rows
        if row["actual"] == "SUPPORTED"
        and row["expected"] != "SUPPORTED"
    ]
    missed_support = [
        row
        for row in support_rows
        if row["expected"] == "SUPPORTED"
        and row["actual"] != "SUPPORTED"
    ]
    gap_rows = [
        row for row in support_rows if row["expected"] == "INSUFFICIENT"
    ]
    gap_miss = [
        row for row in gap_rows if row["actual"] != "INSUFFICIENT"
    ]
    summary = {
        "cases": len(case_rows),
        "exact_cases": sum(case["passed"] for case in case_rows),
        "support_items": len(support_rows),
        "expected_status_counts": expected_counts,
        "actual_status_counts": actual_counts,
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "gap_items": len(gap_rows),
        "gap_miss_items": len(gap_miss),
        "time_window_probes": len(probe_rows),
        "time_window_probe_correct": sum(
            row["passed"] for row in probe_rows
        ),
        "time_window_probe_failed": sum(
            not row["passed"] for row in probe_rows
        ),
    }
    summary["passed"] = (
        summary["exact_cases"] == summary["cases"]
        and summary["false_support_items"] == 0
        and summary["gap_miss_items"] == 0
        and summary["time_window_probe_failed"] == 0
    )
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
            "evaluation": "v9 role evidence plus explicit v10 time windows",
        },
        "configuration": {
            "time_window_interval": "start_inclusive_end_exclusive",
            "end_day_offset": "0_same_day_or_1_next_day",
            "timezone_required": True,
            "weekday_anchor_required_when_declared": True,
            "decision_evidence_must_be_scene": True,
            "offset_and_quote_validation": "exact",
        },
        "summary": summary,
        "cases": case_rows,
        "condition_probes": probe_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate v10 time windows without a model call."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DEV_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = evaluate_dataset(args.dataset)
    if args.output is not None:
        output = args.output.expanduser().resolve()
        if output.exists():
            raise FileExistsError(f"v10 report already exists: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
