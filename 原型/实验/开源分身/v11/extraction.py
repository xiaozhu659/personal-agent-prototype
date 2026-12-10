"""Build label-only templates and ground model facts without using outcomes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(V10))

from dataset_guard import GuardIssue, validate_fact_source
from evidence_models import EvidenceSpan, GroundedFact
from experiment import parse_draft
from records import V10Record, load_v10_records
from structured_models import ScenarioFact
from time_window import TimeWindowSpec


def _claim_record_ids(case: Mapping[str, Any]) -> tuple[str, ...]:
    draft = parse_draft(case["draft"])
    return tuple(
        dict.fromkeys(
            evidence_id
            for claim in draft.claims
            for evidence_id in claim.evidence_ids
        )
    )


def _template(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    unit: str,
    fields: Sequence[str],
) -> dict[str, Any]:
    return {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "unit": unit,
        "extract_from_scene": list(dict.fromkeys(fields)),
    }


def condition_templates_for_case_v11(
    case: Mapping[str, Any],
    records_by_id: Mapping[str, V10Record],
) -> tuple[dict[str, Any], ...]:
    """Return templates containing labels and fields, never expected values."""
    templates: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def add(template: dict[str, Any]) -> None:
        signature = (
            template["kind"],
            template["subject"],
            template["predicate"],
            template["object"],
            template["unit"],
            tuple(template["extract_from_scene"]),
        )
        if signature not in seen:
            templates.append(template)
            seen.add(signature)

    for evidence_id in _claim_record_ids(case):
        try:
            row = records_by_id[evidence_id]
        except KeyError:
            raise ValueError(f"draft cites an unknown record: {evidence_id}") from None
        record = row.record
        if row.time_window is not None:
            window = row.time_window
            add(
                _template(
                    kind=window.kind,
                    subject=window.subject,
                    predicate=window.predicate,
                    object_label=window.object,
                    unit="",
                    fields=(
                        "polarity",
                        "status",
                        "weekday",
                        "clock_minutes",
                        "source_span",
                    ),
                )
            )
        for clause in record.condition_spec.all_of:
            fields = ["polarity", "status", "source_span"]
            if clause.weekday is not None:
                fields.append("weekday")
            if clause.clock_after is not None or clause.clock_before is not None:
                fields.append("clock_minutes")
            if any(
                value is not None
                for value in (
                    clause.quantity_gte,
                    clause.quantity_lte,
                    clause.quantity_eq,
                )
            ):
                fields.append("quantity")
            add(
                _template(
                    kind=clause.kind,
                    subject=clause.subject,
                    predicate=clause.predicate,
                    object_label=clause.object,
                    unit=clause.unit,
                    fields=fields,
                )
            )
    return tuple(templates)


def _record_cores(row: V10Record) -> tuple[tuple[str, str, str, str], ...]:
    record = row.record
    cores: list[tuple[str, str, str, str]] = []
    if row.time_window is not None:
        window = row.time_window
        cores.append((window.kind, window.subject, window.predicate, ""))
    cores.extend(
        (
            clause.kind,
            clause.subject,
            clause.predicate,
            clause.unit,
        )
        for clause in record.condition_spec.all_of
    )
    return tuple(dict.fromkeys(cores))


def matching_record_ids(
    fact: ScenarioFact,
    *,
    cited_record_ids: Sequence[str],
    records_by_id: Mapping[str, V10Record],
) -> tuple[str, ...]:
    """Match by canonical relation core and unit, not by desired object/state."""
    matches = []
    for evidence_id in cited_record_ids:
        row = records_by_id[evidence_id]
        if any(
            fact.kind == kind
            and fact.subject == subject
            and fact.predicate == predicate
            and fact.unit == unit
            for kind, subject, predicate, unit in _record_cores(row)
        ):
            matches.append(evidence_id)
    return tuple(matches)


def _occurrences(text: str, term: str) -> tuple[int, ...]:
    if not term:
        return ()
    starts: list[int] = []
    start = 0
    while True:
        found = text.find(term, start)
        if found < 0:
            return tuple(starts)
        starts.append(found)
        start = found + 1


def _scope_span(
    scene: str,
    *,
    scope_terms: Sequence[str],
    fact_quote: str,
) -> EvidenceSpan | None:
    """Use one unambiguous record-authored scope phrase from the scene."""
    quote_start = scene.find(fact_quote)
    quote_end = quote_start + len(fact_quote) if quote_start >= 0 else -1
    inside: list[tuple[int, str]] = []
    outside: list[tuple[int, str]] = []
    for term in scope_terms:
        for start in _occurrences(scene, term):
            target = (
                inside
                if quote_start >= 0
                and quote_start <= start
                and start + len(term) <= quote_end
                else outside
            )
            target.append((start, term))
    if inside:
        start, term = sorted(inside)[0]
        end = start + len(term)
        return EvidenceSpan(
            source_id="scene",
            char_start=start,
            char_end=end,
            quote=scene[start:end],
            support_role="scope",
        )
    if len(outside) == 1:
        start, term = outside[0]
        end = start + len(term)
        return EvidenceSpan(
            source_id="scene",
            char_start=start,
            char_end=end,
            quote=scene[start:end],
            support_role="scope",
        )
    return None


@dataclass(frozen=True)
class GroundingResult:
    grounded_facts: tuple[GroundedFact, ...]
    issues: tuple[GuardIssue, ...]
    excluded_fact_count: int
    scope_missing_record_ids: tuple[str, ...]


def ground_extracted_facts(
    case: Mapping[str, Any],
    *,
    records_by_id: Mapping[str, V10Record],
    facts: Sequence[ScenarioFact],
) -> GroundingResult:
    """Validate facts and attach condition/scope spans from the scene only."""
    scene = str(case["question"])
    cited_ids = _claim_record_ids(case)
    grounded: list[GroundedFact] = []
    issues: list[GuardIssue] = []
    excluded = 0
    missing_scope: set[str] = set()

    for index, fact in enumerate(facts):
        fact_issues = validate_fact_source(
            scene,
            fact,
            location=f"{case['id']}.extracted_facts[{index}]",
        )
        if fact_issues:
            issues.extend(fact_issues)
            excluded += 1
            continue
        matches = matching_record_ids(
            fact,
            cited_record_ids=cited_ids,
            records_by_id=records_by_id,
        )
        if not matches:
            issues.append(
                GuardIssue(
                    "fact_without_cited_template",
                    f"{case['id']}.extracted_facts[{index}]",
                    "extracted fact does not match any cited record template",
                )
            )
            excluded += 1
            continue
        condition = EvidenceSpan.from_quote(scene, fact.source_span, "condition")
        for evidence_id in matches:
            record = records_by_id[evidence_id].record
            evidence = [condition]
            if record.exclusive_scope and record.scope_terms:
                scope = _scope_span(
                    scene,
                    scope_terms=record.scope_terms,
                    fact_quote=fact.source_span,
                )
                if scope is None:
                    missing_scope.add(evidence_id)
                else:
                    evidence.append(scope)
            grounded.append(
                GroundedFact(
                    evidence_id=evidence_id,
                    fact=fact,
                    evidence=tuple(evidence),
                )
            )
    return GroundingResult(
        grounded_facts=tuple(grounded),
        issues=tuple(issues),
        excluded_fact_count=excluded,
        scope_missing_record_ids=tuple(sorted(missing_scope)),
    )


def derive_rule_day_weekday(
    window: TimeWindowSpec,
    facts: Sequence[ScenarioFact],
) -> int | None:
    """Derive the rule-day anchor from explicit scene weekday and clock only."""
    derived: set[int] = set()
    for fact in facts:
        if (
            fact.kind != window.kind
            or fact.subject != window.subject
            or fact.predicate != window.predicate
            or fact.weekday is None
            or fact.clock_minutes is None
        ):
            continue
        if window.end_day_offset == 1 and fact.clock_minutes < window.end_minutes:
            derived.add((fact.weekday - 1) % 7)
        else:
            derived.add(fact.weekday)
    if len(derived) == 1:
        return next(iter(derived))
    return None


def normalize_gold_fact(fact: ScenarioFact) -> ScenarioFact:
    """Keep gold facts immutable while exposing one explicit normalization hook."""
    return replace(fact)


def load_records(rows: Sequence[Mapping[str, Any]]) -> dict[str, V10Record]:
    return {row.record.id: row for row in load_v10_records(rows)}
