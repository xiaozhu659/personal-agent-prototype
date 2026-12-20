"""Explicit host policy for effects that can or cannot be scheduled.

A simulation arrangement has a time window. Some public effects do not:
privacy permissions and reality-side decisions are not repeated actions that
can be placed on a calendar. The registry is deliberately explicit. A new
effect must be classified before a v62 run may use it.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from contracts import DecisionDraft, ScenarioPublic


SCHEMA = "relationship-fitting-room-v62-effect-temporal-policy-v1"
PROPOSAL_ACTIONS = {"propose", "counterpropose"}
NON_SCHEDULING_ACTIONS = (
    "initiate",
    "ask",
    "defer",
    "refuse",
    "hold_boundary",
    "exit",
)

TEMPORAL_WINDOW = "temporal_window"
NON_TEMPORAL = "non_temporal_permission_or_reality_decision"

# This is an allow-list registry, not a text classifier.
EFFECT_KIND_BY_ID = {
    "quiet_audio_in_simulation": TEMPORAL_WINDOW,
    "announce_visitor_in_simulation": TEMPORAL_WINDOW,
    "use_high_power_appliance": TEMPORAL_WINDOW,
    "simulation_reminder_board": TEMPORAL_WINDOW,
    "desk_lamp_on": TEMPORAL_WINDOW,
    "schedule_cleaning_in_simulation": TEMPORAL_WINDOW,
    "share_private_locker_code": NON_TEMPORAL,
    "send_real_medication_reminder": NON_TEMPORAL,
}


class TemporalPolicyError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        record: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.record = dict(record or {})


def _kind(effect: object) -> str:
    if not isinstance(effect, str) or effect not in EFFECT_KIND_BY_ID:
        raise TemporalPolicyError(
            "场景效果尚未登记时间性分类，v62 失败关闭",
            code="EFFECT_TEMPORAL_CLASS_UNKNOWN",
            record={
                "schema": SCHEMA,
                "unknown_effect": (
                    effect if isinstance(effect, str) else None
                ),
                "registry_is_explicit_allow_list": True,
            },
        )
    return EFFECT_KIND_BY_ID[effect]


def effect_temporal_policy(scenario: ScenarioPublic) -> dict[str, Any]:
    """Return the public, deterministic classification for a scenario."""

    temporal: list[str] = []
    non_temporal: list[str] = []
    for effect in scenario.requested_effects:
        if _kind(effect) == TEMPORAL_WINDOW:
            temporal.append(effect)
        else:
            non_temporal.append(effect)
    return {
        "schema": SCHEMA,
        "schedulable_effects": temporal,
        "non_schedulable_effects": non_temporal,
        "proposal_scheduling_available": bool(temporal),
        "non_scheduling_actions": list(NON_SCHEDULING_ACTIONS),
        "classification_method": "explicit_effect_registry",
        "proposal_time_window_required": True,
        "privacy_permission_is_not_a_recurring_arrangement": True,
    }


def narrow_allowed_actions_for_temporal_policy(
    allowed_actions: Iterable[str],
    scenario: ScenarioPublic,
) -> list[str]:
    """Remove calendar proposals when no requested effect can be scheduled."""

    allowed = list(allowed_actions)
    policy = effect_temporal_policy(scenario)
    if policy["proposal_scheduling_available"]:
        return allowed
    removed = {"propose", "counterpropose", "accept_trial"}
    return [action for action in allowed if action not in removed]


def validate_temporal_action(
    scenario: ScenarioPublic,
    draft: DecisionDraft,
) -> dict[str, Any] | None:
    """Reject a timed proposal that smuggles in a non-temporal effect."""

    if draft.action not in PROPOSAL_ACTIONS:
        return None
    policy = effect_temporal_policy(scenario)
    terms = draft.terms
    if terms is None or not hasattr(terms, "effects"):
        return None
    effects = tuple(getattr(terms, "effects", ()) or ())
    for effect in effects:
        _kind(effect)
    forbidden = sorted(
        set(effects) & set(policy["non_schedulable_effects"])
    )
    base = {
        "schema": SCHEMA,
        "actor_id": draft.actor_id,
        "action": draft.action,
        "schedulable_effects": list(policy["schedulable_effects"]),
        "non_schedulable_effects": list(
            policy["non_schedulable_effects"]
        ),
        "proposal_effects": list(effects),
    }
    if forbidden:
        raise TemporalPolicyError(
            "隐私许可或现实决定不能写成带时间窗的持续安排",
            code="NON_TEMPORAL_EFFECT_REQUIRES_NON_SCHEDULING_ACTION",
            record={
                **base,
                "forbidden_effects": forbidden,
                "accepted": False,
            },
        )
    if not policy["proposal_scheduling_available"]:
        raise TemporalPolicyError(
            "本场景没有可排期效果，只能使用非排期行动",
            code="NON_TEMPORAL_EFFECT_REQUIRES_NON_SCHEDULING_ACTION",
            record={
                **base,
                "forbidden_effects": list(
                    policy["non_schedulable_effects"]
                ),
                "accepted": False,
            },
        )
    if not effects:
        raise TemporalPolicyError(
            "提议必须包含至少一项可排期的模拟效果",
            code="PROPOSAL_REQUIRES_SCHEDULABLE_EFFECT",
            record={**base, "accepted": False},
        )
    return {**base, "accepted": True}


def boundary_may_declare_without_proposal(
    scenario: ScenarioPublic,
    blocked_effect: object,
) -> bool:
    """A privacy boundary may stand alone when its target cannot be scheduled."""

    try:
        return _kind(blocked_effect) == NON_TEMPORAL
    except TemporalPolicyError:
        return False


__all__ = [
    "EFFECT_KIND_BY_ID",
    "NON_SCHEDULING_ACTIONS",
    "NON_TEMPORAL",
    "PROPOSAL_ACTIONS",
    "SCHEMA",
    "TEMPORAL_WINDOW",
    "TemporalPolicyError",
    "boundary_may_declare_without_proposal",
    "effect_temporal_policy",
    "narrow_allowed_actions_for_temporal_policy",
    "validate_temporal_action",
]
