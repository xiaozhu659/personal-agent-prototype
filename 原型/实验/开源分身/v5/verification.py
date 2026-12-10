"""Claim-level evidence selection for the isolated v5 experiment."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math


V5_EVIDENCE_ACCEPT_SCORE = 0.8


@dataclass(frozen=True)
class ClaimSelection:
    accepted_ids: tuple[str, ...]
    gap_ids: tuple[str, ...]
    best_scores: dict[str, float]
    selected_by_claim: tuple[tuple[int, str, float], ...]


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


def score_question_support(
    question: str,
    candidates: Sequence,
    provider,
) -> tuple[float, ...]:
    if not candidates:
        return tuple()
    documents = [entry.content for entry in candidates]
    return _validated_scores(
        list(provider.score_support(question, documents)),
        len(documents),
        label="question support scorer",
    )


def select_question_level_evidence(
    question: str,
    candidates: Sequence,
    provider,
    *,
    accept_score: float = V5_EVIDENCE_ACCEPT_SCORE,
) -> ClaimSelection:
    scores = score_question_support(question, candidates, provider)
    accepted = []
    gaps = []
    best_scores = {}
    for entry, score in zip(candidates, scores):
        best_scores[entry.id] = score
        if score < accept_score:
            continue
        if entry.status == "尚未知晓":
            gaps.append(entry.id)
        else:
            accepted.append(entry.id)
    return ClaimSelection(
        tuple(sorted(accepted)),
        tuple(sorted(gaps)),
        best_scores,
        tuple(),
    )


def select_claim_level_evidence(
    claims: Sequence[str],
    candidates: Sequence,
    provider,
    *,
    accept_score: float = V5_EVIDENCE_ACCEPT_SCORE,
) -> ClaimSelection:
    """Select the best evidence for each claim, never globally accepting all items."""
    cleaned_claims = tuple(claim.strip() for claim in claims)
    if not candidates or not cleaned_claims or any(not claim for claim in cleaned_claims):
        return ClaimSelection(tuple(), tuple(), {}, tuple())
    documents = [entry.content for entry in candidates]
    best_scores = {entry.id: 0.0 for entry in candidates}
    accepted_ids: set[str] = set()
    gap_ids: set[str] = set()
    selected_by_claim: list[tuple[int, str, float]] = []
    for claim_index, claim in enumerate(cleaned_claims):
        raw_scores = provider.score_claim_support(claim, documents)
        scores = _validated_scores(
            list(raw_scores),
            len(documents),
            label="claim support scorer",
        )
        for entry, score in zip(candidates, scores):
            best_scores[entry.id] = max(best_scores[entry.id], score)
        best_index = min(
            range(len(candidates)),
            key=lambda index: (-scores[index], candidates[index].id),
        )
        best_score = scores[best_index]
        selected_entry = candidates[best_index]
        selected_by_claim.append((claim_index, selected_entry.id, best_score))
        if best_score < accept_score:
            continue
        if selected_entry.status == "尚未知晓":
            gap_ids.add(selected_entry.id)
        else:
            accepted_ids.add(selected_entry.id)
    return ClaimSelection(
        tuple(sorted(accepted_ids)),
        tuple(sorted(gap_ids)),
        best_scores,
        tuple(selected_by_claim),
    )
