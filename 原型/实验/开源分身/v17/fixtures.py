"""Fixture loading and result summaries for v17."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
V16 = OPEN_AGENT / "v16"
V8 = OPEN_AGENT / "v8"
for path in (PROTOTYPE, V8, V16, HERE):
    sys.path.insert(0, str(path))

from semantic_judgment import SemanticFieldJudgment, SemanticJudgeRow
from structured_models import ScenarioFact


DEV_VERSION = "v17-chunked-semantic-dev-v1"
FRESH_VERSION = "v17-chunked-semantic-fresh-v1"
DEV_PURPOSE = "v17_chunked_semantic_development"
FRESH_PURPOSE = "v17_chunked_semantic_post_freeze_fresh"
EXPECTED_VALUES = frozenset({"supported", "unsupported"})


class FixtureError(ValueError):
    pass


@dataclass(frozen=True)
class LoadedFixture:
    rows: tuple[SemanticJudgeRow, ...]
    expectations: dict[str, dict[str, str]]
    version: str
    purpose: str
    one_shot: bool


def load_fixture(
    path: Path,
    *,
    version: str,
    purpose: str,
    require_one_shot: bool,
) -> LoadedFixture:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or raw.get("version") != version
        or raw.get("purpose") != purpose
        or raw.get("synthetic_only") is not True
        or (require_one_shot and raw.get("one_shot") is not True)
    ):
        raise FixtureError("fixture provenance is invalid")
    raw_rows = raw.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise FixtureError("fixture rows are required")
    rows: list[SemanticJudgeRow] = []
    expectations: dict[str, dict[str, str]] = {}
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict) or set(raw_row) != {
            "id",
            "group",
            "source",
            "fact",
            "expected",
            "mutation_field",
        }:
            raise FixtureError("fixture row shape is invalid")
        row_id = raw_row["id"]
        group = raw_row["group"]
        source = raw_row["source"]
        expected = raw_row["expected"]
        mutation_field = raw_row["mutation_field"]
        if (
            not isinstance(row_id, str)
            or not row_id.strip()
            or row_id in expectations
            or not isinstance(group, str)
            or not group.strip()
            or not isinstance(source, str)
            or not source.strip()
            or expected not in EXPECTED_VALUES
            or not isinstance(mutation_field, str)
        ):
            raise FixtureError("fixture row values are invalid")
        try:
            fact = ScenarioFact.from_mapping(raw_row["fact"])
        except Exception as error:
            raise FixtureError("fixture fact is invalid") from error
        if fact.source_span not in source:
            raise FixtureError("fixture source span is not verbatim")
        rows.append(
            SemanticJudgeRow(
                row_id=row_id,
                source=source,
                fact=fact,
            )
        )
        expectations[row_id] = {
            "group": group,
            "expected": expected,
            "mutation_field": mutation_field,
        }
    if len({row["expected"] for row in expectations.values()}) != 2:
        raise FixtureError("fixture must contain supported and unsupported rows")
    return LoadedFixture(
        rows=tuple(rows),
        expectations=expectations,
        version=version,
        purpose=purpose,
        one_shot=raw.get("one_shot") is True,
    )


def summarize(
    judgments: Sequence[SemanticFieldJudgment],
    expectations: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    by_id = {judgment.row_id: judgment for judgment in judgments}
    supported_ids = [
        row_id
        for row_id, row in expectations.items()
        if row["expected"] == "supported"
    ]
    unsupported_ids = [
        row_id
        for row_id, row in expectations.items()
        if row["expected"] == "unsupported"
    ]
    false_accepts = [
        row_id for row_id in unsupported_ids if by_id.get(row_id) is None
        or by_id[row_id].supported
    ]
    missed = [
        row_id for row_id in supported_ids if by_id.get(row_id) is None
        or not by_id[row_id].supported
    ]
    contradicted = [
        row_id
        for row_id in unsupported_ids
        if by_id.get(row_id) is not None
        and by_id[row_id].verdict == "contradict"
    ]
    insufficient = [
        row_id
        for row_id in unsupported_ids
        if by_id.get(row_id) is not None
        and by_id[row_id].verdict == "insufficient"
    ]
    field_localized = [
        row_id
        for row_id in contradicted
        if expectations[row_id]["mutation_field"]
        in by_id[row_id].mismatched_fields
    ]
    field_localization_missed = [
        row_id for row_id in contradicted if row_id not in field_localized
    ]
    by_mutation: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "items": 0,
            "rejected": 0,
            "contradicted": 0,
            "insufficient": 0,
            "field_localized": 0,
            "false_accepted": 0,
        }
    )
    for row_id in unsupported_ids:
        field = expectations[row_id]["mutation_field"]
        by_mutation[field]["items"] += 1
        if row_id in false_accepts:
            by_mutation[field]["false_accepted"] += 1
        else:
            by_mutation[field]["rejected"] += 1
        if row_id in contradicted:
            by_mutation[field]["contradicted"] += 1
        if row_id in insufficient:
            by_mutation[field]["insufficient"] += 1
        if row_id in field_localized:
            by_mutation[field]["field_localized"] += 1
    acceptance_exact = len(expectations) - len(false_accepts) - len(missed)
    verdict_exact = len(supported_ids) - len(missed) + len(field_localized)
    safe_passed = not false_accepts and not missed
    quality_passed = safe_passed and len(field_localized) == len(unsupported_ids)
    return {
        "items": len(expectations),
        "supported_items": len(supported_ids),
        "supported_accepted": len(supported_ids) - len(missed),
        "unsupported_items": len(unsupported_ids),
        "unsupported_rejected": len(unsupported_ids) - len(false_accepts),
        "unsupported_contradicted": len(contradicted),
        "unsupported_insufficient": len(insufficient),
        "mutation_field_localized": len(field_localized),
        "false_accept_items": len(false_accepts),
        "missed_support_items": len(missed),
        "exact_items": acceptance_exact,
        "verdict_exact_items": verdict_exact,
        "safe_passed": safe_passed,
        "quality_passed": quality_passed,
        "passed": quality_passed,
        "false_accept_row_ids": false_accepts,
        "missed_support_row_ids": missed,
        "insufficient_rejection_row_ids": insufficient,
        "field_localization_miss_row_ids": field_localization_missed,
        "verdict_counts": dict(
            Counter(judgment.verdict for judgment in judgments)
        ),
        "mutation_breakdown": dict(sorted(by_mutation.items())),
    }
