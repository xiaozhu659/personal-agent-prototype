"""Role-aware evidence spans for the isolated v9 experiment."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))

from structured_models import ScenarioFact


SCENE_SOURCE_ID = "scene"
SUPPORT_ROLES = frozenset({"condition", "scope", "exception", "context"})
DECISION_ROLES = frozenset({"condition", "scope", "exception"})
EVIDENCE_FIELDS = frozenset(
    {
        "source_id",
        "char_start",
        "char_end",
        "quote",
        "support_role",
    }
)
GROUNDED_FACT_FIELDS = frozenset({"evidence_id", "fact", "evidence"})

_HYPOTHETICAL_CUES = (
    "如果",
    "要是",
    "假如",
    "假设",
    "倘若",
    "若是",
    "万一",
    "会不会",
    "要不要",
    "能不能",
    "可不可以",
    "是否",
)


@dataclass(frozen=True)
class EvidenceIssue:
    code: str
    location: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "location": self.location,
            "message": self.message,
        }


@dataclass(frozen=True)
class EvidenceSpan:
    """An exact Unicode code-point span with an explicit support role."""

    source_id: str
    char_start: int
    char_end: int
    quote: str
    support_role: str

    @classmethod
    def from_mapping(cls, row: object) -> "EvidenceSpan":
        if not isinstance(row, dict) or set(row) != EVIDENCE_FIELDS:
            raise ValueError("evidence span must contain exactly five fields")
        if not isinstance(row["source_id"], str) or not row["source_id"].strip():
            raise ValueError("evidence source_id must be non-empty text")
        if not isinstance(row["quote"], str) or not row["quote"].strip():
            raise ValueError("evidence quote must be non-empty text")
        if not isinstance(row["support_role"], str):
            raise ValueError("evidence support_role must be text")
        role = row["support_role"].strip().casefold()
        if role not in SUPPORT_ROLES:
            raise ValueError("evidence support_role is not supported")
        if type(row["char_start"]) is not int or type(row["char_end"]) is not int:
            raise ValueError("evidence offsets must be integers")
        return cls(
            source_id=row["source_id"].strip(),
            char_start=row["char_start"],
            char_end=row["char_end"],
            quote=row["quote"],
            support_role=role,
        )

    @classmethod
    def from_quote(
        cls,
        source: str,
        quote: str,
        support_role: str,
        *,
        source_id: str = SCENE_SOURCE_ID,
        occurrence: int = 0,
    ) -> "EvidenceSpan":
        """Build a span for fixtures without normalising or fuzzy matching."""
        if not isinstance(source, str) or not source:
            raise ValueError("source must be non-empty text")
        if not isinstance(quote, str) or not quote:
            raise ValueError("quote must be non-empty text")
        if type(occurrence) is not int or occurrence < 0:
            raise ValueError("occurrence must be a non-negative integer")
        start = -1
        search_from = 0
        for _ in range(occurrence + 1):
            start = source.find(quote, search_from)
            if start < 0:
                raise ValueError("quote does not occur at the requested position")
            search_from = start + len(quote)
        return cls(
            source_id=source_id,
            char_start=start,
            char_end=start + len(quote),
            quote=quote,
            support_role=support_role.strip().casefold(),
        )

    def validate(
        self,
        sources: Mapping[str, str],
        *,
        location: str,
    ) -> tuple[EvidenceIssue, ...]:
        source = sources.get(self.source_id)
        if source is None:
            return (
                EvidenceIssue(
                    "evidence_source_unknown",
                    location,
                    "evidence source_id is not available",
                ),
            )
        if (
            type(self.char_start) is not int
            or type(self.char_end) is not int
            or self.char_start < 0
            or self.char_end <= self.char_start
            or self.char_end > len(source)
        ):
            return (
                EvidenceIssue(
                    "evidence_offsets_invalid",
                    location,
                    "evidence offsets must describe a non-empty in-bounds slice",
                ),
            )
        exact_quote = source[self.char_start : self.char_end]
        if exact_quote != self.quote:
            return (
                EvidenceIssue(
                    "evidence_quote_mismatch",
                    location,
                    "evidence quote does not exactly match the source slice",
                ),
            )
        if self.support_role in DECISION_ROLES and self.source_id != SCENE_SOURCE_ID:
            return (
                EvidenceIssue(
                    "decision_evidence_not_scene",
                    location,
                    "condition, scope, and exception evidence must come from the scene",
                ),
            )
        if self.support_role == "condition" and any(
            cue in exact_quote for cue in _HYPOTHETICAL_CUES
        ):
            return (
                EvidenceIssue(
                    "hypothetical_condition_evidence",
                    location,
                    "a hypothetical or interrogative phrase cannot prove a current condition",
                ),
            )
        return ()


@dataclass(frozen=True)
class GroundedFact:
    """One scene fact with independently located role evidence."""

    evidence_id: str
    fact: ScenarioFact
    evidence: tuple[EvidenceSpan, ...]

    @classmethod
    def from_mapping(cls, row: object) -> "GroundedFact":
        if not isinstance(row, dict) or set(row) != GROUNDED_FACT_FIELDS:
            raise ValueError("grounded fact must contain exactly three fields")
        evidence_id = row["evidence_id"]
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ValueError("grounded fact evidence_id must be non-empty text")
        fact = ScenarioFact.from_mapping(row["fact"])
        raw_evidence = row["evidence"]
        if not isinstance(raw_evidence, list) or not raw_evidence:
            raise ValueError("grounded fact evidence must be a non-empty list")
        evidence = tuple(
            EvidenceSpan.from_mapping(item)
            for item in raw_evidence
        )
        return cls(
            evidence_id=evidence_id.strip(),
            fact=fact,
            evidence=evidence,
        )

    def validate(
        self,
        sources: Mapping[str, str],
        *,
        location: str,
    ) -> tuple[EvidenceIssue, ...]:
        issues: list[EvidenceIssue] = []
        condition_spans = [
            span for span in self.evidence if span.support_role == "condition"
        ]
        if len(condition_spans) > 1:
            issues.append(
                EvidenceIssue(
                    "condition_evidence_ambiguous",
                    location,
                    "one grounded fact must have exactly one condition span",
                )
            )
        elif condition_spans:
            condition_quote = condition_spans[0].quote
            if condition_quote != self.fact.source_span:
                issues.append(
                    EvidenceIssue(
                        "fact_condition_quote_mismatch",
                        location,
                        "fact source_span must equal the condition evidence quote",
                    )
                )
        for index, span in enumerate(self.evidence):
            issues.extend(
                span.validate(
                    sources,
                    location=f"{location}.evidence[{index}]",
                )
            )
        return tuple(issues)

    def spans_for(self, support_role: str) -> tuple[EvidenceSpan, ...]:
        normalized = support_role.strip().casefold()
        return tuple(
            span
            for span in self.evidence
            if span.support_role == normalized
        )


def normalize_scope_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", "", normalized)


def scope_span_matches(record_scope_terms: Sequence[str], quote: str) -> bool:
    normalized_quote = normalize_scope_text(quote)
    return any(
        normalize_scope_text(term) in normalized_quote
        for term in record_scope_terms
        if normalize_scope_text(term)
    )
