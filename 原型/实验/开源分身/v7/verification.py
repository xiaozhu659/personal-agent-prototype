"""Claim and condition verification for the isolated v7 experiment."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math

from condition_reasoning import assess_condition_applicability


V7_SUPPORT_ACCEPT_SCORE = 0.8
V7_CONDITION_ACCEPT_SCORE = 0.8


@dataclass(frozen=True)
class ClaimSelection:
    accepted_ids: tuple[str, ...]
    gap_ids: tuple[str, ...]
    best_scores: dict[str, float]
    scope_rejected_ids: tuple[str, ...]
    decisions: tuple[dict, ...]


@dataclass(frozen=True)
class ConditionClaimSelection:
    accepted_ids: tuple[str, ...]
    gap_ids: tuple[str, ...]
    best_support_scores: dict[str, float]
    best_condition_scores: dict[str, float]
    scope_rejected_ids: tuple[str, ...]
    condition_rejected_ids: tuple[str, ...]
    decisions: tuple[dict, ...]
    condition_assessments: dict[str, dict] = field(default_factory=dict)


def _validated_scores(
    raw_scores: Sequence[float],
    expected_count: int,
    *,
    label: str,
) -> tuple[float, ...]:
    values = tuple(float(value) for value in raw_scores)
    if len(values) != expected_count:
        raise ValueError(f"{label} returned the wrong number of scores")
    if not all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in values):
        raise ValueError(f"{label} returned a score outside 0..1")
    return values


def select_question_level_evidence(
    question: str,
    candidates: Sequence,
    provider,
    *,
    accept_score: float = V7_SUPPORT_ACCEPT_SCORE,
) -> ClaimSelection:
    if not candidates:
        return ClaimSelection(tuple(), tuple(), {}, tuple(), tuple())
    scores = _validated_scores(
        list(provider.score_support(question, [entry.content for entry in candidates])),
        len(candidates),
        label="question support scorer",
    )
    accepted: set[str] = set()
    gaps: set[str] = set()
    best_scores: dict[str, float] = {}
    decisions = []
    for entry, score in zip(candidates, scores):
        best_scores[entry.id] = score
        if score < accept_score:
            continue
        if entry.status == "尚未知晓":
            gaps.add(entry.id)
        else:
            accepted.add(entry.id)
        decisions.append({
            "claim_index": 0,
            "selected_id": entry.id,
            "score": round(score, 6),
            "reason": "accepted" if entry.status != "尚未知晓" else "gap",
        })
    return ClaimSelection(
        tuple(sorted(accepted)),
        tuple(sorted(gaps)),
        best_scores,
        tuple(),
        tuple(decisions),
    )


def select_claim_level_evidence(
    question: str,
    claims: Sequence[str],
    candidates: Sequence,
    provider,
    *,
    records_by_id: Mapping | None = None,
    enforce_scope: bool = False,
    accept_score: float = V7_SUPPORT_ACCEPT_SCORE,
) -> ClaimSelection:
    """Select one best scope-compatible evidence record per answer claim."""
    cleaned_claims = tuple(claim.strip() for claim in claims)
    if (
        not candidates
        or not cleaned_claims
        or any(not claim for claim in cleaned_claims)
    ):
        return ClaimSelection(tuple(), tuple(), {}, tuple(), tuple())
    documents = [entry.content for entry in candidates]
    best_scores = {entry.id: 0.0 for entry in candidates}
    accepted_ids: set[str] = set()
    gap_ids: set[str] = set()
    scope_rejected_ids: set[str] = set()
    decisions: list[dict] = []

    for claim_index, claim in enumerate(cleaned_claims):
        scores = _validated_scores(
            list(provider.score_claim_support(claim, documents)),
            len(documents),
            label="claim support scorer",
        )
        for entry, score in zip(candidates, scores):
            best_scores[entry.id] = max(best_scores[entry.id], score)

        ordered_indexes = sorted(
            range(len(candidates)),
            key=lambda index: (-scores[index], candidates[index].id),
        )
        context = f"{question}\n{claim}"
        selected_index: int | None = None
        rejected_for_scope: list[str] = []
        for index in ordered_indexes:
            candidate = candidates[index]
            if scores[index] < accept_score:
                break
            record = records_by_id.get(candidate.id) if records_by_id else None
            if (
                enforce_scope
                and record is not None
                and not record.scope_matches(context)
            ):
                rejected_for_scope.append(candidate.id)
                continue
            selected_index = index
            break

        if rejected_for_scope:
            scope_rejected_ids.update(rejected_for_scope)
        if selected_index is None:
            best_index = ordered_indexes[0]
            decisions.append({
                "claim_index": claim_index,
                "selected_id": None,
                "best_candidate_id": candidates[best_index].id,
                "score": round(scores[best_index], 6),
                "reason": (
                    "scope_rejected" if rejected_for_scope else "below_threshold"
                ),
                "rejected_ids": rejected_for_scope,
            })
            continue

        selected = candidates[selected_index]
        if selected.status == "尚未知晓":
            gap_ids.add(selected.id)
        else:
            accepted_ids.add(selected.id)
        decisions.append({
            "claim_index": claim_index,
            "selected_id": selected.id,
            "best_candidate_id": candidates[selected_index].id,
            "score": round(scores[selected_index], 6),
            "reason": "gap" if selected.status == "尚未知晓" else "accepted",
            "rejected_ids": rejected_for_scope,
        })

    return ClaimSelection(
        tuple(sorted(accepted_ids)),
        tuple(sorted(gap_ids)),
        best_scores,
        tuple(sorted(scope_rejected_ids)),
        tuple(decisions),
    )


def select_claim_condition_evidence(
    question: str,
    claims: Sequence[str],
    candidates: Sequence,
    provider,
    *,
    records_by_id: Mapping,
    condition_context: str,
    support_threshold: float = V7_SUPPORT_ACCEPT_SCORE,
    condition_threshold: float = V7_CONDITION_ACCEPT_SCORE,
    enforce_scope: bool = True,
) -> ConditionClaimSelection:
    """Verify claim support and condition applicability after recall.

    Conditional records are not removed before candidate recall. They become
    evidence only when both claim support and condition applicability reach the
    supplied thresholds. Scope aliases remain a separate hard guard.
    """
    cleaned_claims = tuple(claim.strip() for claim in claims)
    if (
        not candidates
        or not cleaned_claims
        or any(not claim for claim in cleaned_claims)
    ):
        return ConditionClaimSelection(
            tuple(), tuple(), {}, {}, tuple(), tuple(), tuple()
        )
    if not 0.0 <= support_threshold <= 1.0:
        raise ValueError("support threshold must be within 0..1")
    if not 0.0 <= condition_threshold <= 1.0:
        raise ValueError("condition threshold must be within 0..1")

    documents = [entry.content for entry in candidates]
    support_scores = {entry.id: 0.0 for entry in candidates}
    condition_scores: dict[str, float] = {
        entry.id: 0.0 for entry in candidates
    }
    conditional = [
        entry
        for entry in candidates
        if str(getattr(entry, "condition", "")).strip()
        not in ("", "无特定条件", "通用", "不限")
    ]
    conditional_ids = {entry.id for entry in conditional}
    for entry in candidates:
        if entry.id not in conditional_ids:
            condition_scores[entry.id] = 1.0

    accepted_ids: set[str] = set()
    gap_ids: set[str] = set()
    scope_rejected_ids: set[str] = set()
    condition_rejected_ids: set[str] = set()
    decisions: list[dict] = []
    condition_assessments: dict[str, dict] = {}

    for claim_index, claim in enumerate(cleaned_claims):
        claim_condition_scores = {
            entry.id: 1.0 if entry.id not in conditional_ids else 0.0
            for entry in candidates
        }
        if conditional:
            condition_views = tuple(dict.fromkeys(
                view.strip()
                for view in (
                    question,
                    claim,
                    f"{question}\n{claim}",
                )
                if view.strip()
            ))
            for condition_view in condition_views:
                validated_condition_scores = _validated_scores(
                    provider.score_condition_applicability(
                        condition_view,
                        [entry.condition for entry in conditional],
                    ),
                    len(conditional),
                    label="condition applicability scorer",
                )
                for entry, score in zip(conditional, validated_condition_scores):
                    claim_condition_scores[entry.id] = max(
                        claim_condition_scores[entry.id],
                        score,
                    )
                    condition_scores[entry.id] = max(
                        condition_scores[entry.id],
                        score,
                    )

            for entry in conditional:
                semantic_condition_score = claim_condition_scores[entry.id]
                assessment = assess_condition_applicability(
                    question,
                    entry.condition,
                    semantic_score=semantic_condition_score,
                )
                if assessment.applies is None:
                    continue
                effective_score = 1.0 if assessment.applies else 0.0
                claim_condition_scores[entry.id] = effective_score
                condition_scores[entry.id] = effective_score
                condition_assessments[entry.id] = {
                    "applies": assessment.applies,
                    "reason": assessment.reason,
                    "semantic_score": round(
                        semantic_condition_score,
                        6,
                    ),
                }

        validated_support_scores = _validated_scores(
            provider.score_claim_support(claim, documents),
            len(documents),
            label="claim support scorer",
        )
        for entry, score in zip(candidates, validated_support_scores):
            support_scores[entry.id] = max(support_scores[entry.id], score)

        ordered_indexes = sorted(
            range(len(candidates)),
            key=lambda index: (
                -min(
                    validated_support_scores[index],
                    claim_condition_scores[candidates[index].id],
                ),
                -validated_support_scores[index],
                candidates[index].id,
            ),
        )
        selected_index: int | None = None
        rejected_for_scope: list[str] = []
        rejected_for_condition: list[str] = []
        for index in ordered_indexes:
            candidate = candidates[index]
            support_score = validated_support_scores[index]
            condition_score = claim_condition_scores[candidate.id]
            record = records_by_id.get(candidate.id)
            if (
                enforce_scope
                and record is not None
                and not record.scope_matches(
                    f"{question}\n{claim}\n{condition_context}"
                )
            ):
                rejected_for_scope.append(candidate.id)
                continue
            if support_score < support_threshold:
                continue
            if condition_score < condition_threshold:
                rejected_for_condition.append(candidate.id)
                continue
            selected_index = index
            break

        scope_rejected_ids.update(rejected_for_scope)
        condition_rejected_ids.update(rejected_for_condition)
        if selected_index is None:
            best_index = ordered_indexes[0]
            decisions.append({
                "claim_index": claim_index,
                "selected_id": None,
                "best_candidate_id": candidates[best_index].id,
                "support_score": round(
                    validated_support_scores[best_index], 6
                ),
                "condition_score": round(
                    claim_condition_scores[candidates[best_index].id], 6
                ),
                "condition_guard": condition_assessments.get(
                    candidates[best_index].id
                ),
                "reason": (
                    "scope_rejected"
                    if rejected_for_scope
                    else "condition_rejected"
                    if rejected_for_condition
                    else "below_support_threshold"
                ),
                "rejected_scope_ids": rejected_for_scope,
                "rejected_condition_ids": rejected_for_condition,
            })
            continue

        selected = candidates[selected_index]
        if selected.status == "尚未知晓":
            gap_ids.add(selected.id)
        else:
            accepted_ids.add(selected.id)
        decisions.append({
            "claim_index": claim_index,
            "selected_id": selected.id,
            "best_candidate_id": selected.id,
            "support_score": round(validated_support_scores[selected_index], 6),
            "condition_score": round(
                claim_condition_scores[selected.id], 6
            ),
            "condition_guard": condition_assessments.get(selected.id),
            "reason": "gap" if selected.status == "尚未知晓" else "accepted",
            "rejected_scope_ids": rejected_for_scope,
            "rejected_condition_ids": rejected_for_condition,
        })

    return ConditionClaimSelection(
        tuple(sorted(accepted_ids)),
        tuple(sorted(gap_ids)),
        support_scores,
        condition_scores,
        tuple(sorted(scope_rejected_ids)),
        tuple(sorted(condition_rejected_ids)),
        tuple(decisions),
        condition_assessments,
    )
