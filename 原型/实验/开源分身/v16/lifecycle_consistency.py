"""Field-aware consistency between primary and lifecycle facts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from models import (
    INSUFFICIENT,
    SUPPORTED,
    ConsistencyResult,
    Diagnostic,
    GroundedScenarioFact,
    LifecycleAuditRow,
    LifecycleNormalizationResult,
    PrimaryExtractionResult,
)
from structured_models import ScenarioFact


CORE_FACT_FIELDS = (
    "kind",
    "subject",
    "predicate",
    "object",
    "polarity",
    "quantity",
    "unit",
)
TIME_FACT_FIELDS = ("weekday", "clock_minutes")
HARD_FACT_FIELDS = CORE_FACT_FIELDS + ("status",) + TIME_FACT_FIELDS


class LifecycleFactConflict(ValueError):
    """A generic, field-level conflict between two lifecycle interpretations."""

    def __init__(self, conflicts: Sequence[dict[str, object]]):
        super().__init__("lifecycle fact stages cannot be merged safely")
        self.conflicts = tuple(dict(row) for row in conflicts)


@dataclass(frozen=True)
class LifecycleFactMerge:
    """Result of composing two stage facts without domain-specific rules."""

    fact: ScenarioFact
    preferred_stage: str
    filled_from_lifecycle: tuple[str, ...] = ()
    changed_status: bool = False
    audit_validated: bool = False


def _conflict(field_name: str, *, primary: object, lifecycle: object):
    return {
        "field": field_name,
        "primary": primary,
        "lifecycle": lifecycle,
    }


def _choose_source(
    primary: ScenarioFact,
    lifecycle: ScenarioFact,
    *,
    conflicts: list[dict[str, object]],
) -> str:
    primary_quote = primary.source_span
    lifecycle_quote = lifecycle.source_span
    if not primary_quote:
        return "lifecycle"
    if not lifecycle_quote:
        return "primary"
    if primary_quote == lifecycle_quote:
        return "lifecycle"
    if primary_quote in lifecycle_quote:
        return "lifecycle"
    if lifecycle_quote in primary_quote:
        return "primary"
    conflicts.append(
        _conflict(
            "source_span",
            primary=primary_quote,
            lifecycle=lifecycle_quote,
        )
    )
    return "lifecycle"


def merge_lifecycle_fact_values(
    primary: ScenarioFact,
    lifecycle: ScenarioFact,
    *,
    audit: LifecycleAuditRow | None = None,
) -> LifecycleFactMerge:
    """Merge only fields that each stage is responsible for.

    Core identity, polarity, quantity, and unit are immutable across stages.
    Lifecycle may fill a missing time field, but cannot silently replace an
    existing non-empty value. A status change is accepted only when the
    independent audit row predicts the lifecycle status.
    """

    conflicts: list[dict[str, object]] = []
    for field_name in CORE_FACT_FIELDS:
        primary_value = getattr(primary, field_name)
        lifecycle_value = getattr(lifecycle, field_name)
        if primary_value != lifecycle_value:
            conflicts.append(
                _conflict(
                    field_name,
                    primary=primary_value,
                    lifecycle=lifecycle_value,
                )
            )

    for field_name in TIME_FACT_FIELDS:
        primary_value = getattr(primary, field_name)
        lifecycle_value = getattr(lifecycle, field_name)
        if (
            primary_value is not None
            and lifecycle_value is not None
            and primary_value != lifecycle_value
        ):
            conflicts.append(
                _conflict(
                    field_name,
                    primary=primary_value,
                    lifecycle=lifecycle_value,
                )
            )

    audit_validated = False
    if audit is not None:
        if not audit.observed:
            conflicts.append(
                _conflict("observed", primary=True, lifecycle=False)
            )
        else:
            expected_status = audit.expected_status
            if expected_status is None:
                conflicts.append(
                    _conflict(
                        "audit_status",
                        primary=primary.status,
                        lifecycle=lifecycle.status,
                    )
                )
            elif lifecycle.status != expected_status:
                conflicts.append(
                    _conflict(
                        "status",
                        primary=expected_status,
                        lifecycle=lifecycle.status,
                    )
                )
            else:
                audit_validated = True
            if (
                audit.proposition_type == "state"
                and audit.target_state_holds is not None
                and audit.target_state_holds != lifecycle.polarity
            ):
                conflicts.append(
                    _conflict(
                        "polarity",
                        primary=audit.target_state_holds,
                        lifecycle=lifecycle.polarity,
                    )
                )
    elif primary.status != lifecycle.status:
        conflicts.append(
            _conflict(
                "status",
                primary=primary.status,
                lifecycle=lifecycle.status,
            )
        )

    preferred_stage = _choose_source(
        primary,
        lifecycle,
        conflicts=conflicts,
    )
    if conflicts:
        raise LifecycleFactConflict(conflicts)

    filled_from_lifecycle = tuple(
        field_name
        for field_name in TIME_FACT_FIELDS
        if getattr(primary, field_name) is None
        and getattr(lifecycle, field_name) is not None
    )
    merged = replace(
        lifecycle,
        weekday=(
            primary.weekday
            if primary.weekday is not None
            else lifecycle.weekday
        ),
        clock_minutes=(
            primary.clock_minutes
            if primary.clock_minutes is not None
            else lifecycle.clock_minutes
        ),
        source_span=(
            lifecycle.source_span
            if preferred_stage == "lifecycle"
            else primary.source_span
        ),
    )
    return LifecycleFactMerge(
        fact=merged,
        preferred_stage=preferred_stage,
        filled_from_lifecycle=filled_from_lifecycle,
        changed_status=primary.status != lifecycle.status,
        audit_validated=audit_validated,
    )


def _index_candidates(
    candidates: Sequence[GroundedScenarioFact],
) -> tuple[dict[str, GroundedScenarioFact], tuple[str, ...]]:
    indexed: dict[str, GroundedScenarioFact] = {}
    duplicates: list[str] = []
    for candidate in candidates:
        evidence_id = candidate.evidence_id
        if evidence_id in indexed:
            duplicates.append(evidence_id)
            continue
        indexed[evidence_id] = candidate
    return indexed, tuple(sorted(set(duplicates)))


def _index_audits(
    rows: Sequence[LifecycleAuditRow],
) -> tuple[dict[str, LifecycleAuditRow], tuple[str, ...]]:
    indexed: dict[str, LifecycleAuditRow] = {}
    duplicates: list[str] = []
    for row in rows:
        if not row.evidence_id:
            continue
        if row.evidence_id in indexed:
            duplicates.append(row.evidence_id)
            continue
        indexed[row.evidence_id] = row
    return indexed, tuple(sorted(set(duplicates)))


def require_lifecycle_consistency(
    primary: PrimaryExtractionResult,
    lifecycle: LifecycleNormalizationResult,
) -> ConsistencyResult:
    """Merge stage facts by field responsibility or fail closed."""

    primary_candidates = tuple(primary.candidates)
    if primary.truncated or primary.finish_reason != "stop":
        return ConsistencyResult(
            INSUFFICIENT,
            "primary_extraction_incomplete",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code="PRIMARY_EXTRACTION_INCOMPLETE",
                    stage="primary",
                    message="primary extraction did not complete",
                    details={
                        "finish_reason": primary.finish_reason,
                        "error_code": primary.error_code,
                    },
                ),
            ),
        )
    if lifecycle.truncated or lifecycle.finish_reason != "stop":
        return ConsistencyResult(
            INSUFFICIENT,
            "lifecycle_normalization_incomplete",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code=(
                        lifecycle.error_code
                        or "LIFECYCLE_NORMALIZATION_INCOMPLETE"
                    ),
                    stage="lifecycle",
                    message=(
                        "lifecycle normalization was truncated or failed; "
                        "primary candidates were preserved but not accepted"
                    ),
                    details={
                        "finish_reason": lifecycle.finish_reason,
                        "primary_evidence_ids": [
                            row.evidence_id for row in primary_candidates
                        ],
                    },
                ),
            ),
        )
    if lifecycle.error_code:
        return ConsistencyResult(
            INSUFFICIENT,
            "lifecycle_normalization_error",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code=lifecycle.error_code,
                    stage="lifecycle",
                    message="lifecycle normalization reported an error",
                    details={
                        "primary_evidence_ids": [
                            row.evidence_id for row in primary_candidates
                        ],
                    },
                ),
            ),
        )

    primary_by_id, primary_duplicates = _index_candidates(primary_candidates)
    lifecycle_by_id, lifecycle_duplicates = _index_candidates(
        lifecycle.candidates
    )
    audit_by_id, audit_duplicates = _index_audits(lifecycle.audit_rows)
    duplicates = tuple(
        sorted(
            set(primary_duplicates)
            | set(lifecycle_duplicates)
            | set(audit_duplicates)
        )
    )
    if duplicates:
        return ConsistencyResult(
            INSUFFICIENT,
            "duplicate_evidence_ids",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code="DUPLICATE_EVIDENCE_IDS",
                    stage="consistency",
                    message=(
                        "each claim-evidence pair and audit must have one "
                        "candidate per stage"
                    ),
                    details={"evidence_ids": list(duplicates)},
                ),
            ),
        )

    if set(primary_by_id) != set(lifecycle_by_id):
        missing = sorted(set(primary_by_id) - set(lifecycle_by_id))
        unexpected = sorted(set(lifecycle_by_id) - set(primary_by_id))
        return ConsistencyResult(
            INSUFFICIENT,
            "lifecycle_evidence_set_mismatch",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code="LIFECYCLE_EVIDENCE_SET_MISMATCH",
                    stage="consistency",
                    message=(
                        "primary and lifecycle stages resolved different "
                        "evidence IDs"
                    ),
                    details={
                        "missing_from_lifecycle": missing,
                        "unexpected_in_lifecycle": unexpected,
                    },
                ),
            ),
        )

    if not primary_by_id and any(row.observed for row in lifecycle.audit_rows):
        return ConsistencyResult(
            INSUFFICIENT,
            "lifecycle_audit_observed_without_fact",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code="LIFECYCLE_AUDIT_OBSERVED_WITHOUT_FACT",
                    stage="consistency",
                    message=(
                        "lifecycle audit reports an observed relation but neither "
                        "stage produced a grounded fact"
                    ),
                    details={},
                ),
            ),
        )

    merged_facts: list[GroundedScenarioFact] = []
    conflicts: list[dict[str, Any]] = []
    for evidence_id in sorted(primary_by_id):
        primary_ground = primary_by_id[evidence_id]
        lifecycle_ground = lifecycle_by_id[evidence_id]
        try:
            merged = merge_lifecycle_fact_values(
                primary_ground.fact,
                lifecycle_ground.fact,
                audit=audit_by_id.get(evidence_id),
            )
        except LifecycleFactConflict as error:
            conflicts.append(
                {
                    "evidence_id": evidence_id,
                    "conflicts": list(error.conflicts),
                }
            )
            continue
        selected = (
            lifecycle_ground
            if merged.preferred_stage == "lifecycle"
            else primary_ground
        )
        merged_facts.append(replace(selected, fact=merged.fact))

    if conflicts:
        return ConsistencyResult(
            INSUFFICIENT,
            "lifecycle_semantic_conflict",
            primary_candidates=primary_candidates,
            diagnostics=(
                Diagnostic(
                    code="LIFECYCLE_SEMANTIC_CONFLICT",
                    stage="consistency",
                    message=(
                        "primary extraction and lifecycle normalization disagree "
                        "on fields that cannot be merged safely"
                    ),
                    details={"conflicts": conflicts},
                ),
            ),
        )

    return ConsistencyResult(
        SUPPORTED,
        "primary_and_lifecycle_consistent",
        facts=tuple(sorted(merged_facts, key=lambda row: row.evidence_id)),
        primary_candidates=primary_candidates,
    )


__all__ = [
    "CORE_FACT_FIELDS",
    "HARD_FACT_FIELDS",
    "TIME_FACT_FIELDS",
    "LifecycleFactConflict",
    "LifecycleFactMerge",
    "merge_lifecycle_fact_values",
    "require_lifecycle_consistency",
]
