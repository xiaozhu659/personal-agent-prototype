"""Condition-first filtering using explicit facts, followed by lexical ranking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import unicodedata
from typing import Mapping, Sequence

from profile_fields import Entry, SCENE
from retrieval_ranking import DEFAULT_WEIGHTS, RankedEntry, VectorProvider, rank_eligible


ConditionRequirements = Mapping[str, Mapping[str, str]]
ConditionFacts = Mapping[str, Mapping[str, str]]
_GENERIC_CONDITIONS = frozenset(("", "无特定条件", "通用", "不限"))


@dataclass(frozen=True)
class Qualification:
    entries: list[Entry]
    input_count: int
    condition_checked: int
    excluded: dict[str, int]
    unknown_conditions: tuple[str, ...]

    @property
    def applicable_count(self) -> int:
        return len(self.entries)


@dataclass(frozen=True)
class RetrievalResult:
    ranked: list[RankedEntry]
    qualification: Qualification


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _base_exclusion(entry: Entry, scene: str, today: date) -> str:
    if entry.scene not in ("通用", scene):
        return "scene_mismatch"
    if entry.sensitivity == "高" or entry.material_kind != "本人资料":
        return "privacy_or_source"
    if entry.valid_until:
        try:
            if date.fromisoformat(entry.valid_until) < today:
                return "expired"
        except ValueError:
            return "invalid_expiry"
    return ""


def _condition_result(entry: Entry, requirements: ConditionRequirements,
                      facts: ConditionFacts) -> tuple[str, str]:
    """Read only structured condition requirements and confirmed condition facts."""
    rule = requirements.get(entry.id)
    if rule is None or not isinstance(rule, Mapping) or not rule:
        if normalize(entry.condition).strip() in _GENERIC_CONDITIONS:
            return "applicable", ""
        return "unknown", "condition_data_missing"
    for key, required_value in rule.items():
        if not isinstance(key, str) or not isinstance(required_value, str) or not required_value:
            return "unknown", "condition_data_invalid"
        fact = facts.get(key)
        if not isinstance(fact, Mapping) or fact.get("status") != "confirmed":
            return "unknown", f"condition_unconfirmed:{key}"
        value = fact.get("value")
        if not isinstance(value, str) or not value:
            return "unknown", f"condition_unconfirmed:{key}"
        if value != required_value:
            return "mismatch", f"condition_mismatch:{key}"
    return "applicable", ""


def qualify_entries(
    entries: Sequence[Entry], *, scene: str = SCENE,
    condition_requirements: ConditionRequirements | None = None,
    active_conditions: ConditionFacts | None = None, today: date | None = None,
) -> Qualification:
    """Filter scene, sensitivity, source, expiry, and explicit condition facts."""
    today = today or date.today()
    requirements, facts = condition_requirements or {}, active_conditions or {}
    eligible, excluded, unknown = [], {}, []
    checked = 0
    for entry in entries:
        reason = _base_exclusion(entry, scene, today)
        if reason:
            excluded[reason] = excluded.get(reason, 0) + 1
            continue
        checked += 1
        result, reason = _condition_result(entry, requirements, facts)
        if result == "applicable":
            eligible.append(entry)
        else:
            excluded[reason] = excluded.get(reason, 0) + 1
            if result == "unknown":
                unknown.append(entry.id)
    return Qualification(eligible, len(entries), checked, excluded, tuple(unknown))


def retrieve_with_trace(
    entries: Sequence[Entry], question: str, *, scene: str = SCENE,
    condition_requirements: ConditionRequirements | None = None,
    active_conditions: ConditionFacts | None = None, limit: int = 12,
    vector_provider: VectorProvider | None = None,
    weights: tuple[float, float, float] = DEFAULT_WEIGHTS,
    today: date | None = None,
) -> RetrievalResult:
    """Qualify first; vector mode accepts and ranks by cosine only."""
    if limit < 0 or limit > 12 or len(weights) != 3:
        raise ValueError("retrieval limits are invalid")
    today = today or date.today()
    qualification = qualify_entries(
        entries, scene=scene, condition_requirements=condition_requirements,
        active_conditions=active_conditions, today=today,
    )
    ranked = rank_eligible(qualification.entries, question, limit=limit,
                           vector_provider=vector_provider, weights=weights, today=today)
    return RetrievalResult(ranked, qualification)


def retrieve(entries: Sequence[Entry], question: str, *, scene: str = SCENE,
             condition_requirements: ConditionRequirements | None = None,
             active_conditions: ConditionFacts | None = None, limit: int = 12,
             vector_provider: VectorProvider | None = None,
             weights: tuple[float, float, float] = DEFAULT_WEIGHTS,
             today: date | None = None) -> list[RankedEntry]:
    return retrieve_with_trace(
        entries, question, scene=scene, condition_requirements=condition_requirements,
        active_conditions=active_conditions, limit=limit, vector_provider=vector_provider,
        weights=weights, today=today,
    ).ranked


def qualify_supplied(
    entries: Sequence[Entry], *, scene: str = SCENE,
    condition_requirements: ConditionRequirements | None = None,
    active_conditions: ConditionFacts | None = None, today: date | None = None,
) -> Qualification:
    """Qualify direct-comparison evidence while preserving the caller's order."""
    return qualify_entries(entries, scene=scene, condition_requirements=condition_requirements,
                           active_conditions=active_conditions, today=today)


def entries_for_prompt(entries: Sequence[Entry]) -> list[dict[str, str]]:
    return [{"id":entry.id,"status":entry.status,"content":entry.content,
             "condition":entry.condition} for entry in entries[:12]]


def for_prompt(ranked: Sequence[RankedEntry]) -> list[dict[str, str]]:
    return entries_for_prompt([row.entry for row in ranked[:12]])
