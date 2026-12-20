"""Offline Draft 2020-12 subset checks for the exported decision schema.

The wire endpoint supports JSON object mode, not a native strict JSON Schema
mode.  This validator therefore runs locally before the frozen v41 parser.
The v41 parser remains authoritative for exact text and host semantics.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
import re
from typing import Any


SCHEMA_KINDS = {"object", "array", "string", "integer", "number", "boolean", "null"}


@dataclass(frozen=True)
class SchemaIssue:
    path: str
    keyword: str
    detail: str


class SchemaPreflightError(RuntimeError):
    def __init__(self, issues: list[SchemaIssue]) -> None:
        super().__init__("候选未通过本地 JSON Schema 预检")
        self.code = "DECISION_SCHEMA_PREFLIGHT_FAILED"
        self.issues = tuple(issues)

    def public(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "issues": [asdict(item) for item in self.issues],
        }


def _type_matches(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return type(value) is int
    if expected == "number":
        return type(value) in {int, float}
    if expected == "boolean":
        return type(value) is bool
    if expected == "null":
        return value is None
    return False


def _child(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _index(path: str, index: int) -> str:
    return f"{path}[{index}]"


def _equal(left: object, right: object) -> bool:
    return (
        type(left) is type(right)
        and left == right
    ) or (
        type(left) in {int, float}
        and type(right) in {int, float}
        and left == right
    )


def _validate(
    value: object,
    schema: dict[str, Any],
    path: str,
    issues: list[SchemaIssue],
) -> None:
    if "anyOf" in schema:
        alternatives: list[list[SchemaIssue]] = []
        for branch in schema["anyOf"]:
            branch_issues: list[SchemaIssue] = []
            _validate(value, branch, path, branch_issues)
            if not branch_issues:
                return
            alternatives.append(branch_issues)
        issues.append(SchemaIssue(
            path or "$",
            "anyOf",
            "value does not satisfy any allowed branch",
        ))
        return

    if "const" in schema and not _equal(value, schema["const"]):
        issues.append(SchemaIssue(path or "$", "const", "value differs"))
    if "enum" in schema and not any(_equal(value, item) for item in schema["enum"]):
        issues.append(SchemaIssue(path or "$", "enum", "value is not listed"))

    expected = schema.get("type")
    if expected is not None:
        kinds = expected if isinstance(expected, list) else [expected]
        if any(kind not in SCHEMA_KINDS for kind in kinds):
            raise ValueError("unsupported schema type")
        if not any(_type_matches(value, kind) for kind in kinds):
            issues.append(SchemaIssue(
                path or "$",
                "type",
                f"expected {'/'.join(kinds)}",
            ))
            return

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            issues.append(SchemaIssue(path or "$", "minLength", "text is too short"))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            issues.append(SchemaIssue(path or "$", "maxLength", "text is too long"))
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            issues.append(SchemaIssue(path or "$", "pattern", "pattern mismatch"))

    if type(value) in {int, float}:
        if "minimum" in schema and value < schema["minimum"]:
            issues.append(SchemaIssue(path or "$", "minimum", "number is too small"))
        if "maximum" in schema and value > schema["maximum"]:
            issues.append(SchemaIssue(path or "$", "maximum", "number is too large"))

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            issues.append(SchemaIssue(path or "$", "minItems", "array is too short"))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            issues.append(SchemaIssue(path or "$", "maxItems", "array is too long"))
        if schema.get("uniqueItems") is True:
            for index, item in enumerate(value):
                if any(_equal(item, prior) for prior in value[:index]):
                    issues.append(SchemaIssue(
                        _index(path, index),
                        "uniqueItems",
                        "duplicate item",
                    ))
        if "items" in schema:
            for index, item in enumerate(value):
                _validate(item, schema["items"], _index(path, index), issues)

    if isinstance(value, dict):
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                issues.append(SchemaIssue(
                    _child(path, key),
                    "required",
                    "missing required key",
                ))
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in sorted(set(value) - set(properties)):
                issues.append(SchemaIssue(
                    _child(path, key),
                    "additionalProperties",
                    "unexpected key",
                ))
        for key, child_schema in properties.items():
            if key in value:
                _validate(
                    value[key],
                    child_schema,
                    _child(path, key),
                    issues,
                )

    for child_schema in schema.get("allOf", []):
        if "if" in child_schema and "then" in child_schema:
            condition_issues: list[SchemaIssue] = []
            _validate(value, child_schema["if"], path, condition_issues)
            if not condition_issues:
                _validate(value, child_schema["then"], path, issues)
        else:
            _validate(value, child_schema, path, issues)


def validate_candidate_against_schema(
    candidate: object,
    schema: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("decision candidate schema must be an object schema")
    issues: list[SchemaIssue] = []
    _validate(candidate, schema, "", issues)
    return {
        "accepted": not issues,
        "issue_count": len(issues),
        "issues": [asdict(item) for item in issues],
        "dialect": schema.get("$schema"),
        "schema_id": schema.get("$id"),
        "executes_network": False,
    }


def parse_and_validate_candidate(raw_candidate: str, schema: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_candidate, str):
        raise SchemaPreflightError([
            SchemaIssue("$", "type", "candidate must be JSON text"),
        ])
    try:
        candidate = json.loads(raw_candidate)
    except ValueError as error:
        raise SchemaPreflightError([
            SchemaIssue("$", "json", f"invalid JSON: {error.msg}"),
        ]) from error
    report = validate_candidate_against_schema(candidate, schema)
    if not report["accepted"]:
        raise SchemaPreflightError([
            SchemaIssue(**item) for item in report["issues"]
        ])
    return candidate


__all__ = [
    "SchemaIssue",
    "SchemaPreflightError",
    "parse_and_validate_candidate",
    "validate_candidate_against_schema",
]
