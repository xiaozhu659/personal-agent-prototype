"""Local diagnostics and JSON Schema export for the frozen v41 candidate.

The v41 parser remains authoritative.  These helpers expose actionable field
paths for an already captured local candidate and prepare a portable schema
for a future explicitly authorized, schema-constrained live adapter.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V41_ROOT = RELATIONSHIP / "v41"
V33_ROOT = RELATIONSHIP / "v33"
for _root in (V41_ROOT, V33_ROOT):
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

from decision_contract import (  # noqa: E402
    CANDIDATE_SCHEMA,
    MAX_CANDIDATE_BYTES,
    DecisionContractError,
    context_from_generation_request,
    load_strict_json,
    parse_decision_candidate,
)


DIAGNOSTIC_SCHEMA = (
    "relationship-fitting-room-v42-decision-candidate-diagnostic-v1"
)
SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

_TOP_LEVEL = (
    "schema",
    "actor_id",
    "action",
    "topic",
    "reply_to",
    "terms",
    "question",
    "reason_code",
    "boundary",
    "trial_ready",
    "basis",
    "public_summary",
)
_FIELD_LIMITS = {
    "topic": 120,
    "question": 200,
    "public_summary": 200,
    "terms.topic": 120,
    "terms.resource": 120,
    "terms.scope": 120,
    "boundary.code": 64,
    "boundary.kind": 32,
    "boundary.blocked_effect": 64,
    "boundary.text": 180,
    "basis.source_id": 120,
    "basis.epistemic_status": 24,
    "basis.statement": 200,
}
_TEXT_PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\[\]]*")


def _text_problem(value: object, *, limit: int) -> str | None:
    if not isinstance(value, str):
        return "is_not_text"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "not_valid_utf8"
    if not value:
        return "is_empty"
    if value != value.strip():
        return "has_outer_whitespace"
    if len(value) > limit:
        return "exceeds_character_limit"
    if any(
        unicodedata.category(character).startswith("C")
        and character not in "\t"
        for character in value
    ):
        return "contains_forbidden_control_character"
    return None


def _issue(path: str, code: str, detail: str) -> dict[str, str]:
    return {"path": path, "code": code, "detail": detail}


def _scan_text_fields(candidate: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for field in ("topic", "question", "public_summary"):
        value = candidate.get(field)
        if value is None and field == "question":
            continue
        problem = _text_problem(value, limit=_FIELD_LIMITS[field])
        if problem is not None:
            issues.append(_issue(
                field,
                "DECISION_TEXT_INVALID",
                problem,
            ))
    terms = candidate.get("terms")
    if isinstance(terms, dict):
        for field in ("topic", "resource", "scope"):
            path = f"terms.{field}"
            problem = _text_problem(
                terms.get(field),
                limit=_FIELD_LIMITS[path],
            )
            if problem is not None:
                issues.append(_issue(
                    path,
                    "DECISION_TEXT_INVALID",
                    problem,
                ))
        for field in ("effects", "conditions"):
            values = terms.get(field)
            if not isinstance(values, list):
                continue
            limit = 80 if field == "effects" else 120
            for index, value in enumerate(values):
                problem = _text_problem(value, limit=limit)
                if problem is not None:
                    issues.append(_issue(
                        f"terms.{field}[{index}]",
                        "DECISION_TEXT_INVALID",
                        problem,
                    ))
    boundary = candidate.get("boundary")
    if isinstance(boundary, dict):
        for field in ("code", "kind", "blocked_effect", "text"):
            path = f"boundary.{field}"
            problem = _text_problem(
                boundary.get(field),
                limit=_FIELD_LIMITS[path],
            )
            if problem is not None:
                issues.append(_issue(
                    path,
                    "DECISION_TEXT_INVALID",
                    problem,
                ))
    basis = candidate.get("basis")
    if isinstance(basis, list):
        for index, item in enumerate(basis):
            if not isinstance(item, dict):
                continue
            for field in ("source_id", "epistemic_status", "statement"):
                path = f"basis[{index}].{field}"
                problem = _text_problem(
                    item.get(field),
                    limit=_FIELD_LIMITS[f"basis.{field}"],
                )
                if problem is not None:
                    issues.append(_issue(
                        path,
                        "DECISION_TEXT_INVALID",
                        problem,
                    ))
    return issues


def _structural_issues(candidate: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for key in _TOP_LEVEL:
        if key not in candidate:
            issues.append(_issue(
                key,
                "DECISION_CANDIDATE_INVALID",
                "missing_required_key",
            ))
    for key in sorted(set(candidate) - set(_TOP_LEVEL)):
        issues.append(_issue(
            key,
            "DECISION_CANDIDATE_INVALID",
            "unexpected_key",
        ))
    return issues


def _path_from_message(message: str) -> str:
    match = _TEXT_PATH.match(message)
    return match.group(0) if match else "$"


def _json_location(error: BaseException) -> dict[str, Any]:
    cause = error.__cause__
    if isinstance(cause, json.JSONDecodeError):
        return {
            "json_line": cause.lineno,
            "json_column": cause.colno,
            "json_position": cause.pos,
        }
    return {}


def diagnose_decision_candidate(
    request: object,
    raw_candidate: object,
) -> dict[str, Any]:
    """Return a field-level, text-free local diagnostic for one candidate."""

    result: dict[str, Any] = {
        "schema": DIAGNOSTIC_SCHEMA,
        "accepted": False,
        "stage": "request",
        "code": "",
        "message": "",
        "path": "$",
        "issues": [],
        "candidate_text_included": False,
    }
    try:
        context = context_from_generation_request(request)
    except DecisionContractError as error:
        result.update(
            stage="request",
            code=error.code,
            message=str(error),
        )
        return result
    try:
        candidate = load_strict_json(
            raw_candidate,
            limit=MAX_CANDIDATE_BYTES,
        )
    except DecisionContractError as error:
        result.update(
            stage="strict_json",
            code=error.code,
            message=str(error),
            **_json_location(error),
        )
        return result
    if not isinstance(candidate, dict):
        result.update(
            stage="structure",
            code="DECISION_CANDIDATE_INVALID",
            message="候选顶层必须是 JSON 对象",
            path="$",
        )
        return result

    issues = _structural_issues(candidate)
    issues.extend(_scan_text_fields(candidate))
    try:
        bundle = parse_decision_candidate(raw_candidate, context)
    except DecisionContractError as error:
        path = _path_from_message(str(error))
        if not any(item["path"] == path for item in issues):
            issues.insert(0, _issue(path, error.code, str(error)))
        result.update(
            accepted=False,
            stage="candidate_parse",
            code=error.code,
            message=str(error),
            path=path,
            issues=issues,
            **_json_location(error),
        )
        return result

    result.update(
        accepted=True,
        stage="complete",
        code="",
        message="",
        path="",
        issues=[],
        frame_digest=bundle.frame["frame_digest"],
        candidate_digest=bundle.candidate_digest,
    )
    return result


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


def _history_ids_for_rule(
    request: dict[str, Any],
    rule: str,
) -> list[str] | None:
    if "existing_other_actor_decision" not in rule:
        return None
    actions: set[str] | None = None
    if "with_action_in:" in rule:
        actions = set(rule.split("with_action_in:", 1)[1].split(","))
    actor_id = request["decision_context"]["actor_id"]
    ids = [
        item["decision_id"]
        for item in request["decision_context"]["public_history"]
        if item.get("actor_id") != actor_id
        and (actions is None or item.get("action") in actions)
    ]
    if rule.startswith("null_or_"):
        return ids + [None]  # type: ignore[list-item]
    return ids


def _action_override(
    request: dict[str, Any],
    field: str,
    rule: str,
) -> dict[str, Any]:
    history_ids = _history_ids_for_rule(request, rule)
    if history_ids is not None:
        return {"enum": history_ids}
    if rule == "must_be_null":
        return {"const": None}
    if rule == "must_be_object":
        return {"type": "object"}
    if rule == "must_be_non_null_text":
        return {"type": "string"}
    if rule == "null_or_object":
        return {
            "anyOf": [
                {"type": "object"},
                {"type": "null"},
            ]
        }
    if rule == "boolean_true_or_false":
        return {"type": "boolean"}
    if rule == "must_be_false":
        return {"const": False}
    raise ValueError(f"unsupported action field rule: {field}={rule}")


def decision_candidate_json_schema(request: object) -> dict[str, Any]:
    """Export a Draft 2020-12 structural schema for a concrete v41 request."""

    context_from_generation_request(request)
    assert isinstance(request, dict)
    contract = request["output_contract"]
    fields = contract["fields"]
    terms = contract["terms_schema"]["properties"]
    boundary = contract["boundary_schema"]["properties"]

    terms_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": contract["terms_schema"][
            "when_non_null_must_be_object_with_exact_keys"
        ],
        "properties": {
            "topic": {
                "type": "string",
                "maxLength": terms["topic"]["max_length"],
                "x-exact-text": True,
            },
            "resource": {
                "type": "string",
                "maxLength": terms["resource"]["max_length"],
                "x-exact-text": True,
            },
            "start_minute": {
                "type": "integer",
                "minimum": terms["start_minute"]["minimum"],
                "maximum": terms["start_minute"]["maximum"],
            },
            "end_minute": {
                "type": "integer",
                "minimum": terms["end_minute"]["minimum"],
                "maximum": terms["end_minute"]["maximum"],
            },
            "effects": {
                "type": "array",
                "maxItems": terms["effects"]["max_items"],
                "uniqueItems": True,
                "items": {
                    "type": "string",
                    "enum": terms["effects"]["each_item"][
                        "must_exactly_equal_one_of"
                    ],
                },
            },
            "conditions": {
                "type": "array",
                "maxItems": terms["conditions"]["max_items"],
                "uniqueItems": True,
                "items": {
                    "type": "string",
                    "maxLength": 120,
                    "x-exact-text": True,
                },
            },
            "scope": {"const": "simulation_only"},
        },
        "x-cross-field-rules": deepcopy(contract["terms_schema"]["numeric_rules"])
        + deepcopy(contract["terms_schema"]["collection_rules"]),
    }
    boundary_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": contract["boundary_schema"][
            "when_non_null_must_be_object_with_exact_keys"
        ],
        "properties": {
            "code": {
                "type": "string",
                "maxLength": boundary["code"]["max_length"],
                "x-exact-text": True,
            },
            "kind": {
                "type": "string",
                "enum": boundary["kind"]["enum"],
            },
            "blocked_effect": {
                "type": "string",
                "enum": boundary["blocked_effect"]["enum"],
            },
            "text": {
                "type": "string",
                "maxLength": boundary["text"]["max_length"],
                "x-exact-text": True,
            },
        },
        "x-binding-rule": contract["boundary_schema"]["binding_rule"],
    }
    basis_schema = {
        "type": "array",
        "minItems": 1,
        "maxItems": 3,
        "items": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "source_kind",
                "source_id",
                "epistemic_status",
                "statement",
            ],
            "properties": {
                "source_kind": {
                    "type": "string",
                    "enum": ["own", "public"],
                },
                "source_id": {
                    "type": "string",
                    "pattern": fields["reply_to"]["pattern"],
                    "maxLength": 120,
                },
                "epistemic_status": {
                    "type": "string",
                    "maxLength": 24,
                    "x-exact-text": True,
                },
                "statement": {
                    "type": "string",
                    "maxLength": 200,
                    "x-exact-text": True,
                },
            },
        },
        "x-binding-rules": deepcopy(contract["basis"]["binding_rules"]),
    }

    properties: dict[str, Any] = {
        "schema": {"const": CANDIDATE_SCHEMA},
        "actor_id": {"const": fields["actor_id"]["exact_value"]},
        "action": {
            "type": "string",
            "enum": deepcopy(fields["action"]["enum"]),
        },
        "topic": {
            "type": "string",
            "maxLength": fields["topic"]["max_length"],
            "x-exact-text": True,
        },
        "reply_to": _nullable({
            "type": "string",
            "pattern": fields["reply_to"]["pattern"],
        }),
        "terms": {
            "anyOf": [terms_schema, {"type": "null"}],
        },
        "question": _nullable({
            "type": "string",
            "maxLength": fields["question"]["max_length"],
            "x-exact-text": True,
        }),
        "reason_code": {
            "type": "string",
            "pattern": fields["reason_code"]["pattern"],
            "minLength": 2,
            "maxLength": 80,
        },
        "boundary": {
            "anyOf": [boundary_schema, {"type": "null"}],
        },
        "trial_ready": {"type": "boolean"},
        "basis": basis_schema,
        "public_summary": {
            "type": "string",
            "maxLength": 200,
            "x-exact-text": True,
        },
    }
    conditionals = []
    for action, rules in contract["action_field_requirements"].items():
        then: dict[str, Any] = {}
        for field, rule in rules.items():
            if rule == "must_be_false":
                then[field] = {"const": False}
            elif rule == "boolean_true_or_false":
                continue
            else:
                then[field] = _action_override(
                    request,
                    field,
                    rule,
                )
        conditionals.append({
            "if": {
                "properties": {"action": {"const": action}},
                "required": ["action"],
            },
            "then": {"properties": then},
        })
    return {
        "$schema": SCHEMA_DIALECT,
        "$id": "urn:relationship-fitting-room:v42:decision-candidate:v1",
        "title": "relationship-fitting-room v41 decision candidate",
        "description": (
            "Supplemental structural export. The frozen v41 strict parser "
            "remains authoritative for exact text, source binding and host "
            "semantics."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": list(_TOP_LEVEL),
        "properties": properties,
        "allOf": conditionals,
        "x-authoritative-parser": (
            "原型/实验/关系试衣间/v41/decision_contract.py:"
            "parse_decision_candidate"
        ),
        "x-exact-text-rules": deepcopy(contract["text_rules"]),
        "x-action-requirements": deepcopy(
            contract["action_field_requirements"]
        ),
        "x-do-not-invent-facts-or-other-private-state": True,
        "x-do-not-commit-for-other-actor-or-real-world": True,
        "x-do-not-use-urgency-or-manipulation": True,
    }


__all__ = [
    "DIAGNOSTIC_SCHEMA",
    "SCHEMA_DIALECT",
    "decision_candidate_json_schema",
    "diagnose_decision_candidate",
]
