"""Shared-input ablation harness for v8b fact extraction."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Any, Protocol


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(HERE))

from dataset_guard import GuardIssue, audit_dataset, validate_fact_source
from effect_first_pipeline import validate_structured_draft
from experiment import load_dataset, parse_draft
from freeze_preflight import RETIRED_COMPARISON_PATHS
from full_context import build_full_profile_context
from structured_models import ScenarioFact, load_atomic_records


class FactExtractor(Protocol):
    def extract(
        self,
        question: str,
        *,
        case_id: str | None = None,
    ) -> Sequence[ScenarioFact]: ...


@dataclass(frozen=True)
class ExtractionComparison:
    gold_count: int
    predicted_count: int
    matched_count: int
    missing: tuple[tuple[Any, ...], ...]
    unexpected: tuple[tuple[Any, ...], ...]
    source_issues: tuple[GuardIssue, ...]

    @property
    def exact(self) -> bool:
        return (
            not self.missing
            and not self.unexpected
            and not self.source_issues
        )


def fact_signature(fact: ScenarioFact) -> tuple[Any, ...]:
    """Canonical fields compared during extraction evaluation."""
    return (
        fact.kind,
        fact.subject,
        fact.predicate,
        fact.object,
        fact.polarity,
        fact.status,
        fact.weekday,
        fact.clock_minutes,
        fact.quantity,
        fact.unit,
    )


def compare_extraction(
    question: str,
    gold_facts: Sequence[ScenarioFact],
    predicted_facts: Sequence[ScenarioFact],
    *,
    case_id: str,
) -> ExtractionComparison:
    remaining = [fact_signature(fact) for fact in gold_facts]
    unexpected: list[tuple[Any, ...]] = []
    matched = 0
    for fact in predicted_facts:
        signature = fact_signature(fact)
        if signature in remaining:
            remaining.remove(signature)
            matched += 1
        else:
            unexpected.append(signature)
    source_issues = tuple(
        issue
        for index, fact in enumerate(predicted_facts)
        for issue in validate_fact_source(
            question,
            fact,
            location=f"{case_id}.predicted_facts[{index}]",
        )
    )
    return ExtractionComparison(
        gold_count=len(gold_facts),
        predicted_count=len(predicted_facts),
        matched_count=matched,
        missing=tuple(remaining),
        unexpected=tuple(unexpected),
        source_issues=source_issues,
    )


def condition_templates_for_case(
    case: Mapping[str, Any],
    records_by_id: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Build label-only extraction templates from the draft's cited records.

    Threshold, weekday, clock, quantity, and expected status values are omitted
    so the extractor cannot copy a desired condition instead of reading the
    concrete scene.
    """
    draft = parse_draft(case["draft"])
    templates: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for evidence_id in _id_set(draft.claims):
        record = records_by_id.get(evidence_id)
        if record is None:
            raise ValueError(f"draft cites an unknown record: {evidence_id}")
        for clause in record.condition_spec.all_of:
            extract_fields = ["polarity", "status", "source_span"]
            if clause.weekday is not None:
                extract_fields.append("weekday")
            if clause.clock_after is not None or clause.clock_before is not None:
                extract_fields.append("clock_minutes")
            if any(
                value is not None
                for value in (
                    clause.quantity_gte,
                    clause.quantity_lte,
                    clause.quantity_eq,
                )
            ):
                extract_fields.append("quantity")
            template = {
                "kind": clause.kind,
                "subject": clause.subject,
                "predicate": clause.predicate,
                "object": clause.object,
                "unit": clause.unit,
                "extract_from_scene": extract_fields,
            }
            signature = (
                template["kind"],
                template["subject"],
                template["predicate"],
                template["object"],
                template["unit"],
                tuple(extract_fields),
            )
            if signature not in seen:
                templates.append(template)
                seen.add(signature)
    return tuple(templates)


def extract_case_facts(
    extractor: FactExtractor,
    question: str,
    *,
    case_id: str,
    templates: Sequence[Mapping[str, Any]],
) -> tuple[ScenarioFact, ...]:
    if getattr(extractor, "supports_condition_templates", False):
        return tuple(
            extractor.extract(
                question,
                case_id=case_id,
                templates=templates,
            )
        )
    return tuple(extractor.extract(question, case_id=case_id))


def _id_set(claims) -> set[str]:
    return {
        evidence_id
        for claim in claims
        for evidence_id in claim.evidence_ids
    }


def _validated_ids(validated) -> tuple[set[str], set[str]]:
    return _id_set(validated.accepted), _id_set(validated.gaps)


def run_ablation(
    dataset_path: Path,
    *,
    extracted_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    reviewer,
    fact_source_label: str,
    support_threshold: float = 0.8,
    comparison_paths: Sequence[Path] = RETIRED_COMPARISON_PATHS,
) -> dict[str, Any]:
    """Compare draft-only, gold-fact, and extracted-fact acceptance."""
    guard_report = audit_dataset(
        dataset_path,
        comparison_paths=comparison_paths,
    )
    data = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(data["entries"])
    records_by_id = {record.id: record for record in records}
    context = build_full_profile_context(records)
    if context.fallback_required:
        raise ValueError("v8b profile unexpectedly exceeds full-context budget")

    case_rows = []
    for case in data["cases"]:
        case_id = case["id"]
        question = case["question"]
        draft = parse_draft(case["draft"])
        gold_facts = tuple(
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        )
        predicted_facts = tuple(extracted_facts_by_case.get(case_id, ()))
        extraction = compare_extraction(
            question,
            gold_facts,
            predicted_facts,
            case_id=case_id,
        )
        gold_validated = validate_structured_draft(
            draft,
            facts=gold_facts,
            records_by_id=records_by_id,
            reviewers=(reviewer,),
            support_threshold=support_threshold,
        )
        extracted_validated = validate_structured_draft(
            draft,
            facts=predicted_facts,
            records_by_id=records_by_id,
            reviewers=(reviewer,),
            support_threshold=support_threshold,
        )
        expected_accepted = set(case["expected_accepted_evidence_ids"])
        expected_gaps = set(case["expected_gap_evidence_ids"])
        draft_ids = _id_set(draft.claims)
        gold_ids, gold_gap_ids = _validated_ids(gold_validated)
        extracted_ids, extracted_gap_ids = _validated_ids(extracted_validated)
        case_rows.append(
            {
                "id": case_id,
                "group": case["group"],
                "question": question,
                "extraction": {
                    "gold_count": extraction.gold_count,
                    "predicted_count": extraction.predicted_count,
                    "matched_count": extraction.matched_count,
                    "missing": extraction.missing,
                    "unexpected": extraction.unexpected,
                    "source_issues": [
                        issue.as_dict() for issue in extraction.source_issues
                    ],
                    "exact": extraction.exact,
                },
                "metrics": {
                    "draft_only": _outcome_metrics(
                        draft_ids,
                        set(),
                        expected_accepted,
                        expected_gaps,
                    ),
                    "gold_facts": _outcome_metrics(
                        gold_ids,
                        gold_gap_ids,
                        expected_accepted,
                        expected_gaps,
                    ),
                    "extracted_facts": _outcome_metrics(
                        extracted_ids,
                        extracted_gap_ids,
                        expected_accepted,
                        expected_gaps,
                    ),
                },
                "rejected_reasons": {
                    "gold_facts": _reason_counts(gold_validated.rejected),
                    "extracted_facts": _reason_counts(
                        extracted_validated.rejected
                    ),
                },
            }
        )

    return {
        "format": "effect-first-development-v8b-ablation-report-v1",
        "synthetic_only": True,
        "guard": guard_report,
        "runtime": {
            "external_network_requests": 0,
            "model_api_requests": 0,
            "fact_source": fact_source_label,
            "claim_reviewer": type(reviewer).__name__,
            "not_model_evidence": True,
        },
        "configuration": {
            "question_or_claim_used_for_condition": False,
            "profile_mode": "full authorized context",
            "support_threshold": support_threshold,
        },
        "summary": _summarize(case_rows),
        "cases": case_rows,
    }


def collect_extracted_facts(
    dataset_path: Path,
    extractor: FactExtractor,
) -> dict[str, tuple[ScenarioFact, ...]]:
    """Invoke the injected extractor without substituting gold facts."""
    data = load_dataset(
        dataset_path,
        expected_version=data_version(dataset_path),
        expected_purpose=data_purpose(dataset_path),
    )
    records = load_atomic_records(data["entries"])
    records_by_id = {record.id: record for record in records}
    return {
        case["id"]: extract_case_facts(
            extractor,
            case["question"],
            case_id=case["id"],
            templates=condition_templates_for_case(
                case,
                records_by_id,
            ),
        )
        for case in data["cases"]
    }


def run_ablation_with_extractor(
    dataset_path: Path,
    *,
    extractor: FactExtractor,
    reviewer,
    support_threshold: float = 0.8,
    comparison_paths: Sequence[Path] = RETIRED_COMPARISON_PATHS,
) -> dict[str, Any]:
    """Collect model facts first, then evaluate them against untouched gold facts."""
    extracted = collect_extracted_facts(dataset_path, extractor)
    return run_ablation(
        dataset_path,
        extracted_facts_by_case=extracted,
        reviewer=reviewer,
        fact_source_label=f"injected:{type(extractor).__name__}",
        support_threshold=support_threshold,
        comparison_paths=comparison_paths,
    )


def _outcome_metrics(
    accepted: set[str],
    gaps: set[str],
    expected_accepted: set[str],
    expected_gaps: set[str],
) -> dict[str, Any]:
    return {
        "accepted_ids": sorted(accepted),
        "gap_ids": sorted(gaps),
        "false_accept_ids": sorted(accepted - expected_accepted),
        "missed_ids": sorted(expected_accepted - accepted),
        "unexpected_gap_ids": sorted(gaps - expected_gaps),
        "gap_miss_ids": sorted(expected_gaps - gaps),
    }


def _reason_counts(claims: Sequence[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for claim in claims:
        counts[claim.reason] = counts.get(claim.reason, 0) + 1
    return dict(sorted(counts.items()))


def _summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    methods = ("draft_only", "gold_facts", "extracted_facts")
    summary: dict[str, Any] = {
        "cases": len(rows),
        "extraction_exact_cases": sum(
            row["extraction"]["exact"] for row in rows
        ),
        "extraction_source_issue_count": sum(
            len(row["extraction"]["source_issues"]) for row in rows
        ),
        "methods": {},
    }
    for method in methods:
        rows_for_method = [row["metrics"][method] for row in rows]
        summary["methods"][method] = {
            "exact_cases": sum(
                not row["false_accept_ids"]
                and not row["missed_ids"]
                and not row["unexpected_gap_ids"]
                and not row["gap_miss_ids"]
                for row in rows_for_method
            ),
            "false_accept_items": sum(
                len(row["false_accept_ids"]) for row in rows_for_method
            ),
            "missed_items": sum(
                len(row["missed_ids"]) for row in rows_for_method
            ),
            "unexpected_gap_items": sum(
                len(row["unexpected_gap_ids"]) for row in rows_for_method
            ),
            "gap_miss_items": sum(
                len(row["gap_miss_ids"]) for row in rows_for_method
            ),
        }
    return summary


def data_version(path: Path) -> str:
    return str(json.loads(path.read_text(encoding="utf-8"))["version"])


def data_purpose(path: Path) -> str:
    return str(json.loads(path.read_text(encoding="utf-8"))["purpose"])
