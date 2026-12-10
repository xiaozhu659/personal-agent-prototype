"""V12 template client with exact-core prompting and sanitized diagnostics."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V8C, HERE):
    sys.path.insert(0, str(path))

from deepseek_client import MAX_REQUEST_BYTES, Transport
from deepseek_fact_extractor import (
    EXPECTED_FACT_FIELDS,
    CandidateStructureError,
    _response_envelope,
    normalize_condition_templates,
)
from deepseek_template_extractor import (
    TEMPLATE_SYSTEM_PROMPT,
    DeepSeekTemplateExtractionClient,
)
from structured_models import ScenarioFact


V12_SYSTEM_PROMPT = (
    TEMPLATE_SYSTEM_PROMPT
    + " For every returned fact, copy kind, subject, predicate, and unit exactly "
    "from the corresponding condition template. Do not translate, paraphrase, "
    "renumber, or replace those four canonical fields. A template result is "
    "invalid if observed=true with an empty facts array, or observed=false with "
    "any fact. Return the complete template_results array in one JSON object."
)


def _json_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def diagnose_candidate_content(
    content: str,
    templates: Sequence[Mapping[str, object]],
) -> dict[str, Any]:
    """Return only structural types, counts, and equality flags."""
    try:
        parsed = json.loads(content)
    except Exception:
        return {
            "status": "captured",
            "json_parse": "invalid",
            "content_character_count": len(content),
            "reason_codes": ["JSON_PARSE_INVALID"],
        }
    reason_codes: list[str] = []
    report: dict[str, Any] = {
        "status": "captured",
        "json_parse": "valid",
        "content_character_count": len(content),
        "top_level_type": _json_type(parsed),
    }
    if not isinstance(parsed, dict):
        report["reason_codes"] = ["TOP_LEVEL_NOT_OBJECT"]
        return report
    results = parsed.get("template_results")
    report["top_level_field_count"] = len(parsed)
    report["template_results_type"] = _json_type(results)
    if set(parsed) != {"template_results"}:
        reason_codes.append("TOP_LEVEL_FIELDS_INVALID")
    if "template_results" not in parsed:
        reason_codes.append("TEMPLATE_RESULTS_FIELD_MISSING")
    if not isinstance(results, list):
        if reason_codes:
            report["reason_codes"] = list(dict.fromkeys(reason_codes))
        return report
    report["template_result_count"] = len(results)
    if len(results) != len(templates):
        reason_codes.append("TEMPLATE_RESULT_COUNT_MISMATCH")
    rows: list[dict[str, Any]] = []
    seen_indexes: set[int] = set()
    for position, row in enumerate(results):
        row_report: dict[str, Any] = {
            "position": position,
            "row_type": _json_type(row),
        }
        if not isinstance(row, dict):
            reason_codes.append("RESULT_ROW_NOT_OBJECT")
            if position < 6:
                rows.append(row_report)
            continue
        index = row.get("template_index")
        observed = row.get("observed")
        raw_facts = row.get("facts", [])
        field_names = sorted(str(field) for field in row)
        row_report.update(
            {
                "field_names": field_names,
                "template_index_type": _json_type(index),
                "template_index_in_range": (
                    type(index) is int
                    and 0 <= index < len(templates)
                ),
                "observed_type": _json_type(observed),
                "observed_value": observed if isinstance(observed, bool) else None,
                "facts_type": _json_type(raw_facts),
                "facts_count": len(raw_facts) if isinstance(raw_facts, list) else None,
            }
        )
        if "template_index" not in row:
            reason_codes.append("TEMPLATE_INDEX_FIELD_MISSING")
        elif type(index) is not int:
            reason_codes.append("TEMPLATE_INDEX_NOT_INTEGER")
        elif not 0 <= index < len(templates):
            reason_codes.append("TEMPLATE_INDEX_OUT_OF_RANGE")
        elif index in seen_indexes:
            reason_codes.append("TEMPLATE_INDEX_DUPLICATED")
        else:
            seen_indexes.add(index)
        if set(row) - {"template_index", "observed", "facts"}:
            reason_codes.append("RESULT_ROW_EXTRA_FIELDS")
        if "observed" not in row:
            reason_codes.append("OBSERVED_FIELD_MISSING")
        if not isinstance(observed, bool):
            reason_codes.append("OBSERVED_NOT_BOOLEAN")
        if "facts" not in row:
            reason_codes.append("FACTS_FIELD_MISSING")
        if not isinstance(raw_facts, list):
            reason_codes.append("FACTS_NOT_ARRAY")
        if observed is True and isinstance(raw_facts, list) and not raw_facts:
            reason_codes.append("OBSERVED_TRUE_WITH_EMPTY_FACTS")
        if observed is False and isinstance(raw_facts, list) and raw_facts:
            reason_codes.append("OBSERVED_FALSE_WITH_FACTS")
        if (
            isinstance(index, int)
            and not isinstance(index, bool)
            and 0 <= index < len(templates)
            and isinstance(raw_facts, list)
            and raw_facts
        ):
            template = templates[index]
            fact_reports = []
            any_core_match = False
            for fact in raw_facts[:3]:
                if not isinstance(fact, dict):
                    fact_reports.append({"fact_type": _json_type(fact)})
                    reason_codes.append("FACT_NOT_OBJECT")
                    continue
                missing_fields = sorted(
                    EXPECTED_FACT_FIELDS - set(fact)
                )
                unexpected_fields = sorted(
                    set(fact) - EXPECTED_FACT_FIELDS
                )
                if missing_fields:
                    reason_codes.append("FACT_FIELDS_MISSING")
                if unexpected_fields:
                    reason_codes.append("FACT_FIELDS_UNEXPECTED")
                core_matches = {
                    field: fact.get(field) == template[field]
                    for field in ("kind", "subject", "predicate", "unit")
                }
                any_core_match = any_core_match or all(core_matches.values())
                fact_reports.append(
                    {
                        "fact_type": "object",
                        "field_types": {
                            field: _json_type(fact.get(field))
                            for field in ("kind", "subject", "predicate", "unit")
                        },
                        "core_matches": core_matches,
                        "missing_field_count": len(missing_fields),
                        "unexpected_field_count": len(unexpected_fields),
                    }
                )
            row_report["returned_facts"] = fact_reports
            row_report["any_core_match"] = any_core_match
            if not any_core_match:
                reason_codes.append("TEMPLATE_CORE_MISMATCH")
        if position < 6:
            rows.append(row_report)
    if seen_indexes != set(range(len(templates))):
        reason_codes.append("TEMPLATE_INDEX_INCOMPLETE")
    report["rows"] = rows
    report["reason_codes"] = list(dict.fromkeys(reason_codes))
    return report


def exact_core_issue(
    facts: Sequence[ScenarioFact],
    templates: Sequence[Mapping[str, object]],
) -> str | None:
    """Return a generic exact-core violation code without exposing values."""
    allowed_units: dict[tuple[str, str, str], set[str]] = {}
    for template in normalize_condition_templates(templates):
        core = (
            str(template["kind"]),
            str(template["subject"]),
            str(template["predicate"]),
        )
        allowed_units.setdefault(core, set()).add(str(template["unit"]))
    for fact in facts:
        core = (fact.kind, fact.subject, fact.predicate)
        if core not in allowed_units:
            return "FACT_CORE_NOT_IN_TEMPLATES"
        if fact.unit not in allowed_units[core]:
            return "FACT_UNIT_MISMATCH"
    return None


class DiagnosticTransport:
    """Delegate transport I/O while retaining sanitized contract diagnostics."""

    def __init__(self, inner: Transport):
        self.inner = inner
        self.expected_templates: tuple[dict[str, object], ...] = ()
        self.last_diagnostic: dict[str, Any] = {
            "status": "not_called",
            "reason_codes": [],
        }

    def set_expected_templates(
        self,
        templates: Sequence[Mapping[str, object]],
    ) -> None:
        self.expected_templates = normalize_condition_templates(templates)
        self.last_diagnostic = {
            "status": "not_called",
            "reason_codes": [],
        }

    def post(
        self,
        url: str,
        body: bytes,
        headers: Mapping[str, str],
        timeout: float,
    ) -> bytes:
        raw = self.inner.post(url, body, headers, timeout)
        try:
            envelope = _response_envelope(raw)
            self.last_diagnostic = diagnose_candidate_content(
                str(envelope["content"]),
                self.expected_templates,
            )
        except Exception:
            self.last_diagnostic = {
                "status": "unavailable",
                "reason_codes": ["ENVELOPE_UNPARSED"],
            }
        return raw


class V12TemplateExtractionClient(DeepSeekTemplateExtractionClient):
    """Template extraction with an explicit exact-core contract."""

    def _parse_facts(self, envelope: dict) -> tuple[ScenarioFact, ...]:
        facts = super()._parse_facts(envelope)
        issue = exact_core_issue(facts, self._active_templates)
        if issue is not None:
            raise CandidateStructureError(
                "fact core does not exactly match its template",
                diagnostic={
                    "json_parse": "valid",
                    "fact_count": len(facts),
                    "exact_core_issue": issue,
                },
            )
        return facts

    @staticmethod
    def build_request(
        question: str,
        *,
        templates: Sequence[Mapping[str, object]] | None = None,
        context_facts: Sequence[object] | None = None,
    ) -> bytes:
        body = DeepSeekTemplateExtractionClient.build_request(
            question,
            templates=templates,
            context_facts=context_facts,
        )
        request = json.loads(body)
        request["messages"][0]["content"] = V12_SYSTEM_PROMPT
        updated = json.dumps(
            request,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(updated) > MAX_REQUEST_BYTES:
            raise ValueError("v12 model extraction request exceeds the byte limit")
        return updated


def continue_after_structure_failure(error_code: str) -> bool:
    """Only a fully settled structural candidate may degrade to unknown."""
    return error_code == "CANDIDATE_STRUCTURE_INVALID"
