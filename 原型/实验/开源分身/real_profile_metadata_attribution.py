"""Attribute real-profile pilot outcomes from whitelisted metadata only."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Iterable


RUN_FIELDS = frozenset({
    "event",
    "question_id",
    "condition",
    "blind_code",
    "request_id",
    "request_attempted",
    "request_state",
    "candidate_status",
    "failure_code",
    "retrieved",
    "result_status",
    "rendering_source",
    "reason_code",
    "validation_code",
    "displayed",
    "prompt_tokens",
    "completion_tokens",
})
LEDGER_CALL_FIELDS = frozenset({
    "request_id",
    "status",
    "candidate_status",
    "error_code",
    "prompt_tokens",
    "completion_tokens",
})
LEGACY_VALIDATION_CODE_MISSING = "LEGACY_VALIDATION_CODE_MISSING"


def _safe_records(path: Path, allowed: frozenset[str]) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid JSONL at line {line_number}") from error
            if not isinstance(raw, dict):
                raise ValueError(f"JSONL line {line_number} is not an object")
            records.append({key: raw[key] for key in allowed if key in raw})
    return records


def _safe_ledger_calls(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    calls = raw.get("calls") if isinstance(raw, dict) else None
    if not isinstance(calls, list):
        raise ValueError("ledger calls must be a list")
    safe = []
    for item in calls:
        if not isinstance(item, dict):
            raise ValueError("ledger call must be an object")
        safe.append({key: item[key] for key in LEDGER_CALL_FIELDS if key in item})
    return safe


def _counter(records: Iterable[dict], field: str, *, default: str = "") -> dict:
    return dict(sorted(Counter(
        str(record.get(field) or default) for record in records
    ).items()))


def _by_question(results: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = {}
    for result in results:
        question_id = str(result.get("question_id") or "UNKNOWN")
        grouped.setdefault(question_id, []).append(result)
    return {
        question_id: {
            "conditions": len(rows),
            "result_status": _counter(rows, "result_status"),
            "candidate_status": _counter(rows, "candidate_status", default="unparsed"),
            "validation_code": _counter(
                rows, "validation_code", default=LEGACY_VALIDATION_CODE_MISSING,
            ),
            "evidence_presence": {
                "without_evidence": sum(
                    len(row.get("retrieved") or []) == 0 for row in rows
                ),
                "with_evidence": sum(
                    len(row.get("retrieved") or []) > 0 for row in rows
                ),
            },
            "displayed": sum(row.get("displayed") is True for row in rows),
        }
        for question_id, rows in sorted(grouped.items())
    }


def attribute(run_log_path: Path, ledger_path: Path | None = None) -> dict:
    records = _safe_records(run_log_path, RUN_FIELDS)
    results = [row for row in records if row.get("event") == "condition_result"]
    attempts = [row for row in records if row.get("event") == "attempt"]
    ledger_calls = _safe_ledger_calls(ledger_path) if ledger_path else []
    validation_codes = {
        str(row.get("validation_code") or LEGACY_VALIDATION_CODE_MISSING)
        for row in results
    }
    result_request_ids = {
        row.get("request_id") for row in results if row.get("request_id")
    }
    ledger_request_ids = {
        row.get("request_id") for row in ledger_calls if row.get("request_id")
    }
    return {
        "scope": "real_profile_pilot_metadata_only",
        "run_log": str(run_log_path),
        "ledger": str(ledger_path) if ledger_path else "",
        "event_counts": _counter(records, "event"),
        "result_count": len(results),
        "attempt_event_count": len(attempts),
        "ledger_call_count": len(ledger_calls),
        "ledger_status": _counter(ledger_calls, "status"),
        "ledger_candidate_status": _counter(
            ledger_calls, "candidate_status", default="unparsed",
        ),
        "ledger_error_code": _counter(ledger_calls, "error_code"),
        "result_status": _counter(results, "result_status"),
        "candidate_status": _counter(
            results, "candidate_status", default="unparsed",
        ),
        "reason_code": _counter(results, "reason_code"),
        "rendering_source": _counter(results, "rendering_source"),
        "validation_code": _counter(
            results, "validation_code", default=LEGACY_VALIDATION_CODE_MISSING,
        ),
        "legacy_validation_code_missing": (
            LEGACY_VALIDATION_CODE_MISSING in validation_codes
        ),
        "evidence_presence": {
            "without_evidence": sum(
                len(row.get("retrieved") or []) == 0 for row in results
            ),
            "with_evidence": sum(
                len(row.get("retrieved") or []) > 0 for row in results
            ),
        },
        "request_reconciliation": {
            "ledger_calls_without_result": len(ledger_request_ids - result_request_ids),
            "results_without_ledger_call": len(result_request_ids - ledger_request_ids),
        },
        "by_question": _by_question(results),
        "limitations": [
            "Missing validation_code in a legacy log cannot identify the precise validator that caused fallback.",
            "This tool never reads answer text, candidate text, profile text, holdout answers, or scores.",
            "Metadata attribution does not establish answer quality or personal similarity.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-log", type=Path, required=True)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    run_log = args.run_log.expanduser().resolve()
    ledger = args.ledger.expanduser().resolve() if args.ledger else None
    report = attribute(run_log, ledger)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        target = args.output.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
        print(f"report={target}")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
