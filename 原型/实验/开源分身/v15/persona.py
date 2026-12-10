"""Validated loading for the complete v15 synthetic persona."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
import unicodedata
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V9, V10, HERE):
    sys.path.insert(0, str(path))

from dataset_guard import validate_fact_source
from experiment import parse_draft
from records import V10Record
from structured_models import (
    AtomicMemoryRecord,
    ConditionSpec,
    ScenarioFact,
)
from time_window import TimeWindowSpec


PERSONA_PATH = HERE / "persona" / "synthetic_persona_v15.json"
DATASET_PATH = HERE / "cases" / "persona_attribution_dev_v15.json"
EXPECTED_VERSION = "persona-attribution-dev-v15"
EXPECTED_PURPOSE = "synthetic_complete_persona_failure_attribution_v15"
EXPECTED_PERSONA_ID = "V15-SYNTHETIC-PERSONA-001"
SCENE = "大学同居室友｜学校分配宿舍，事先不能挑选室友"
SUPPORT_STATUSES = frozenset({"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"})
RECORD_ID_RE = re.compile(r"V15-P\d{3}")


class PersonaAuditError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PersonaAuditError(
                "PROFILE_JSON_DUPLICATE_KEY",
                f"duplicate JSON key: {key}",
            )
        result[key] = value
    return result


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
        )
    except PersonaAuditError:
        raise
    except Exception as error:
        raise PersonaAuditError(
            "PROFILE_JSON_INVALID",
            f"invalid JSON in {path}",
        ) from error
    if not isinstance(raw, dict):
        raise PersonaAuditError("PROFILE_JSON_TYPE", "top level must be an object")
    return raw


def _record_from_mapping(row: Mapping[str, Any]) -> V10Record:
    record_id = str(row.get("id", "")).strip()
    if not RECORD_ID_RE.fullmatch(record_id):
        raise PersonaAuditError(
            "PROFILE_RECORD_ID",
            f"invalid v15 record ID: {record_id!r}",
        )
    claim = str(row.get("claim", "")).strip()
    if not claim or len(claim) > 120 or any(mark in claim for mark in ("\n", "；", ";")):
        raise PersonaAuditError(
            "PROFILE_RECORD_CLAIM",
            f"record must contain one short proposition: {record_id}",
        )
    if str(row.get("scene", "")).strip() != SCENE:
        raise PersonaAuditError(
            "PROFILE_RECORD_SCENE",
            f"record scene is outside the dorm scope: {record_id}",
        )
    try:
        condition_spec = ConditionSpec.from_mapping(row.get("condition_spec"))
        raw_window = row.get("time_window")
        time_window = (
            TimeWindowSpec.from_mapping(raw_window)
            if raw_window is not None
            else None
        )
        raw_scope = row.get("scope_terms", [])
        if isinstance(raw_scope, str):
            raw_scope = [raw_scope]
        if not isinstance(raw_scope, list):
            raise ValueError("scope_terms must be a list")
        scope_terms = tuple(
            dict.fromkeys(
                str(term).strip()
                for term in raw_scope
                if str(term).strip()
            )
        )
        exclusive_scope = row.get("exclusive_scope", False)
        if not isinstance(exclusive_scope, bool):
            raise ValueError("exclusive_scope must be boolean")
        if exclusive_scope and not scope_terms:
            raise ValueError("exclusive scope requires scope terms")
        record = AtomicMemoryRecord(
            id=record_id,
            claim=claim,
            scene=SCENE,
            category=str(row.get("category", "")).strip(),
            status=str(row.get("status", "")).strip(),
            condition=str(row.get("condition", "")).strip(),
            condition_spec=condition_spec,
            exception=str(row.get("exception", "")).strip(),
            valid_until=str(row.get("valid_until", "")).strip(),
            source_ref=str(row.get("source_ref", "")).strip(),
            scope_terms=scope_terms,
            exclusive_scope=exclusive_scope,
        )
    except Exception as error:
        raise PersonaAuditError(
            "PROFILE_RECORD_SCHEMA",
            f"record schema is invalid: {record_id}",
        ) from error
    if not record.source_ref:
        raise PersonaAuditError(
            "PROFILE_RECORD_SOURCE",
            f"record source_ref is required: {record_id}",
        )
    if record.status != "用户确认":
        raise PersonaAuditError(
            "PROFILE_RECORD_STATUS",
            f"required development evidence must be user-confirmed: {record_id}",
        )
    provenance = row.get("provenance")
    if (
        not isinstance(provenance, dict)
        or provenance.get("kind") != "synthetic"
        or provenance.get("persona_id") != EXPECTED_PERSONA_ID
        or provenance.get("real_profile") is not False
        or provenance.get("third_party_data") is not False
    ):
        raise PersonaAuditError(
            "PROFILE_RECORD_PROVENANCE",
            f"record provenance is invalid: {record_id}",
        )
    return V10Record(record=record, time_window=time_window)


def load_persona(
    path: Path = PERSONA_PATH,
    *,
    expected_persona_id: str = EXPECTED_PERSONA_ID,
) -> tuple[dict[str, Any], dict[str, V10Record]]:
    path = path.expanduser().resolve()
    data = _read_json(path)
    if data.get("synthetic_only") is not True:
        raise PersonaAuditError("PROFILE_NOT_SYNTHETIC", "persona must be synthetic")
    if data.get("persona_id") != expected_persona_id:
        raise PersonaAuditError("PROFILE_PERSONA_ID", "persona ID is invalid")
    rows = data.get("entries")
    if not isinstance(rows, list) or not rows:
        raise PersonaAuditError("PROFILE_ENTRIES", "persona entries are required")
    records: list[V10Record] = []
    for row in rows:
        if not isinstance(row, dict):
            raise PersonaAuditError(
                "PROFILE_RECORD_TYPE",
                "every persona record must be an object",
            )
        records.append(_record_from_mapping(row))
    ids = [item.record.id for item in records]
    if len(ids) != len(set(ids)):
        raise PersonaAuditError("PROFILE_ID_DUPLICATE", "duplicate persona IDs")
    if data.get("record_count") != len(records):
        raise PersonaAuditError(
            "PROFILE_RECORD_COUNT",
            "record_count does not match entries",
        )
    by_id = {item.record.id: item for item in records}
    coverage = data.get("coverage")
    if not isinstance(coverage, dict) or not coverage:
        raise PersonaAuditError("PROFILE_COVERAGE", "coverage map is required")
    covered_ids = {
        str(record_id)
        for values in coverage.values()
        if isinstance(values, list)
        for record_id in values
    }
    if covered_ids != set(by_id):
        raise PersonaAuditError(
            "PROFILE_COVERAGE_MISMATCH",
            "coverage map must list every record exactly through known groups",
        )
    data["_path"] = str(path)
    return data, by_id


def _normalize_question(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(
        character
        for character in normalized
        if not unicodedata.category(character).startswith(("P", "Z"))
    )


def _retired_questions(paths: Sequence[Path]) -> list[tuple[str, str]]:
    questions: list[tuple[str, str]] = []

    def walk(path: Path, value: Any, pointer: str) -> None:
        if isinstance(value, dict):
            question = value.get("question")
            item_id = value.get("id")
            if isinstance(question, str) and question.strip():
                questions.append((f"{path}::{item_id or pointer}", question))
            for key, child in value.items():
                if key != "question":
                    walk(path, child, f"{pointer}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value, 1):
                walk(path, child, f"{pointer}/{index}")

    for path in paths:
        path = path.expanduser().resolve()
        candidates = sorted(path.rglob("*.json")) if path.is_dir() else [path]
        for candidate in candidates:
            try:
                value = json.loads(candidate.read_text(encoding="utf-8"))
            except Exception:
                continue
            walk(candidate, value, "$")
    return questions


def load_dataset(
    path: Path = DATASET_PATH,
    *,
    comparison_paths: Sequence[Path] = (),
) -> tuple[dict[str, Any], dict[str, V10Record], list[dict[str, str]]]:
    path = path.expanduser().resolve()
    data = _read_json(path)
    if data.get("synthetic_only") is not True:
        raise PersonaAuditError("DATASET_NOT_SYNTHETIC", "dataset must be synthetic")
    if data.get("version") != EXPECTED_VERSION:
        raise PersonaAuditError("DATASET_VERSION", "dataset version is invalid")
    if data.get("purpose") != EXPECTED_PURPOSE:
        raise PersonaAuditError("DATASET_PURPOSE", "dataset purpose is invalid")
    entries_from = data.get("entries_from")
    if not isinstance(entries_from, str) or not entries_from.strip():
        raise PersonaAuditError("DATASET_PERSONA_PATH", "entries_from is required")
    persona_path = (path.parent / entries_from).resolve()
    if persona_path != PERSONA_PATH.resolve():
        raise PersonaAuditError(
            "DATASET_PERSONA_PATH",
            "v15 must load only its complete synthetic persona",
        )
    persona, records_by_id = load_persona(persona_path)
    cases = data.get("cases")
    probes = data.get("condition_probes")
    if not isinstance(cases, list) or not cases:
        raise PersonaAuditError("DATASET_CASES", "cases are required")
    if not isinstance(probes, list) or not probes:
        raise PersonaAuditError("DATASET_PROBES", "condition probes are required")

    case_ids: set[str] = set()
    required_ids: set[str] = set()
    fact_count = 0
    for case in cases:
        if not isinstance(case, dict):
            raise PersonaAuditError("DATASET_CASE_TYPE", "case must be an object")
        case_id = str(case.get("id", "")).strip()
        if not case_id or case_id in case_ids:
            raise PersonaAuditError("DATASET_CASE_ID", "case IDs must be unique")
        case_ids.add(case_id)
        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            raise PersonaAuditError("DATASET_QUESTION", f"missing question: {case_id}")
        required = case.get("required_evidence_ids")
        expected = case.get("expected_support")
        if (
            not isinstance(required, list)
            or not required
            or any(not isinstance(item, str) for item in required)
            or len(required) != len(set(required))
            or not set(required).issubset(records_by_id)
            or not isinstance(expected, dict)
            or set(expected) != set(required)
            or any(value not in SUPPORT_STATUSES for value in expected.values())
        ):
            raise PersonaAuditError(
                "DATASET_EVIDENCE_IDS",
                f"required evidence or expected support is invalid: {case_id}",
            )
        required_ids.update(required)
        draft = parse_draft(case.get("draft"))
        cited = {
            evidence_id
            for claim in draft.claims
            for evidence_id in claim.evidence_ids
        }
        if cited != set(required):
            raise PersonaAuditError(
                "DATASET_DRAFT_CITATIONS",
                f"draft citations must equal required evidence: {case_id}",
            )
        facts = case.get("scenario_facts")
        if not isinstance(facts, list) or not facts:
            raise PersonaAuditError(
                "DATASET_SCENARIO_FACTS",
                f"scenario facts are required: {case_id}",
            )
        for index, row in enumerate(facts):
            try:
                fact = ScenarioFact.from_mapping(row)
            except Exception as error:
                raise PersonaAuditError(
                    "DATASET_FACT_SCHEMA",
                    f"scenario fact schema is invalid: {case_id}[{index}]",
                ) from error
            issues = validate_fact_source(
                question,
                fact,
                location=f"{case_id}.scenario_facts[{index}]",
            )
            if issues:
                raise PersonaAuditError(
                    "DATASET_FACT_SOURCE",
                    "; ".join(issue.message for issue in issues),
                )
            fact_count += 1
        accepted = case.get("expected_accepted_evidence_ids")
        gaps = case.get("expected_gap_evidence_ids")
        if (
            not isinstance(accepted, list)
            or not isinstance(gaps, list)
            or set(accepted) != {
                evidence_id
                for evidence_id, status in expected.items()
                if status == "SUPPORTED"
            }
            or gaps
        ):
            raise PersonaAuditError(
                "DATASET_EXPECTED_IDS",
                f"accepted/gap evidence is inconsistent: {case_id}",
            )
    missing_from_cases = sorted(set(records_by_id) - required_ids)
    if missing_from_cases:
        raise PersonaAuditError(
            "PROFILE_RECORD_UNUSED",
            "every persona record must be exercised: "
            + ", ".join(missing_from_cases),
        )

    probe_ids: set[str] = set()
    for probe in probes:
        if not isinstance(probe, dict):
            raise PersonaAuditError("DATASET_PROBE_TYPE", "probe must be an object")
        probe_id = str(probe.get("id", "")).strip()
        entry_id = str(probe.get("entry_id", "")).strip()
        if (
            not probe_id
            or probe_id in probe_ids
            or entry_id not in records_by_id
            or probe.get("expected") not in {"holds", "fails", "unknown"}
        ):
            raise PersonaAuditError("DATASET_PROBE", "probe is invalid")
        probe_ids.add(probe_id)
        rows = probe.get("facts")
        if not isinstance(rows, list):
            raise PersonaAuditError("DATASET_PROBE_FACTS", "probe facts must be a list")
        for row in rows:
            ScenarioFact.from_mapping(row)

    issues: list[dict[str, str]] = []
    retired = _retired_questions(comparison_paths)
    for case in cases:
        normalized = _normalize_question(case["question"])
        for label, retired_question in retired:
            similarity = SequenceMatcher(
                None,
                normalized,
                _normalize_question(retired_question),
                autojunk=False,
            ).ratio()
            if similarity >= 0.9:
                issues.append(
                    {
                        "code": "RETIRED_QUESTION_REUSE",
                        "case_id": case["id"],
                        "retired": label,
                        "similarity": f"{similarity:.3f}",
                    }
                )
    if issues:
        raise PersonaAuditError(
            "DATASET_REUSE",
            json.dumps(issues, ensure_ascii=False),
        )

    data["_path"] = str(path)
    data["_persona"] = persona
    data["_persona_path"] = str(persona_path)
    data["_record_count"] = len(records_by_id)
    data["_source_bound_fact_count"] = fact_count
    return data, records_by_id, issues


def case_with_citations(
    case: Mapping[str, Any],
    evidence_ids: Sequence[str],
) -> dict[str, Any]:
    """Return a copy whose only templates are the supplied evidence IDs."""
    updated = deepcopy(case)
    claims = updated.get("draft", {}).get("claims", [])
    if not claims:
        raise ValueError("case draft claims are missing")
    claims[0]["evidence_ids"] = list(evidence_ids)
    updated["draft"]["claims"] = claims[:1]
    return updated


__all__ = [
    "DATASET_PATH",
    "EXPECTED_PERSONA_ID",
    "PERSONA_PATH",
    "PersonaAuditError",
    "SUPPORT_STATUSES",
    "case_with_citations",
    "load_dataset",
    "load_persona",
]
