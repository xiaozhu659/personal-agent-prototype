"""Deterministic record support decisions from role-separated evidence."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(HERE))

from condition_state import evaluate_condition
from evidence_models import (
    EvidenceIssue,
    GroundedFact,
    SCENE_SOURCE_ID,
    scope_span_matches,
)
from structured_models import (
    AtomicMemoryRecord,
    ConditionEvaluation,
)


SUPPORT_STATUSES = frozenset({"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"})


@dataclass(frozen=True)
class RecordSupport:
    evidence_id: str
    status: str
    reason: str
    evidence_issues: tuple[EvidenceIssue, ...] = ()
    condition_evaluation: ConditionEvaluation | None = None
    scope_quotes: tuple[str, ...] = ()
    exception_quotes: tuple[str, ...] = ()
    context_quotes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in SUPPORT_STATUSES:
            raise ValueError("invalid record support status")

    @property
    def supported(self) -> bool:
        return self.status == "SUPPORTED"


def evaluate_record_support(
    record: AtomicMemoryRecord,
    grounded_facts: Sequence[GroundedFact],
    *,
    sources: Mapping[str, str],
) -> RecordSupport:
    """Evaluate a record without conflating condition and scope evidence."""
    rows = tuple(
        fact for fact in grounded_facts if fact.evidence_id == record.id
    )
    if not rows:
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "record_evidence_missing",
        )

    issues: list[EvidenceIssue] = []
    for index, row in enumerate(rows):
        issues.extend(
            row.validate(
                sources,
                location=f"{record.id}.grounded_facts[{index}]",
            )
        )
    if issues:
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "evidence_validation_failed",
            tuple(issues),
        )

    condition_quotes = tuple(
        span.quote
        for row in rows
        for span in row.spans_for("condition")
    )
    scope_quotes = tuple(
        span.quote
        for row in rows
        for span in row.spans_for("scope")
    )
    exception_quotes = tuple(
        span.quote
        for row in rows
        for span in row.spans_for("exception")
    )
    context_quotes = tuple(
        span.quote
        for row in rows
        for span in row.spans_for("context")
    )

    if record.condition_spec.all_of and not condition_quotes:
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "condition_evidence_missing",
            scope_quotes=scope_quotes,
            exception_quotes=exception_quotes,
            context_quotes=context_quotes,
        )

    if record.exclusive_scope and record.scope_terms:
        if not scope_quotes:
            return RecordSupport(
                record.id,
                "INSUFFICIENT",
                "scope_evidence_missing",
                scope_quotes=scope_quotes,
                exception_quotes=exception_quotes,
                context_quotes=context_quotes,
            )
        if not any(
            scope_span_matches(record.scope_terms, quote)
            for quote in scope_quotes
        ):
            return RecordSupport(
                record.id,
                "INSUFFICIENT",
                "scope_evidence_does_not_match_record",
                scope_quotes=scope_quotes,
                exception_quotes=exception_quotes,
                context_quotes=context_quotes,
            )

    if record.exception and exception_quotes:
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "exception_requires_explicit_schema",
            scope_quotes=scope_quotes,
            exception_quotes=exception_quotes,
            context_quotes=context_quotes,
        )

    evaluation = evaluate_condition(
        record.condition_spec,
        tuple(row.fact for row in rows),
    )
    if evaluation.status == "fails":
        return RecordSupport(
            record.id,
            "CONTRADICTED",
            "condition_failed",
            condition_evaluation=evaluation,
            scope_quotes=scope_quotes,
            exception_quotes=exception_quotes,
            context_quotes=context_quotes,
        )
    if evaluation.status == "unknown":
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "condition_unknown",
            condition_evaluation=evaluation,
            scope_quotes=scope_quotes,
            exception_quotes=exception_quotes,
            context_quotes=context_quotes,
        )
    if record.status == "尚未知晓":
        return RecordSupport(
            record.id,
            "INSUFFICIENT",
            "profile_gap",
            condition_evaluation=evaluation,
            scope_quotes=scope_quotes,
            exception_quotes=exception_quotes,
            context_quotes=context_quotes,
        )
    return RecordSupport(
        record.id,
        "SUPPORTED",
        "condition_and_scope_grounded",
        condition_evaluation=evaluation,
        scope_quotes=scope_quotes,
        exception_quotes=exception_quotes,
        context_quotes=context_quotes,
    )
