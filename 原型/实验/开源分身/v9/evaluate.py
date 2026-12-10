"""Offline evaluation for role-separated v9 evidence."""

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
V5 = OPEN_AGENT / "v5"
V6 = OPEN_AGENT / "v6"
V7 = OPEN_AGENT / "v7"
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(HERE))

from condition_state import evaluate_condition
from dataset_guard import audit_dataset
from experiment import load_dataset
from evidence_models import GroundedFact
from record_support import RecordSupport, evaluate_record_support
from structured_models import ScenarioFact, load_atomic_records


DEFAULT_DEV_DATASET = HERE / "cases" / "evidence_roles_dev_v9.json"
RETIRED_COMPARISON_PATHS = (
    V5,
    V6,
    V7,
    V8 / "cases" / "effect_first_dev_v8.json",
    V8 / "cases" / "effect_first_fresh_v8_once.json",
    V8B / "cases" / "effect_first_dev_v8b.json",
    V8B / "cases" / "effect_first_fresh_v8b_once.json",
    V8C / "cases" / "effect_first_dev_v8c.json",
    V8C / "cases" / "effect_first_fresh_v8c_once.json",
)
REPORT_FORMAT = "v9-role-separated-evidence-report-v1"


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
    evidence_id: str,
    expected: str,
    support: RecordSupport,
) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "expected": expected,
        "actual": support.status,
        "reason": support.reason,
        "passed": support.status == expected,
        "condition_evaluation": (
            asdict(support.condition_evaluation)
            if support.condition_evaluation is not None
            else None
        ),
        "scope_quotes": list(support.scope_quotes),
        "exception_quotes": list(support.exception_quotes),
        "context_quotes": list(support.context_quotes),
        "evidence_issues": [
            issue.as_dict() for issue in support.evidence_issues
        ],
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
    records_by_id = {
        record.id: record for record in load_atomic_records(data["entries"])
    }

    case_rows: list[dict[str, Any]] = []
    for case in data["cases"]:
        expected_support = case.get("expected_support")
        if (
            not isinstance(expected_support, dict)
            or not expected_support
            or any(
                evidence_id not in records_by_id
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
        rows = []
        for evidence_id, expected in expected_support.items():
            support = evaluate_record_support(
                records_by_id[evidence_id],
                grounded,
                sources={"scene": str(case["question"])},
            )
            rows.append(_support_row(evidence_id, expected, support))
        case_rows.append(
            {
                "id": case["id"],
                "group": case["group"],
                "question": case["question"],
                "support": rows,
                "passed": all(row["passed"] for row in rows),
            }
        )

    probe_rows = []
    for probe in data["condition_probes"]:
        facts = tuple(
            ScenarioFact.from_mapping(row) for row in probe["facts"]
        )
        evaluation = evaluate_condition(
            records_by_id[probe["entry_id"]].condition_spec,
            facts,
        )
        probe_rows.append(
            {
                "id": probe["id"],
                "entry_id": probe["entry_id"],
                "expected": probe["expected"],
                "actual": evaluation.status,
                "reason": evaluation.reason,
                "passed": evaluation.status == probe["expected"],
            }
        )

    support_rows = [
        row
        for case in case_rows
        for row in case["support"]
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
        "condition_probes": len(probe_rows),
        "condition_probe_correct": sum(
            row["passed"] for row in probe_rows
        ),
        "condition_probe_failed": sum(
            not row["passed"] for row in probe_rows
        ),
    }
    summary["passed"] = (
        summary["exact_cases"] == summary["cases"]
        and summary["false_support_items"] == 0
        and summary["gap_miss_items"] == 0
        and summary["condition_probe_failed"] == 0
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
            "evaluation": "gold grounded facts with exact role spans",
        },
        "configuration": {
            "condition_and_scope_roles_are_independent": True,
            "decision_evidence_must_be_scene": True,
            "offset_and_quote_validation": "exact",
            "independent_span_verifier_required_for_final_support": True,
        },
        "summary": summary,
        "cases": case_rows,
        "condition_probes": probe_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate v9 role-separated evidence without a model call."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DEV_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = evaluate_dataset(args.dataset)
    if args.output is not None:
        output = args.output.expanduser().resolve()
        if output.exists():
            raise FileExistsError(f"v9 report already exists: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
