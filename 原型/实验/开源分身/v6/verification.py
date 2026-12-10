"""Claim-level evidence selection with optional explicit scope binding."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math


V6_EVIDENCE_ACCEPT_SCORE = 0.8


@dataclass(frozen=True)
class ClaimSelection:
    accepted_ids: tuple[str, ...]
    gap_ids: tuple[str, ...]
    best_scores: dict[str, float]
    scope_rejected_ids: tuple[str, ...]
    decisions: tuple[dict, ...]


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
    accept_score: float = V6_EVIDENCE_ACCEPT_SCORE,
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
    accept_score: float = V6_EVIDENCE_ACCEPT_SCORE,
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
