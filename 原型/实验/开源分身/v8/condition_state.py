"""Deterministic comparison of structured conditions against scene facts."""

from __future__ import annotations

from collections.abc import Sequence

from structured_models import (
    ConditionClause,
    ConditionEvaluation,
    ConditionSpec,
    ScenarioFact,
)


def _core_matches(fact: ScenarioFact, clause: ConditionClause) -> bool:
    return (
        fact.kind == clause.kind
        and fact.subject == clause.subject
        and fact.predicate == clause.predicate
    )


def _fact_satisfies(
    fact: ScenarioFact,
    clause: ConditionClause,
) -> tuple[bool, str]:
    if clause.object and fact.object != clause.object:
        return False, "object_mismatch"
    if fact.polarity != clause.polarity:
        return False, "polarity_mismatch"
    if clause.status and fact.status != clause.status:
        return False, "status_mismatch"
    if clause.weekday is not None:
        if fact.weekday is None:
            return False, "weekday_unknown"
        if fact.weekday != clause.weekday:
            return False, "weekday_mismatch"
    if clause.clock_after is not None:
        if fact.clock_minutes is None:
            return False, "clock_unknown"
        if fact.clock_minutes < clause.clock_after:
            return False, "before_clock_lower_bound"
    if clause.clock_before is not None:
        if fact.clock_minutes is None:
            return False, "clock_unknown"
        if fact.clock_minutes >= clause.clock_before:
            return False, "at_or_after_clock_upper_bound"
    if clause.unit and fact.unit != clause.unit:
        return False, "unit_mismatch"
    if (
        clause.quantity_gte is not None
        or clause.quantity_lte is not None
        or clause.quantity_eq is not None
    ):
        if fact.quantity is None:
            return False, "quantity_unknown"
        if (
            clause.quantity_gte is not None
            and fact.quantity < clause.quantity_gte
        ):
            return False, "quantity_below_lower_bound"
        if (
            clause.quantity_lte is not None
            and fact.quantity > clause.quantity_lte
        ):
            return False, "quantity_above_upper_bound"
        if (
            clause.quantity_eq is not None
            and fact.quantity != clause.quantity_eq
        ):
            return False, "quantity_not_equal"
    return True, "matched"


def evaluate_condition(
    spec: ConditionSpec,
    facts: Sequence[ScenarioFact],
) -> ConditionEvaluation:
    """Evaluate one conjunction without consulting question or answer text."""
    if not spec.all_of:
        return ConditionEvaluation("holds", "unconditional")

    matched_indexes: set[int] = set()
    failed_indexes: set[int] = set()
    unknown_clauses = 0
    any_failed = False

    for clause_index, clause in enumerate(spec.all_of):
        core_rows = [
            (index, fact)
            for index, fact in enumerate(facts)
            if _core_matches(fact, clause)
        ]
        if not core_rows:
            unknown_clauses += 1
            continue

        clause_satisfied = False
        clause_failed = False
        for index, fact in core_rows:
            fact_matches, reason = _fact_satisfies(fact, clause)
            if fact_matches:
                matched_indexes.add(index)
                clause_satisfied = True
                break
            clause_failed = True
            failed_indexes.add(index)
        if clause_satisfied:
            continue
        if clause_failed:
            any_failed = True
        else:
            unknown_clauses += 1

    if any_failed:
        return ConditionEvaluation(
            "fails",
            "explicit_scene_fact_conflicts_with_condition",
            tuple(sorted(matched_indexes)),
            tuple(sorted(failed_indexes)),
        )
    if unknown_clauses:
        return ConditionEvaluation(
            "unknown",
            "required_scene_fact_missing_or_ambiguous",
            tuple(sorted(matched_indexes)),
            tuple(sorted(failed_indexes)),
        )
    return ConditionEvaluation(
        "holds",
        "all_structured_clauses_hold",
        tuple(sorted(matched_indexes)),
    )
