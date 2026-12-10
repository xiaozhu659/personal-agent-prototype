"""Validated loading for the isolated v16 contract-development fixture."""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from difflib import SequenceMatcher
import json
from pathlib import Path
import sys
import unicodedata
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V15 = OPEN_AGENT / "v15"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V9, V10, V15, HERE):
    sys.path.insert(0, str(path))

from dataset_guard import validate_fact_source
from experiment import parse_draft
from persona import load_persona
from structured_models import ScenarioFact


DATASET_PATH = HERE / "cases" / "persona_contract_dev_v16.json"
PERSONA_PATH = V15 / "persona" / "synthetic_persona_v15.json"
DEFAULT_COMPARISON_PATHS = tuple(
    OPEN_AGENT / f"v{version}" / "cases"
    for version in range(5, 15)
    if (OPEN_AGENT / f"v{version}" / "cases").is_dir()
) + (V15 / "cases",)
EXPECTED_VERSION = "v16-contract-dev-v1"
EXPECTED_PURPOSE = "v16_isolated_support_contract_development"
SUPPORT_STATUSES = frozenset({"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"})


class FixtureError(ValueError):
    pass


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise FixtureError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path: Path) -> dict[str, Any]:
    raw = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_reject_duplicate_keys,
    )
    if not isinstance(raw, dict):
        raise FixtureError("fixture root must be an object")
    return raw


def _normalize_question(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(
        character
        for character in normalized
        if not unicodedata.category(character).startswith(("P", "Z"))
    )


def _questions(paths: Sequence[Path]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def walk(path: Path, value: object, pointer: str) -> None:
        if isinstance(value, dict):
            question = value.get("question")
            item_id = value.get("id")
            if isinstance(question, str) and question.strip():
                found.append((f"{path}::{item_id or pointer}", question))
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
                walk(candidate, _read_json(candidate), "$")
            except Exception:
                continue
    return found


def load_dataset(
    path: Path = DATASET_PATH,
    *,
    comparison_paths: Sequence[Path] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, str]]]:
    path = path.expanduser().resolve()
    data = _read_json(path)
    if data.get("synthetic_only") is not True:
        raise FixtureError("v16 fixture must be synthetic-only")
    if data.get("version") != EXPECTED_VERSION:
        raise FixtureError("v16 fixture version is invalid")
    if data.get("purpose") != EXPECTED_PURPOSE:
        raise FixtureError("v16 fixture purpose is invalid")
    if data.get("entries_from") != "../../v15/persona/synthetic_persona_v15.json":
        raise FixtureError("v16 fixture must use the frozen synthetic persona")

    persona, records_by_id = load_persona(PERSONA_PATH)
    cases = data.get("cases")
    probes = data.get("condition_probes")
    if not isinstance(cases, list) or not cases:
        raise FixtureError("v16 cases are required")
    if not isinstance(probes, list) or not probes:
        raise FixtureError("v16 condition probes are required")

    case_ids: set[str] = set()
    fact_count = 0
    for case in cases:
        if not isinstance(case, dict):
            raise FixtureError("v16 case must be an object")
        case_id = str(case.get("id", "")).strip()
        if not case_id or case_id in case_ids:
            raise FixtureError("v16 case IDs must be unique")
        case_ids.add(case_id)
        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            raise FixtureError(f"v16 question is missing: {case_id}")
        required = case.get("required_evidence_ids")
        expected = case.get("expected_support")
        if (
            not isinstance(required, list)
            or not required
            or len(required) != len(set(required))
            or not set(required).issubset(records_by_id)
            or not isinstance(expected, dict)
            or set(expected) != set(required)
            or any(value not in SUPPORT_STATUSES for value in expected.values())
        ):
            raise FixtureError(f"v16 evidence contract is invalid: {case_id}")
        draft = parse_draft(case.get("draft"))
        cited = {
            evidence_id
            for claim in draft.claims
            for evidence_id in claim.evidence_ids
        }
        if cited != set(required):
            raise FixtureError(f"v16 draft citations differ: {case_id}")
        facts = case.get("scenario_facts")
        if not isinstance(facts, list) or not facts:
            raise FixtureError(f"v16 scenario fact is missing: {case_id}")
        for index, row in enumerate(facts):
            fact = ScenarioFact.from_mapping(row)
            issues = validate_fact_source(
                question,
                fact,
                location=f"{case_id}.scenario_facts[{index}]",
            )
            if issues:
                raise FixtureError(
                    f"v16 source validation failed: {case_id}[{index}]"
                )
            fact_count += 1
        accepted = case.get("expected_accepted_evidence_ids")
        gaps = case.get("expected_gap_evidence_ids")
        if (
            not isinstance(accepted, list)
            or not isinstance(gaps, list)
            or set(accepted)
            != {
                evidence_id
                for evidence_id, status in expected.items()
                if status == "SUPPORTED"
            }
            or gaps
        ):
            raise FixtureError(f"v16 expected evidence is inconsistent: {case_id}")

    probe_ids: set[str] = set()
    for probe in probes:
        if not isinstance(probe, dict):
            raise FixtureError("v16 probe must be an object")
        probe_id = str(probe.get("id", "")).strip()
        if (
            not probe_id
            or probe_id in probe_ids
            or probe.get("entry_id") not in records_by_id
            or probe.get("expected") not in {"holds", "fails", "unknown"}
            or not isinstance(probe.get("facts"), list)
        ):
            raise FixtureError("v16 probe is invalid")
        probe_ids.add(probe_id)
        for row in probe["facts"]:
            ScenarioFact.from_mapping(row)

    retired = _questions(
        DEFAULT_COMPARISON_PATHS
        if comparison_paths is None
        else comparison_paths
    )
    issues: list[dict[str, str]] = []
    for case in cases:
        normalized = _normalize_question(case["question"])
        for label, old_question in retired:
            similarity = SequenceMatcher(
                None,
                normalized,
                _normalize_question(old_question),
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
        raise FixtureError(json.dumps(issues, ensure_ascii=False))

    data["_path"] = str(path)
    data["_persona"] = persona
    data["_persona_path"] = str(PERSONA_PATH.resolve())
    data["_record_count"] = len(records_by_id)
    data["_source_bound_fact_count"] = fact_count
    return data, records_by_id, issues


def case_with_citations(case: dict[str, Any], evidence_ids: Sequence[str]):
    updated = deepcopy(case)
    claims = updated.get("draft", {}).get("claims", [])
    if not claims:
        raise ValueError("v16 draft claims are missing")
    claims[0]["evidence_ids"] = list(evidence_ids)
    updated["draft"]["claims"] = claims[:1]
    return updated


__all__ = [
    "DATASET_PATH",
    "DEFAULT_COMPARISON_PATHS",
    "FixtureError",
    "PERSONA_PATH",
    "case_with_citations",
    "load_dataset",
]
