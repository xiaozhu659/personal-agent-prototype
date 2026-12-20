"""Host enforcement of an actor's own reviewed or structured constraints.

The original synthetic V34A03 actor already states that after 21:20 they only
retain quiet activities.  That fact was present in the reviewed state, but the
legacy state had no structured boundary field.  This module records the
missing machine-readable interpretation explicitly for that exact synthetic
case and also reads future ``ActorState.boundaries`` entries.

This is not free-text inference.  A compiled entry activates only when the
exact actor, scenario, fact id, and fact text are present.  A future imported
profile must be compiled into auditable structured constraints before it can
use this layer.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
from typing import Any, Iterable

from contracts import (
    ActorState,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    RuleTerms,
)


SCHEMA = "relationship-fitting-room-v55-settled-constraints-policy-v1"
CHECK_SCHEMA = "relationship-fitting-room-v55-settled-constraints-check-v1"
CONFLICT_CODE = "DECISION_OWN_SETTLED_BOUNDARY_CONFLICT"
SOURCE_INVALID_CODE = "OWN_SETTLED_CONSTRAINT_SOURCE_INVALID"
PROPOSAL_ACTIONS = frozenset({"propose", "counterpropose"})
DAY_END_MINUTE = 24 * 60


@dataclass(frozen=True)
class SettledConstraint:
    constraint_id: str
    actor_id: str
    scenario_id: str | None
    blocked_effect: str
    forbidden_from_minute: int | None
    forbidden_until_minute: int | None
    source_kind: str
    source_id: str
    source_statement_sha256: str


@dataclass(frozen=True)
class CompiledConstraint:
    constraint_id: str
    actor_id: str
    scenario_id: str
    blocked_effect: str
    forbidden_from_minute: int
    forbidden_until_minute: int
    source_fact_id: str
    source_fact_text: str


# This is the missing structured interpretation of an already reviewed fact.
# It is deliberately tied to a synthetic development case; it is not a claim
# that arbitrary Chinese text can be converted into constraints safely.
COMPILED_SCENE_CONSTRAINTS = (
    CompiledConstraint(
        constraint_id="v34a03-wenzhou-quiet-after-2120",
        actor_id="synthetic-wenzhou",
        scenario_id="V34A03",
        blocked_effect="announce_visitor_in_simulation",
        forbidden_from_minute=21 * 60 + 20,
        forbidden_until_minute=22 * 60,
        source_fact_id="V34A03-synthetic-wenzhou-F1",
        source_fact_text="我二十一点二十分后只愿意保留安静活动。",
    ),
)


class SettledConstraintError(RuntimeError):
    """A proposal conflicts with the current actor's own settled constraint."""

    def __init__(self, message: str, record: dict[str, Any]) -> None:
        super().__init__(message)
        self.code = CONFLICT_CODE
        self.record = deepcopy(record)


class SettledConstraintPolicyError(RuntimeError):
    """A compiled constraint no longer matches the reviewed source state."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = SOURCE_INVALID_CODE


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _compile_for_state(
    actor_id: str,
    scenario_id: str,
    state: ActorState,
) -> list[SettledConstraint]:
    facts = {item.fact_id: item for item in state.facts}
    constraints: list[SettledConstraint] = []
    for compiled in COMPILED_SCENE_CONSTRAINTS:
        if (
            compiled.actor_id != actor_id
            or compiled.scenario_id != scenario_id
        ):
            continue
        fact = facts.get(compiled.source_fact_id)
        if fact is None or fact.text != compiled.source_fact_text:
            raise SettledConstraintPolicyError(
                "已编译的己方场景约束找不到完全一致的原始事实；"
                "主机拒绝退化为自由文本猜测"
            )
        constraints.append(
            SettledConstraint(
                constraint_id=compiled.constraint_id,
                actor_id=compiled.actor_id,
                scenario_id=compiled.scenario_id,
                blocked_effect=compiled.blocked_effect,
                forbidden_from_minute=compiled.forbidden_from_minute,
                forbidden_until_minute=compiled.forbidden_until_minute,
                source_kind="compiled_own_confirmed_fact",
                source_id=compiled.source_fact_id,
                source_statement_sha256=_sha256_text(fact.text),
            )
        )
    for boundary in state.boundaries:
        if not boundary.effect:
            continue
        constraints.append(
            SettledConstraint(
                constraint_id=f"actor-boundary:{boundary.code}",
                actor_id=actor_id,
                scenario_id=None,
                blocked_effect=boundary.effect,
                forbidden_from_minute=None,
                forbidden_until_minute=None,
                source_kind="reviewed_actor_state_boundary",
                source_id=boundary.code,
                source_statement_sha256=_sha256_text(boundary.text),
            )
        )
    return constraints


def active_constraints_for_state(
    actor_id: str,
    scenario: Any,
    state: ActorState,
) -> list[SettledConstraint]:
    """Return constraints relevant to this public scenario for one actor."""

    if state.actor_id != actor_id:
        raise SettledConstraintPolicyError(
            "当前行动者编号与其私人状态不一致"
        )
    constraints = _compile_for_state(
        actor_id,
        scenario.scenario_id,
        state,
    )
    requested = set(scenario.requested_effects)
    return [
        item for item in constraints
        if item.blocked_effect in requested
    ]


def _relevant_constraints(
    actor_id: str,
    scenario_id: str,
    state: ActorState,
    requested_effects: Iterable[str],
) -> list[SettledConstraint]:
    requested = set(requested_effects)
    return [
        item for item in _compile_for_state(actor_id, scenario_id, state)
        if item.blocked_effect in requested
    ]


def _forbidden_interval(
    constraint: SettledConstraint,
) -> tuple[int, int]:
    if (
        constraint.forbidden_from_minute is None
        or constraint.forbidden_until_minute is None
    ):
        return 0, DAY_END_MINUTE
    return (
        constraint.forbidden_from_minute,
        constraint.forbidden_until_minute,
    )


def _available_minutes(
    *,
    effect: str,
    start_minute: int,
    end_minute: int,
    constraints: Iterable[SettledConstraint],
) -> int:
    """Count minutes in the actor's own range not covered by a constraint."""

    blocked: list[tuple[int, int]] = []
    for constraint in constraints:
        if constraint.blocked_effect != effect:
            continue
        forbidden_start, forbidden_end = _forbidden_interval(constraint)
        left = max(start_minute, forbidden_start)
        right = min(end_minute, forbidden_end)
        if left < right:
            blocked.append((left, right))
    blocked.sort()
    cursor = start_minute
    available = 0
    for left, right in blocked:
        if right <= cursor:
            continue
        if left > cursor:
            available += left - cursor
        cursor = max(cursor, right)
        if cursor >= end_minute:
            break
    if cursor < end_minute:
        available += end_minute - cursor
    return available


def _constraint_record(
    constraint: SettledConstraint,
) -> dict[str, Any]:
    return {
        "constraint_id": constraint.constraint_id,
        "actor_id": constraint.actor_id,
        "scenario_id": constraint.scenario_id or "current_scenario",
        "blocked_effect": constraint.blocked_effect,
        "forbidden_from_minute": constraint.forbidden_from_minute,
        "forbidden_until_minute": constraint.forbidden_until_minute,
        "applies_all_day": (
            constraint.forbidden_from_minute is None
            and constraint.forbidden_until_minute is None
        ),
        "source_kind": constraint.source_kind,
        "source_id": constraint.source_id,
        "source_statement_sha256": constraint.source_statement_sha256,
    }


def settled_constraint_policy(
    context: DecisionContext,
) -> dict[str, Any]:
    """Describe the current actor's proposal space without exposing others."""

    constraints = _relevant_constraints(
        context.actor_id,
        context.scenario.scenario_id,
        context.private_state,
        context.scenario.requested_effects,
    )
    available_effects = [
        effect
        for effect in context.scenario.requested_effects
        if _available_minutes(
            effect=effect,
            start_minute=context.private_state.acceptable_start_minute,
            end_minute=context.private_state.acceptable_end_minute,
            constraints=constraints,
        ) > 0
    ]
    proposal_allowed = bool(available_effects)
    return {
        "schema": SCHEMA,
        "actor_id": context.actor_id,
        "scenario_id": context.scenario.scenario_id,
        "constraints": [
            _constraint_record(item) for item in constraints
        ],
        "proposal_effects_with_available_own_time": available_effects,
        "proposal_allowed": proposal_allowed,
        "counterproposal_allowed_by_settled_constraints": proposal_allowed,
        "restriction_reason_code": (
            "own_settled_constraint_leaves_proposal_time"
            if proposal_allowed
            else "own_settled_constraint_closes_proposal_space"
        ),
        "source_scope": "current_actor_private_state_and_public_scenario_only",
        "other_actor_state_included": False,
        "free_text_inference_used": False,
        "host_enforced_before_model_review": True,
    }


def narrow_allowed_actions(
    allowed_actions: Iterable[str],
    context: DecisionContext,
) -> list[str]:
    """Remove both proposal actions when no own acceptable effect remains."""

    allowed = list(allowed_actions)
    policy = settled_constraint_policy(context)
    if not policy["proposal_allowed"]:
        allowed = [
            action for action in allowed
            if action not in PROPOSAL_ACTIONS
        ]
    return allowed


def _candidate_conflicts(
    *,
    constraints: Iterable[SettledConstraint],
    terms: RuleTerms | None,
) -> tuple[list[str], list[dict[str, Any]]]:
    if not isinstance(terms, RuleTerms):
        return [], []
    candidate_effects = list(terms.effects)
    if (
        type(terms.start_minute) is not int
        or type(terms.end_minute) is not int
        or terms.end_minute <= terms.start_minute
    ):
        return candidate_effects, []
    conflicts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for constraint in constraints:
        if (
            constraint.constraint_id in seen
            or constraint.blocked_effect not in candidate_effects
        ):
            continue
        forbidden_start, forbidden_end = _forbidden_interval(constraint)
        if (
            terms.start_minute < forbidden_end
            and terms.end_minute > forbidden_start
        ):
            seen.add(constraint.constraint_id)
            conflicts.append(_constraint_record(constraint))
    return candidate_effects, conflicts


def evaluate_settled_constraints(
    context: DecisionContext,
    draft: DecisionDraft,
) -> dict[str, Any]:
    constraints = _relevant_constraints(
        context.actor_id,
        context.scenario.scenario_id,
        context.private_state,
        context.scenario.requested_effects,
    )
    candidate_effects: list[str] = []
    conflicts: list[dict[str, Any]] = []
    if draft.action in PROPOSAL_ACTIONS:
        candidate_effects, conflicts = _candidate_conflicts(
            constraints=constraints,
            terms=draft.terms,
        )
    accepted = not conflicts
    return {
        "schema": CHECK_SCHEMA,
        "actor_id": context.actor_id,
        "scenario_id": context.scenario.scenario_id,
        "candidate_action": draft.action,
        "candidate_effects": candidate_effects,
        "candidate_start_minute": (
            draft.terms.start_minute
            if isinstance(draft.terms, RuleTerms)
            else None
        ),
        "candidate_end_minute": (
            draft.terms.end_minute
            if isinstance(draft.terms, RuleTerms)
            else None
        ),
        "accepted": accepted,
        "result_code": (
            "OWN_SETTLED_CONSTRAINTS_SATISFIED"
            if accepted
            else CONFLICT_CODE
        ),
        "conflicts": conflicts,
        "enforcement_stage": "host_before_model_review",
        "action_appended": False if not accepted else None,
        "other_actor_state_included": False,
    }


def check_settled_constraints(
    context: DecisionContext,
    draft: DecisionDraft,
) -> dict[str, Any]:
    record = evaluate_settled_constraints(context, draft)
    if not record["accepted"]:
        raise SettledConstraintError(
            "当前行动者的己方已确认边界禁止候选条款中的效果和时段；"
            "主机在调用复核前拒绝写入公开历史",
            record,
        )
    return record


def check_settled_constraints_for_state(
    *,
    actor_id: str,
    scenario: Any,
    state: ActorState,
    draft: DecisionDraft,
    limits: DecisionLimits | None = None,
) -> dict[str, Any]:
    context = DecisionContext(
        actor_id=actor_id,
        round_index=1,
        scenario=scenario,
        private_state=state,
        public_history=(),
        limits=limits or DecisionLimits(),
    )
    return check_settled_constraints(context, draft)


__all__ = [
    "CHECK_SCHEMA",
    "COMPILED_SCENE_CONSTRAINTS",
    "CONFLICT_CODE",
    "CompiledConstraint",
    "PROPOSAL_ACTIONS",
    "SCHEMA",
    "SOURCE_INVALID_CODE",
    "SettledConstraint",
    "SettledConstraintError",
    "SettledConstraintPolicyError",
    "active_constraints_for_state",
    "check_settled_constraints",
    "check_settled_constraints_for_state",
    "evaluate_settled_constraints",
    "narrow_allowed_actions",
    "settled_constraint_policy",
]
