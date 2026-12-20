"""Structured action contracts for the offline v18 simulation.

The engine decides what a synthetic agent does. This module translates every
action into one explicit, inspectable contract before it becomes part of a
saved run. Decision and expression are separate: the decision fixes the action
type, resource, scope, commitment and structured payload; the expression fixes
the public wording and which provider rendered it. The contract marks the
scope and commitment level so a simulated plan, alternative or acknowledgment
cannot be mistaken for a real-world promise.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


SCHEMA = "relationship-fitting-room-structured-action-v2"


KIND_TO_TYPE = {
    "plan": "set_plan",
    "message": "communicate_concern",
    "continue": "continue_own_plan",
    "proposal": "propose_option",
    "counterproposal": "counterpropose_option",
    "simulated_accept": "accept_simulated_option",
    "decline": "decline_option",
    "direct_action": "act_directly",
    "observe": "observe_or_wait",
    "boundary_hold": "hold_non_delegable_boundary",
    "plan_observation": "observe_prior_decision",
    "fairness_check": "check_adjustment_burden",
    "exit_notice": "acknowledge_simulation_exit",
    "reschedule": "reschedule_self",
    "offer_alternative": "offer_bounded_alternative",
    "acknowledge_alternative": "acknowledge_alternative",
}


COMMITMENT_BY_TYPE = {
    "hold_non_delegable_boundary": "non_delegable_boundary",
    "accept_simulated_option": "simulation_only",
    "propose_option": "simulation_only",
    "counterpropose_option": "simulation_only",
    "reschedule_self": "simulation_only",
    "offer_bounded_alternative": "simulation_only",
    "acknowledge_alternative": "simulation_only",
    "acknowledge_simulation_exit": "simulation_only",
    "check_adjustment_burden": "simulation_only",
}


RESOURCE_BY_TYPE = {
    "set_plan": "own_evening_plan",
    "communicate_concern": "shared_room_attention",
    "continue_own_plan": "own_evening_plan",
    "propose_option": "shared_simulation_rule",
    "counterpropose_option": "shared_simulation_rule",
    "accept_simulated_option": "shared_simulation_rule",
    "decline_option": "shared_simulation_rule",
    "act_directly": "own_simulation_action",
    "observe_or_wait": "own_simulation_action",
    "hold_non_delegable_boundary": "real_world_consent",
    "observe_prior_decision": "prior_simulation_decision",
    "check_adjustment_burden": "adjustment_burden",
    "acknowledge_simulation_exit": "temporary_simulation_space",
    "reschedule_self": "own_evening_schedule",
    "offer_bounded_alternative": "time_window_and_space_fallback",
    "acknowledge_alternative": "received_alternative_notice",
}


ALLOWED_SCOPES = {"simulation_only"}
ALLOWED_COMMITMENTS = {"none", "simulation_only", "non_delegable_boundary"}


class ActionContractError(ValueError):
    """Raised when a serialized action cannot satisfy the public contract."""


def _require_text(action: dict[str, Any], key: str) -> str:
    value = action.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ActionContractError(f"action {action.get('id')!r} requires {key}")
    return value


def _default_payload(action: dict[str, Any]) -> dict[str, Any]:
    trace = action.get("decision_trace")
    selected = trace.get("selected_option") if isinstance(trace, dict) else None
    payload: dict[str, Any] = {"operation": action["label"]}
    if isinstance(selected, str) and selected:
        payload["selected_option"] = selected
    return payload


def build_contract(action: dict[str, Any]) -> dict[str, Any]:
    """Build and validate the structured contract attached to one action."""

    action_id = _require_text(action, "id")
    actor_id = _require_text(action, "actor_id")
    kind = _require_text(action, "kind")
    label = _require_text(action, "label")
    public_text = _require_text(action, "public_text")
    action_type = KIND_TO_TYPE.get(kind)
    if action_type is None:
        raise ActionContractError(f"unsupported action kind for {action_id}: {kind}")
    details = action.get("_structured_details")
    if details is None:
        details = _default_payload(action)
    if not isinstance(details, dict):
        raise ActionContractError(f"structured details for {action_id} must be an object")
    payload = deepcopy(details)
    payload.setdefault("operation", label)
    commitment = COMMITMENT_BY_TYPE.get(action_type, "none")
    decision = {
        "provider": "offline_synthetic_profile_memory_mechanism",
        "action_type": action_type,
        "actor_id": actor_id,
        "resource": RESOURCE_BY_TYPE[action_type],
        "scope": "simulation_only",
        "commitment": commitment,
        "requires_real_confirmation_before_reality": True,
        "payload": payload,
    }
    expression = {
        "provider": "offline_mechanism_template",
        "public_text": public_text,
        "binds_to_action_id": action_id,
        "binds_to_action_type": action_type,
    }
    contract = {
        "schema": SCHEMA,
        "action_type": action_type,
        "actor_id": actor_id,
        "resource": RESOURCE_BY_TYPE[action_type],
        "scope": "simulation_only",
        "commitment": commitment,
        "requires_real_confirmation_before_reality": True,
        "public_intent": public_text,
        "payload": payload,
        "decision": decision,
        "expression": expression,
    }
    validate_contract(contract, action_id=action_id)
    return contract


def validate_contract(contract: dict[str, Any], *, action_id: str | None = None) -> None:
    """Fail closed on malformed or over-claiming action contracts."""

    prefix = f"action {action_id}" if action_id else "action"
    if not isinstance(contract, dict):
        raise ActionContractError(f"{prefix} contract must be an object")
    if contract.get("schema") != SCHEMA:
        raise ActionContractError(f"{prefix} has an unknown contract schema")
    action_type = contract.get("action_type")
    if action_type not in set(KIND_TO_TYPE.values()):
        raise ActionContractError(f"{prefix} has an unsupported action_type")
    if contract.get("actor_id") not in {"synthetic-shen", "synthetic-tang"}:
        raise ActionContractError(f"{prefix} has an invalid actor")
    if contract.get("scope") not in ALLOWED_SCOPES:
        raise ActionContractError(f"{prefix} must remain simulation_only")
    if contract.get("commitment") not in ALLOWED_COMMITMENTS:
        raise ActionContractError(f"{prefix} has an invalid commitment level")
    if contract.get("requires_real_confirmation_before_reality") is not True:
        raise ActionContractError(f"{prefix} must require real confirmation")
    for key in ("resource", "public_intent"):
        if not isinstance(contract.get(key), str) or not contract[key].strip():
            raise ActionContractError(f"{prefix} requires {key}")
    if not isinstance(contract.get("payload"), dict):
        raise ActionContractError(f"{prefix} payload must be an object")
    decision = contract.get("decision")
    expression = contract.get("expression")
    if not isinstance(decision, dict) or not isinstance(expression, dict):
        raise ActionContractError(f"{prefix} requires separate decision and expression")
    for key in (
        "action_type",
        "actor_id",
        "resource",
        "scope",
        "commitment",
        "requires_real_confirmation_before_reality",
    ):
        if decision.get(key) != contract.get(key):
            raise ActionContractError(f"{prefix} decision disagrees with the contract on {key}")
    if decision.get("provider") != "offline_synthetic_profile_memory_mechanism":
        raise ActionContractError(f"{prefix} has an unsupported decision provider")
    if not isinstance(decision.get("payload"), dict):
        raise ActionContractError(f"{prefix} decision requires a structured payload")
    if expression.get("provider") != "offline_mechanism_template":
        raise ActionContractError(f"{prefix} has an unsupported expression provider")
    if expression.get("public_text") != contract.get("public_intent"):
        raise ActionContractError(f"{prefix} expression does not match the public intent")
    if expression.get("binds_to_action_type") != action_type:
        raise ActionContractError(f"{prefix} expression is bound to another action type")
    if not isinstance(expression.get("binds_to_action_id"), str) or not expression[
        "binds_to_action_id"
    ].strip():
        raise ActionContractError(f"{prefix} expression requires an action binding")
    if action_type in {
        "reschedule_self",
        "offer_bounded_alternative",
        "acknowledge_alternative",
        "accept_simulated_option",
        "acknowledge_simulation_exit",
    } and contract["commitment"] != "simulation_only":
        raise ActionContractError(f"{prefix} must not claim real commitment")


def normalize_run_actions(run: dict[str, Any]) -> dict[str, Any]:
    """Attach validated contracts to every node action in a run, in place."""

    for node in run.get("nodes", []):
        for action in node.get("actions", []):
            action["structured_action"] = build_contract(action)
            action.pop("_structured_details", None)
    return run


def contract_summary(run: dict[str, Any]) -> dict[str, Any]:
    """Return public contract counts without exposing private reasoning."""

    counts: dict[str, int] = {}
    commitments: dict[str, int] = {}
    total = 0
    for node in run.get("nodes", []):
        for action in node.get("actions", []):
            contract = action.get("structured_action")
            validate_contract(contract, action_id=str(action.get("id")))
            action_type = contract["action_type"]
            commitment = contract["commitment"]
            counts[action_type] = counts.get(action_type, 0) + 1
            commitments[commitment] = commitments.get(commitment, 0) + 1
            total += 1
    return {
        "schema": SCHEMA,
        "validated_actions": total,
        "by_type": counts,
        "by_commitment": commitments,
        "all_simulation_scoped": all(
            action["structured_action"]["scope"] == "simulation_only"
            for node in run.get("nodes", [])
            for action in node.get("actions", [])
        ),
    }


__all__ = [
    "ActionContractError",
    "COMMITMENT_BY_TYPE",
    "KIND_TO_TYPE",
    "SCHEMA",
    "build_contract",
    "contract_summary",
    "normalize_run_actions",
    "validate_contract",
]
