"""Structured v20 action contracts with sealed controlled expression.

The synthetic mechanism first fixes the decision, including its public intent,
resource, scope and structured payload.  A separate typed-expression provider
may render that decision as grounded inference, but may not change it.  Every
action is rejected unless its expression was reviewed by the existing v38
validator and remains bound to the exact decision digest.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

from typed_expression import (
    ALLOWED_PROVIDERS,
    FIXED_UNCERTAINTY,
    MODEL_ID_PATTERN,
    MODEL_PORT_PROVIDER,
    PROVIDER as OFFLINE_TYPED_EXPRESSION_PROVIDER,
    RENDERER,
    SCHEMA as TYPED_EXPRESSION_SCHEMA,
    TypedExpressionResult,
    VALIDATOR,
)


SCHEMA = "relationship-fitting-room-structured-action-v4"
DECISION_PROVIDER = "offline_synthetic_profile_memory_mechanism"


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
    """Raised when an action or its expression cannot satisfy the contract."""


def _canonical(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _digest_ok(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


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


def build_decision_contract(action: dict[str, Any]) -> dict[str, Any]:
    """Freeze what the mechanism decided before any expression is generated."""

    action_id = _require_text(action, "id")
    actor_id = _require_text(action, "actor_id")
    kind = _require_text(action, "kind")
    label = _require_text(action, "label")
    public_intent = _require_text(action, "public_text")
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
        "provider": DECISION_PROVIDER,
        "action_type": action_type,
        "actor_id": actor_id,
        "resource": RESOURCE_BY_TYPE[action_type],
        "scope": "simulation_only",
        "commitment": commitment,
        "requires_real_confirmation_before_reality": True,
        "public_intent": public_intent,
        "payload": payload,
    }
    contract = {
        "schema": SCHEMA,
        "action_type": action_type,
        "actor_id": actor_id,
        "resource": RESOURCE_BY_TYPE[action_type],
        "scope": "simulation_only",
        "commitment": commitment,
        "requires_real_confirmation_before_reality": True,
        "public_intent": deepcopy(public_intent),
        "payload": deepcopy(payload),
        "decision": decision,
        "expression": None,
    }
    _validate_decision_shape(contract, action_id=action_id)
    return contract


def finalize_action_contract(
    action: dict[str, Any],
    result: TypedExpressionResult,
) -> dict[str, Any]:
    """Attach one validated typed expression without changing its decision."""

    if not isinstance(result, TypedExpressionResult):
        raise ActionContractError("expression result must be a TypedExpressionResult")
    contract = build_decision_contract(action)
    decision = contract["decision"]
    if result.decision_digest != _sha256(decision):
        raise ActionContractError("typed expression was validated against another decision")
    metadata = result.as_contract_metadata()
    expression = {
        "provider": result.provider_id,
        "public_text": result.rendered_text,
        "binds_to_action_id": action["id"],
        "binds_to_action_type": contract["action_type"],
        "binds_to_fixed_intent": decision["public_intent"],
        "typed_validation": metadata,
    }
    contract["public_intent"] = result.rendered_text
    contract["expression"] = expression
    validate_contract(contract, action_id=action["id"])
    return contract


def _validate_decision_shape(
    contract: dict[str, Any],
    *,
    action_id: str | None,
) -> None:
    prefix = f"action {action_id}" if action_id else "action"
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
    if not isinstance(decision, dict):
        raise ActionContractError(f"{prefix} requires a fixed decision")
    for key in (
        "action_type",
        "actor_id",
        "resource",
        "scope",
        "commitment",
        "requires_real_confirmation_before_reality",
        "payload",
    ):
        if decision.get(key) != contract.get(key):
            raise ActionContractError(f"{prefix} decision disagrees with the contract on {key}")
    if decision.get("provider") != DECISION_PROVIDER:
        raise ActionContractError(f"{prefix} has an unsupported decision provider")
    if not isinstance(decision.get("public_intent"), str) or not decision["public_intent"].strip():
        raise ActionContractError(f"{prefix} decision requires a fixed public intent")


def _expected_validation_digest(metadata: dict[str, Any]) -> str:
    return _sha256(
        {
            "schema": TYPED_EXPRESSION_SCHEMA,
            "provider": metadata["provider"],
            "provider_audit": metadata["provider_audit"],
            "validator": VALIDATOR,
            "renderer": RENDERER,
            "decision_digest": metadata["decision_digest"],
            "context_digest": metadata["context_digest"],
            "claims": metadata["claims"],
            "segments": metadata["segments"],
            "follow_up": metadata["follow_up"],
            "rendered_text": metadata["rendered_text"],
        }
    )


def _validate_provider_audit(
    audit: object,
    *,
    provider: str,
    metadata: dict[str, Any],
    prefix: str,
) -> None:
    expected_keys = {
        "kind",
        "model_id",
        "request_digest",
        "response_digest",
        "generation_calls",
        "external_model_calls",
    }
    if not isinstance(audit, dict) or set(audit) != expected_keys:
        raise ActionContractError(f"{prefix} has invalid provider audit metadata")
    if provider == OFFLINE_TYPED_EXPRESSION_PROVIDER:
        provider_ok = (
            audit["kind"] == "offline_deterministic"
            and audit["model_id"] is None
            and type(audit["external_model_calls"]) is int
            and audit["external_model_calls"] == 0
        )
    elif provider == MODEL_PORT_PROVIDER:
        model_id = audit["model_id"]
        provider_ok = (
            audit["kind"] == "injected_generative_client"
            and isinstance(model_id, str)
            and MODEL_ID_PATTERN.fullmatch(model_id) is not None
            and type(audit["external_model_calls"]) is int
            and audit["external_model_calls"] in {0, 1}
        )
    else:
        provider_ok = False
    if (
        not provider_ok
        or type(audit["generation_calls"]) is not int
        or audit["generation_calls"] != 1
        or not _digest_ok(audit["request_digest"])
        or not _digest_ok(audit["response_digest"])
        or audit["response_digest"]
        != _sha256(
            {
                "claims": metadata["claims"],
                "follow_up": metadata["follow_up"],
            }
        )
    ):
        raise ActionContractError(f"{prefix} has invalid provider audit binding")


def _validate_typed_metadata(
    metadata: object,
    *,
    decision: dict[str, Any],
    rendered_text: str,
    prefix: str,
) -> None:
    required_keys = {
        "schema",
        "provider",
        "provider_audit",
        "validator",
        "renderer",
        "validated",
        "decision_digest",
        "context_digest",
        "validation_digest",
        "context_evidence_ids",
        "source_evidence_ids",
        "claims",
        "segments",
        "follow_up",
        "rendered_text",
    }
    if not isinstance(metadata, dict) or set(metadata) != required_keys:
        raise ActionContractError(f"{prefix} has invalid typed-expression metadata")
    if (
        metadata["schema"] != TYPED_EXPRESSION_SCHEMA
        or metadata["provider"] not in ALLOWED_PROVIDERS
        or metadata["validator"] != VALIDATOR
        or metadata["renderer"] != RENDERER
        or metadata["validated"] is not True
        or metadata["follow_up"] is not None
        or metadata["rendered_text"] != rendered_text
    ):
        raise ActionContractError(f"{prefix} typed-expression validation is incomplete")
    for key in (
        "decision_digest",
        "context_digest",
        "validation_digest",
    ):
        if not _digest_ok(metadata[key]):
            raise ActionContractError(f"{prefix} has invalid {key}")
    if metadata["decision_digest"] != _sha256(decision):
        raise ActionContractError(f"{prefix} expression was validated for another decision")
    if metadata["validation_digest"] != _expected_validation_digest(metadata):
        raise ActionContractError(f"{prefix} typed-expression digest does not match")
    _validate_provider_audit(
        metadata["provider_audit"],
        provider=metadata["provider"],
        metadata=metadata,
        prefix=prefix,
    )
    context_ids = metadata["context_evidence_ids"]
    source_ids = metadata["source_evidence_ids"]
    if (
        not isinstance(context_ids, list)
        or not 1 <= len(context_ids) <= 3
        or any(not isinstance(item, str) or not item for item in context_ids)
        or len(set(context_ids)) != len(context_ids)
        or not isinstance(source_ids, list)
        or not source_ids
        or len(source_ids) != len(set(source_ids))
        or any(item not in context_ids for item in source_ids)
    ):
        raise ActionContractError(f"{prefix} typed-expression evidence binding is invalid")
    claims = metadata["claims"]
    segments = metadata["segments"]
    if (
        not isinstance(claims, list)
        or len(claims) != 1
        or not isinstance(segments, list)
        or len(segments) != 1
    ):
        raise ActionContractError(f"{prefix} typed expression must bind one controlled claim")
    claim = claims[0]
    segment = segments[0]
    if not isinstance(claim, dict) or not isinstance(segment, dict):
        raise ActionContractError(f"{prefix} typed-expression claim shape is invalid")
    if (
        claim.get("type") != "inference_text"
        or claim.get("status") != "inference"
        or claim.get("text") != decision["public_intent"]
        or claim.get("evidence_ids") != source_ids
        or claim.get("principle_ids") != []
        or claim.get("uncertainty") != FIXED_UNCERTAINTY
    ):
        raise ActionContractError(f"{prefix} typed claim rewrites the fixed decision")
    expected_segment = {
        "text": decision["public_intent"],
        "status": "inference",
        "evidence_ids": source_ids,
        "principle_ids": [],
        "uncertainty": FIXED_UNCERTAINTY,
    }
    if segment != expected_segment:
        raise ActionContractError(f"{prefix} reviewed segment mismatches the fixed decision")
    if rendered_text != f"{decision['public_intent']} {FIXED_UNCERTAINTY}":
        raise ActionContractError(f"{prefix} public text adds unsupported wording")


def validate_contract(
    contract: dict[str, Any],
    *,
    action_id: str | None = None,
    action_public_text: str | None = None,
) -> None:
    """Fail closed on malformed, unverified or over-claiming action contracts."""

    prefix = f"action {action_id}" if action_id else "action"
    if not isinstance(contract, dict) or contract.get("schema") != SCHEMA:
        raise ActionContractError(f"{prefix} has an unknown contract schema")
    _validate_decision_shape(contract, action_id=action_id)
    decision = contract["decision"]
    expression = contract.get("expression")
    if not isinstance(expression, dict):
        raise ActionContractError(f"{prefix} requires a separate typed expression")
    if expression.get("provider") not in ALLOWED_PROVIDERS:
        raise ActionContractError(f"{prefix} has an unsupported expression provider")
    if expression.get("public_text") != contract.get("public_intent"):
        raise ActionContractError(f"{prefix} expression does not match the public intent")
    if expression.get("binds_to_action_type") != contract["action_type"]:
        raise ActionContractError(f"{prefix} expression is bound to another action type")
    if not isinstance(expression.get("binds_to_action_id"), str) or not expression[
        "binds_to_action_id"
    ].strip():
        raise ActionContractError(f"{prefix} expression requires an action binding")
    if expression.get("binds_to_fixed_intent") != decision["public_intent"]:
        raise ActionContractError(f"{prefix} expression is bound to another mechanism intent")
    _validate_typed_metadata(
        expression.get("typed_validation"),
        decision=decision,
        rendered_text=expression["public_text"],
        prefix=prefix,
    )
    if (
        expression["provider"]
        != expression["typed_validation"]["provider"]
    ):
        raise ActionContractError(f"{prefix} expression provider disagrees with validation")
    if action_public_text is not None and action_public_text != expression["public_text"]:
        raise ActionContractError(f"{prefix} action text disagrees with its expression")
    if contract["action_type"] in {
        "reschedule_self",
        "offer_bounded_alternative",
        "acknowledge_alternative",
        "accept_simulated_option",
        "acknowledge_simulation_exit",
    } and contract["commitment"] != "simulation_only":
        raise ActionContractError(f"{prefix} must not claim real commitment")


def normalize_run_actions(run: dict[str, Any]) -> dict[str, Any]:
    """Validate every already-sealed action; never silently use a fallback template."""

    for node in run.get("nodes", []):
        for action in node.get("actions", []):
            contract = action.get("structured_action")
            if contract is None:
                raise ActionContractError(
                    f"action {action.get('id')} reached the artifact without typed validation"
                )
            if "_structured_details" in action:
                raise ActionContractError(
                    f"action {action.get('id')} retained an unsealed structured payload"
                )
            validate_contract(
                contract,
                action_id=str(action.get("id")),
                action_public_text=action.get("public_text"),
            )
    return run


def contract_summary(run: dict[str, Any]) -> dict[str, Any]:
    """Return public contract and validator counts without exposing private text."""

    counts: dict[str, int] = {}
    commitments: dict[str, int] = {}
    expression_providers: dict[str, int] = {}
    validators: dict[str, int] = {}
    validation_states: dict[str, int] = {}
    total = 0
    for node in run.get("nodes", []):
        for action in node.get("actions", []):
            contract = action.get("structured_action")
            validate_contract(
                contract,
                action_id=str(action.get("id")),
                action_public_text=action.get("public_text"),
            )
            action_type = contract["action_type"]
            commitment = contract["commitment"]
            expression = contract["expression"]
            metadata = expression["typed_validation"]
            counts[action_type] = counts.get(action_type, 0) + 1
            commitments[commitment] = commitments.get(commitment, 0) + 1
            expression_providers[expression["provider"]] = (
                expression_providers.get(expression["provider"], 0) + 1
            )
            validators[metadata["validator"]] = validators.get(metadata["validator"], 0) + 1
            status = "validated" if metadata["validated"] is True else "invalid"
            validation_states[status] = validation_states.get(status, 0) + 1
            total += 1
    return {
        "schema": SCHEMA,
        "validated_actions": total,
        "validated_typed_expressions": validation_states.get("validated", 0),
        "by_type": counts,
        "by_commitment": commitments,
        "by_expression_provider": expression_providers,
        "by_validator": validators,
        "all_simulation_scoped": all(
            action["structured_action"]["scope"] == "simulation_only"
            for node in run.get("nodes", [])
            for action in node.get("actions", [])
        ),
        "no_unvalidated_fallback": total == validation_states.get("validated", 0),
    }


__all__ = [
    "ActionContractError",
    "COMMITMENT_BY_TYPE",
    "DECISION_PROVIDER",
    "KIND_TO_TYPE",
    "SCHEMA",
    "build_decision_contract",
    "contract_summary",
    "finalize_action_contract",
    "normalize_run_actions",
    "validate_contract",
]
