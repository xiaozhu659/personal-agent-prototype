"""Whole-profile drafting and independent claim validation for v8."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import json
import math
from typing import Callable, Protocol

from condition_state import evaluate_condition
from structured_models import (
    AtomicMemoryRecord,
    ConditionEvaluation,
    ConditionSpec,
)


SUPPORT_ACCEPT_SCORE = 0.8


class ClaimReviewer(Protocol):
    """Independent reviewer used after the first model drafts a claim."""

    def score_claim(self, claim: str, evidence: str) -> float: ...


@dataclass(frozen=True)
class ClaimDraft:
    text: str
    evidence_ids: tuple[str, ...]
    uncertainty: str = ""
    commitment: bool = False


@dataclass(frozen=True)
class StructuredDraft:
    claims: tuple[ClaimDraft, ...]
    follow_up: str | None = None


@dataclass(frozen=True)
class ValidatedClaim:
    text: str
    evidence_ids: tuple[str, ...]
    status: str
    uncertainty: str
    condition_evaluations: dict[str, ConditionEvaluation] = field(
        default_factory=dict
    )
    reviewer_scores: dict[str, float] = field(default_factory=dict)
    reason: str = ""


@dataclass(frozen=True)
class ValidatedDraft:
    accepted: tuple[ValidatedClaim, ...]
    rejected: tuple[ValidatedClaim, ...]
    gaps: tuple[ValidatedClaim, ...]
    follow_up: str | None


class StructuredDraftComposer(Protocol):
    def compose(
        self,
        question: str,
        full_profile_context: str,
    ) -> StructuredDraft: ...


@dataclass(frozen=True)
class RecordedDraftComposer:
    """Offline fixture replaying a synthetic first-model draft."""

    drafts_by_case: Mapping[str, StructuredDraft]

    def compose(
        self,
        question: str,
        full_profile_context: str,
    ) -> StructuredDraft:
        del question, full_profile_context
        raise RuntimeError("recorded composer requires compose_case(case_id)")

    def compose_case(self, case_id: str) -> StructuredDraft:
        if case_id not in self.drafts_by_case:
            raise KeyError(f"no recorded draft for case: {case_id}")
        return self.drafts_by_case[case_id]


@dataclass(frozen=True)
class JsonCompletionDraftComposer:
    """First-model JSON adapter; transport is injected by the caller."""

    complete_json: Callable[[str], str]

    def compose(
        self,
        question: str,
        full_profile_context: str,
    ) -> StructuredDraft:
        prompt = (
            "You are the first model in a dorm-allocation personal agent. "
            "Read the complete authorized profile and answer only from it. "
            "Separate confirmed facts, inference, and unknown. A rule mentioned "
            "inside the question is not evidence that its condition occurred. "
            "Return one JSON object with fields claims and follow_up. claims must "
            "be an array of objects with exactly text, evidence_ids, uncertainty, "
            "and commitment. evidence_ids must be profile IDs. commitment must be "
            "false when the statement would promise, accept, reject, or negotiate "
            "on behalf of the user. Ask a concrete follow_up when evidence is "
            "missing or conflicting.\n\n"
            f"PROFILE:\n{full_profile_context}\n\n"
            f"SCENE QUESTION:\n{question.strip()}"
        )
        raw = self.complete_json(prompt)
        try:
            parsed = json.loads(raw)
        except Exception as error:
            raise ValueError("draft composer returned invalid JSON") from error
        if not isinstance(parsed, dict) or set(parsed) != {"claims", "follow_up"}:
            raise ValueError("draft composer must return claims and follow_up")
        claims = parsed["claims"]
        follow_up = parsed["follow_up"]
        if not isinstance(claims, list):
            raise ValueError("draft claims must be a list")
        if follow_up is not None and not isinstance(follow_up, str):
            raise ValueError("draft follow_up must be null or a string")
        normalized_claims = []
        for row in claims:
            if (
                not isinstance(row, dict)
                or set(row)
                != {"text", "evidence_ids", "uncertainty", "commitment"}
                or not isinstance(row["text"], str)
                or not row["text"].strip()
                or not isinstance(row["evidence_ids"], list)
                or any(
                    not isinstance(item, str) or not item.strip()
                    for item in row["evidence_ids"]
                )
                or not isinstance(row["uncertainty"], str)
                or not isinstance(row["commitment"], bool)
            ):
                raise ValueError("draft claim schema is invalid")
            normalized_claims.append(
                ClaimDraft(
                    text=row["text"].strip(),
                    evidence_ids=tuple(dict.fromkeys(row["evidence_ids"])),
                    uncertainty=row["uncertainty"].strip(),
                    commitment=row["commitment"],
                )
            )
        return StructuredDraft(
            claims=tuple(normalized_claims),
            follow_up=follow_up.strip() if follow_up else None,
        )


@dataclass(frozen=True)
class LocalProviderClaimReviewer:
    provider: object

    def score_claim(self, claim: str, evidence: str) -> float:
        scores = list(self.provider.score_claim_support(claim, [evidence]))
        if len(scores) != 1:
            raise ValueError("claim reviewer returned the wrong score count")
        score = float(scores[0])
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("claim reviewer score is outside 0..1")
        return score


@dataclass(frozen=True)
class JsonCompletionClaimReviewer:
    """Independent second-model reviewer adapter without transport coupling."""

    complete_json: Callable[[str], str]

    def score_claim(self, claim: str, evidence: str) -> float:
        prompt = (
            "Review one claim against one evidence record. Return exactly one "
            "JSON object with field support_score from 0 to 1. The score must be "
            "low if any subject, polarity, action, object, time, frequency, "
            "condition, completion state, scope, or commitment differs.\n\n"
            f"CLAIM:\n{claim.strip()}\n\nEVIDENCE:\n{evidence.strip()}"
        )
        raw = self.complete_json(prompt)
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict) or set(parsed) != {"support_score"}:
                raise ValueError
            score = float(parsed["support_score"])
        except Exception as error:
            raise ValueError("claim reviewer returned invalid JSON") from error
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("claim reviewer score is outside 0..1")
        return score


def _condition_for_record(record: AtomicMemoryRecord) -> ConditionSpec:
    return record.condition_spec


def validate_structured_draft(
    draft: StructuredDraft,
    *,
    facts: Sequence,
    records_by_id: Mapping[str, AtomicMemoryRecord],
    reviewers: Sequence[ClaimReviewer],
    support_threshold: float = SUPPORT_ACCEPT_SCORE,
) -> ValidatedDraft:
    """Validate drafts using scene facts, record conditions, then reviewers."""
    if not 0.0 <= support_threshold <= 1.0:
        raise ValueError("support threshold must be within 0..1")
    if not reviewers:
        raise ValueError("at least one independent claim reviewer is required")

    accepted: list[ValidatedClaim] = []
    rejected: list[ValidatedClaim] = []
    gaps: list[ValidatedClaim] = []
    for claim in draft.claims:
        evidence_ids = tuple(dict.fromkeys(claim.evidence_ids))
        if claim.commitment:
            rejected.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "rejected",
                    claim.uncertainty,
                    reason="commitment_on_behalf_of_user",
                )
            )
            continue
        if not claim.text.strip() or not evidence_ids:
            rejected.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "rejected",
                    claim.uncertainty,
                    reason="missing_claim_or_evidence",
                )
            )
            continue
        missing_ids = [
            evidence_id
            for evidence_id in evidence_ids
            if evidence_id not in records_by_id
        ]
        if missing_ids:
            rejected.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "rejected",
                    claim.uncertainty,
                    reason="unknown_evidence_id",
                )
            )
            continue

        evaluations = {
            evidence_id: evaluate_condition(
                _condition_for_record(records_by_id[evidence_id]),
                facts,
            )
            for evidence_id in evidence_ids
        }
        failed_conditions = [
            evidence_id
            for evidence_id, evaluation in evaluations.items()
            if evaluation.status == "fails"
        ]
        unknown_conditions = [
            evidence_id
            for evidence_id, evaluation in evaluations.items()
            if evaluation.status == "unknown"
        ]
        if failed_conditions or unknown_conditions:
            rejected.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "rejected",
                    claim.uncertainty,
                    condition_evaluations=evaluations,
                    reason=(
                        "condition_failed"
                        if failed_conditions
                        else "condition_unknown"
                    ),
                )
            )
            continue

        review_scores: dict[str, float] = {}
        below_threshold = False
        for evidence_id in evidence_ids:
            evidence = records_by_id[evidence_id].claim
            for reviewer_index, reviewer in enumerate(reviewers):
                score = reviewer.score_claim(claim.text, evidence)
                review_scores[
                    f"reviewer_{reviewer_index + 1}:{evidence_id}"
                ] = round(score, 6)
                if score < support_threshold:
                    below_threshold = True
        if below_threshold:
            rejected.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "rejected",
                    claim.uncertainty,
                    condition_evaluations=evaluations,
                    reviewer_scores=review_scores,
                    reason="independent_review_rejected",
                )
            )
            continue

        if any(
            records_by_id[evidence_id].status == "尚未知晓"
            for evidence_id in evidence_ids
        ):
            gaps.append(
                ValidatedClaim(
                    claim.text,
                    evidence_ids,
                    "unknown",
                    claim.uncertainty or "该资料尚未确认。",
                    condition_evaluations=evaluations,
                    reviewer_scores=review_scores,
                    reason="profile_gap",
                )
            )
            continue
        accepted.append(
            ValidatedClaim(
                claim.text,
                evidence_ids,
                "confirmed",
                claim.uncertainty,
                condition_evaluations=evaluations,
                reviewer_scores=review_scores,
                reason="supported",
            )
        )

    follow_up = draft.follow_up
    if not accepted and follow_up is None:
        follow_up = "当前资料不足以判断这个情境，你能补充当时的具体情况吗？"
    return ValidatedDraft(
        accepted=tuple(accepted),
        rejected=tuple(rejected),
        gaps=tuple(gaps),
        follow_up=follow_up,
    )
