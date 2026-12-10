"""Strong-model extraction contract and offline fixture implementation."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import json
from typing import Protocol

from structured_models import ScenarioFact


class ScenarioFactExtractor(Protocol):
    """Extract only concrete scene facts, never profile rules or claims."""

    def extract(
        self,
        question: str,
        *,
        case_id: str | None = None,
    ) -> tuple[ScenarioFact, ...]: ...


@dataclass(frozen=True)
class RecordedScenarioFactExtractor:
    """Offline fixture adapter for tests and frozen synthetic evaluation."""

    facts_by_case: Mapping[str, Sequence[Mapping]]

    def extract(
        self,
        question: str,
        *,
        case_id: str | None = None,
    ) -> tuple[ScenarioFact, ...]:
        del question
        if not case_id or case_id not in self.facts_by_case:
            raise KeyError(f"no recorded scene facts for case: {case_id}")
        return tuple(
            ScenarioFact.from_mapping(fact)
            for fact in self.facts_by_case[case_id]
        )


@dataclass(frozen=True)
class JsonCompletionFactExtractor:
    """Adapter for a strong model structured-JSON completion function.

    The callback owns transport, authentication, budgeting, and redaction. This
    class validates the returned schema and does not issue network requests.
    """

    complete_json: Callable[[str], str]

    def extract(
        self,
        question: str,
        *,
        case_id: str | None = None,
    ) -> tuple[ScenarioFact, ...]:
        del case_id
        prompt = (
            "Extract only facts explicitly true in the concrete dorm scene. "
            "Do not convert a rule mentioned in the question into an active fact. "
            "Return one JSON object with field facts, an array of objects using "
            "kind, subject, predicate, object, polarity, status, weekday, "
            "clock_minutes, quantity, unit, and source_span. Use canonical labels "
            "and leave unsupported fields null or empty. Scene:\n"
            f"{question.strip()}"
        )
        raw = self.complete_json(prompt)
        try:
            parsed = json.loads(raw)
        except Exception as error:
            raise ValueError("fact extractor returned invalid JSON") from error
        if not isinstance(parsed, dict) or set(parsed) != {"facts"}:
            raise ValueError("fact extractor must return exactly one facts field")
        rows = parsed["facts"]
        if not isinstance(rows, list):
            raise ValueError("fact extractor facts field must be a list")
        return tuple(ScenarioFact.from_mapping(row) for row in rows)
