"""Host enforcement of an actor's existing counterproposal willingness.

``willingness_to_counter`` is part of the reviewed v33 private actor state.
It means whether this actor is willing to issue a counterproposal, not whether
the other actor's offer is acceptable.  A false value therefore narrows only
``counterpropose``; it does not ban a first proposal or decide any other
action on the actor's behalf.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable

from contracts import ActorState, DecisionContext, DecisionDraft


SCHEMA = "relationship-fitting-room-v56-counter-willingness-policy-v1"
CHECK_SCHEMA = "relationship-fitting-room-v56-counter-willingness-check-v1"
DECLINED_CODE = "DECISION_COUNTERPROPOSAL_DECLINED_BY_ACTOR"


class CounterWillingnessError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = DECLINED_CODE


def actor_counter_policy_for_state(
    actor_id: str,
    state: ActorState,
) -> dict[str, Any]:
    """Describe one actor's counterproposal permission."""

    willing = state.willingness_to_counter is True
    return {
        "schema": SCHEMA,
        "actor_id": actor_id,
        "willingness_to_counter": willing,
        "counterproposal_allowed": willing,
        "restriction_reason_code": (
            "actor_allows_counterproposal"
            if willing
            else "actor_declines_counterproposal"
        ),
        "source_scope": "current_actor_private_state_only",
        "applies_only_to_action": "counterpropose",
        "other_actor_state_included": False,
        "host_enforced_before_model_review": True,
    }


def actor_counter_policy(context: DecisionContext) -> dict[str, Any]:
    return actor_counter_policy_for_state(
        context.actor_id,
        context.private_state,
    )


def narrow_allowed_actions(
    allowed_actions: Iterable[str],
    context: DecisionContext,
) -> list[str]:
    """Remove counterproposal when the current actor declines that action."""

    allowed = list(allowed_actions)
    if not actor_counter_policy(context)["counterproposal_allowed"]:
        allowed = [
            action for action in allowed
            if action != "counterpropose"
        ]
    return allowed


def check_counter_willingness_for_state(
    actor_id: str,
    state: ActorState,
    draft: DecisionDraft,
) -> dict[str, Any]:
    """Return a public-safe check record or fail closed."""

    policy = actor_counter_policy_for_state(actor_id, state)
    permitted = (
        draft.action != "counterpropose"
        or policy["counterproposal_allowed"]
    )
    record = {
        "schema": CHECK_SCHEMA,
        "actor_id": actor_id,
        "willingness_to_counter": policy[
            "willingness_to_counter"
        ],
        "counterproposal_allowed": policy[
            "counterproposal_allowed"
        ],
        "candidate_action": draft.action,
        "accepted": permitted,
        "result_code": (
            "COUNTER_WILLINGNESS_SATISFIED"
            if permitted
            else DECLINED_CODE
        ),
        "enforcement_stage": "host_before_model_review",
        "action_appended": False if not permitted else None,
    }
    if not permitted:
        raise CounterWillingnessError(
            "当前行动者明确不愿反提议，候选仍在提交 counterpropose；"
            "主机在调用复核前拒绝写入公开历史"
        )
    return deepcopy(record)


def check_counter_willingness(
    context: DecisionContext,
    draft: DecisionDraft,
) -> dict[str, Any]:
    return check_counter_willingness_for_state(
        context.actor_id,
        context.private_state,
        draft,
    )


__all__ = [
    "CHECK_SCHEMA",
    "CounterWillingnessError",
    "DECLINED_CODE",
    "SCHEMA",
    "actor_counter_policy",
    "actor_counter_policy_for_state",
    "check_counter_willingness",
    "check_counter_willingness_for_state",
    "narrow_allowed_actions",
]
