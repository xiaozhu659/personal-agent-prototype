"""Attach explicit time windows to v9 evidence-role records."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
V8 = HERE.parent / "v8"
V9 = HERE.parent / "v9"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(HERE))

from evidence_models import GroundedFact
from record_support import RecordSupport, evaluate_record_support
from structured_models import AtomicMemoryRecord
from time_window import (
    TimeWindowEvaluation,
    TimeWindowSpec,
    evaluate_time_window,
)


@dataclass(frozen=True)
class V10Record:
    record: AtomicMemoryRecord
    time_window: TimeWindowSpec | None = None

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "V10Record":
        record = AtomicMemoryRecord.from_mapping(dict(row))
        raw_window = row.get("time_window")
        window = (
            TimeWindowSpec.from_mapping(raw_window)
            if raw_window is not None
            else None
        )
        return cls(record=record, time_window=window)


@dataclass(frozen=True)
class V10RecordSupport:
    evidence_id: str
    status: str
    reason: str
    base_support: RecordSupport
    time_window_evaluation: TimeWindowEvaluation | None = None
    condition_quotes: tuple[str, ...] = ()
    evidence_issues: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in {"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"}:
            raise ValueError("invalid v10 record support status")


def load_v10_records(rows: Sequence[Mapping[str, Any]]) -> list[V10Record]:
    records = [V10Record.from_mapping(row) for row in rows]
    ids = [item.record.id for item in records]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate v10 record IDs")
    return records


def evaluate_record_support_v10(
    record: V10Record,
    grounded_facts: Sequence[GroundedFact],
    *,
    sources: Mapping[str, str],
    rule_day_weekday: int | None = None,
    timezone: str | None = None,
) -> V10RecordSupport:
    """Evaluate v9 role evidence first, then the independent time window."""
    base = evaluate_record_support(
        record.record,
        grounded_facts,
        sources=sources,
    )
    condition_quotes = tuple(
        span.quote
        for row in grounded_facts
        for span in row.spans_for("condition")
    )
    if record.time_window is None:
        return V10RecordSupport(
            evidence_id=record.record.id,
            status=base.status,
            reason=base.reason,
            base_support=base,
            condition_quotes=condition_quotes,
            evidence_issues=base.evidence_issues,
        )

    if not condition_quotes:
        return V10RecordSupport(
            evidence_id=record.record.id,
            status="INSUFFICIENT",
            reason="time_window_condition_evidence_missing",
            base_support=base,
            condition_quotes=condition_quotes,
            evidence_issues=base.evidence_issues,
        )
    if base.status == "INSUFFICIENT":
        return V10RecordSupport(
            evidence_id=record.record.id,
            status=base.status,
            reason=base.reason,
            base_support=base,
            condition_quotes=condition_quotes,
            evidence_issues=base.evidence_issues,
        )

    window = evaluate_time_window(
        record.time_window,
        tuple(row.fact for row in grounded_facts),
        rule_day_weekday=rule_day_weekday,
        timezone=timezone,
    )
    if window.status == "fails":
        return V10RecordSupport(
            evidence_id=record.record.id,
            status="CONTRADICTED",
            reason="time_window_failed",
            base_support=base,
            time_window_evaluation=window,
            condition_quotes=condition_quotes,
            evidence_issues=base.evidence_issues,
        )
    if window.status == "unknown":
        return V10RecordSupport(
            evidence_id=record.record.id,
            status="INSUFFICIENT",
            reason="time_window_unknown",
            base_support=base,
            time_window_evaluation=window,
            condition_quotes=condition_quotes,
            evidence_issues=base.evidence_issues,
        )
    return V10RecordSupport(
        evidence_id=record.record.id,
        status="SUPPORTED",
        reason="time_window_and_scope_grounded",
        base_support=base,
        time_window_evaluation=window,
        condition_quotes=condition_quotes,
        evidence_issues=base.evidence_issues,
    )
