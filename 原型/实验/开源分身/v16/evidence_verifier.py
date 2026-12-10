"""Claim-evidence support checks and veto-only semantic verifier adapters."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any, Protocol


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V9, V10, HERE):
    sys.path.insert(0, str(path))

from evidence_models import EvidenceIssue, EvidenceSpan, GroundedFact
from models import (
    CONTRADICTED,
    INSUFFICIENT,
    SUPPORTED,
    VERIFIER_ACCEPTED,
    VERIFIER_REJECTED,
    VERIFIER_UNAVAILABLE,
    ClaimEvidencePair,
    ProfileClaim,
    TemporalValidity,
    VerifierSignal,
)
from record_support import RecordSupport, evaluate_record_support
from records import V10Record, evaluate_record_support_v10
from structured_models import ScenarioFact
from time_window import TimeWindowSpec


DEFAULT_QWEN_SUPPORT_THRESHOLD = 0.8


class SemanticVerifier(Protocol):
    def verify(self, pair: ClaimEvidencePair) -> VerifierSignal: ...


@dataclass(frozen=True)
class DeterministicSupportResult:
    status: str
    reason: str
    record_support: RecordSupport | None = None
    evidence_issues: tuple[EvidenceIssue, ...] = ()
    time_window_evaluation: object | None = None


def evaluate_temporal_validity(
    validity: TemporalValidity,
    *,
    reference_time: str | None,
) -> tuple[str, str]:
    active = validity.is_active_at(reference_time)
    if active is True:
        return SUPPORTED, "profile_claim_valid_at_reference_time"
    if active is False:
        return INSUFFICIENT, "profile_claim_not_valid_at_reference_time"
    return INSUFFICIENT, "profile_claim_validity_unknown"


def build_claim_evidence_pair(
    profile: ProfileClaim,
    grounded: GroundedFact,
    *,
    sources: Mapping[str, str],
) -> ClaimEvidencePair:
    issues = grounded.validate(sources, location=grounded.evidence_id)
    if issues:
        codes = ", ".join(issue.code for issue in issues)
        raise ValueError(f"grounded fact source validation failed: {codes}")
    return ClaimEvidencePair(
        profile_claim_id=profile.claim_id,
        evidence_id=grounded.evidence_id,
        claim_text=profile.normalized_claim,
        scenario_fact=grounded.fact,
        evidence=grounded.evidence,
    )


def derive_rule_day_weekday(
    window: TimeWindowSpec,
    facts: Sequence[ScenarioFact],
) -> int | None:
    """Derive the rule-day weekday from explicit scene weekday and clock."""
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
    return next(iter(derived)) if len(derived) == 1 else None


def evaluate_deterministic_claim_support(
    profile: ProfileClaim,
    grounded_facts: Sequence[GroundedFact],
    *,
    sources: Mapping[str, str],
    timezone: str | None = None,
) -> DeterministicSupportResult:
    rows = tuple(
        row for row in grounded_facts if row.evidence_id == profile.claim_id
    )
    if not rows:
        return DeterministicSupportResult(
            INSUFFICIENT,
            "claim_evidence_missing",
        )
    if profile.time_window is not None:
        time_window_support = evaluate_record_support_v10(
            V10Record(
                record=profile.record,
                time_window=profile.time_window,
            ),
            rows,
            sources=sources,
            rule_day_weekday=derive_rule_day_weekday(
                profile.time_window,
                tuple(row.fact for row in rows),
            ),
            timezone=timezone,
        )
        evidence_issues = tuple(
            issue
            for row in rows
            for issue in row.validate(sources, location=row.evidence_id)
        )
        return DeterministicSupportResult(
            status=time_window_support.status,
            reason=time_window_support.reason,
            record_support=time_window_support.base_support,
            evidence_issues=evidence_issues,
            time_window_evaluation=time_window_support.time_window_evaluation,
        )
    support = evaluate_record_support(
        profile.record,
        rows,
        sources=sources,
    )
    evidence_issues = tuple(
        issue
        for row in rows
        for issue in row.validate(sources, location=row.evidence_id)
    )
    return DeterministicSupportResult(
        status=support.status,
        reason=support.reason,
        record_support=support,
        evidence_issues=evidence_issues,
    )


def apply_veto_only_verifier(
    deterministic_status: str,
    deterministic_reason: str,
    signals: Sequence[VerifierSignal],
) -> tuple[str, str]:
    """A semantic verifier may veto, but cannot upgrade deterministic support."""
    if deterministic_status != SUPPORTED:
        return deterministic_status, deterministic_reason
    if not signals:
        return INSUFFICIENT, "semantic_verifier_missing"
    if any(signal.status == VERIFIER_REJECTED for signal in signals):
        return INSUFFICIENT, "semantic_verifier_rejected"
    if any(signal.status == VERIFIER_UNAVAILABLE for signal in signals):
        return INSUFFICIENT, "semantic_verifier_unavailable"
    if all(signal.status == VERIFIER_ACCEPTED for signal in signals):
        return SUPPORTED, "deterministic_support_and_verifier_acceptance"
    return INSUFFICIENT, "semantic_verifier_state_unknown"


@dataclass(frozen=True)
class QwenSupportVerifier:
    """Adapter for the project's existing Qwen support scorer."""

    provider: object | None
    threshold: float = DEFAULT_QWEN_SUPPORT_THRESHOLD
    model_id: str = "qwen-support-reranker"

    def __post_init__(self) -> None:
        if not 0.0 < self.threshold <= 1.0:
            raise ValueError("Qwen support threshold must be within (0, 1]")

    def verify(self, pair: ClaimEvidencePair) -> VerifierSignal:
        if self.provider is None:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "qwen_support_provider_not_configured",
                self.model_id,
            )
        try:
            raw_scores = self.provider.score_claim_support(
                pair.render_normalized_fact(),
                [pair.render_source_evidence()],
            )
            source_to_fact_score = float(raw_scores[0])
        except Exception:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "qwen_support_provider_error",
                self.model_id,
            )
        if not 0.0 <= source_to_fact_score <= 1.0:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "qwen_support_score_invalid",
                self.model_id,
            )
        accepted = source_to_fact_score >= self.threshold
        return VerifierSignal(
            VERIFIER_ACCEPTED if accepted else VERIFIER_REJECTED,
            "qwen_accepts_source_to_fact"
            if accepted
            else "qwen_rejects_source_to_fact",
            self.model_id,
            source_to_fact_score,
            pair.evidence,
        )


def _mini_check_values(raw: object) -> tuple[object, object, tuple[Any, ...]]:
    if isinstance(raw, dict):
        labels = raw.get("pred_labels", raw.get("labels"))
        probabilities = raw.get(
            "max_support_probs",
            raw.get("support_probabilities"),
        )
        used = raw.get("used_chunks", ())
        return labels, probabilities, tuple(used) if isinstance(used, list) else ()
    if isinstance(raw, tuple) and len(raw) >= 2:
        used = raw[2] if len(raw) >= 3 and isinstance(raw[2], list) else []
        return raw[0], raw[1], tuple(used)
    raise ValueError("MiniCheck result shape is unsupported")


def _first_value(value: object) -> object:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        if not value:
            raise ValueError("MiniCheck result is empty")
        return value[0]
    return value


def _support_label(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if type(value) is int and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"1", "true", "support", "supported", "entailed"}:
            return True
        if normalized in {
            "0",
            "false",
            "unsupported",
            "not_support",
            "not-supported",
            "neutral",
        }:
            return False
    raise ValueError("MiniCheck support label is unsupported")


@dataclass(frozen=True)
class MiniCheckVerifier:
    """Optional MiniCheck scorer adapter; no package or model is downloaded."""

    scorer: object | None
    model_id: str = "minicheck"

    def verify(self, pair: ClaimEvidencePair) -> VerifierSignal:
        if self.scorer is None:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "minicheck_adapter_not_configured",
                self.model_id,
            )
        document = pair.render_source_evidence()
        try:
            try:
                raw = self.scorer.score(
                    docs=[document],
                    claims=[pair.claim_text],
                    batch_size=1,
                )
            except TypeError:
                raw = self.scorer.score([document], [pair.claim_text])
            labels, probabilities, used_chunks = _mini_check_values(raw)
            label = _support_label(_first_value(labels))
            raw_probability = _first_value(probabilities)
            probability = float(raw_probability)
        except Exception:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "minicheck_inference_or_result_error",
                self.model_id,
            )
        if not 0.0 <= probability <= 1.0:
            return VerifierSignal(
                VERIFIER_UNAVAILABLE,
                "minicheck_probability_invalid",
                self.model_id,
            )
        return VerifierSignal(
            VERIFIER_ACCEPTED if label else VERIFIER_REJECTED,
            "minicheck_accepts_claim_evidence_pair"
            if label
            else "minicheck_rejects_claim_evidence_pair",
            self.model_id,
            probability,
            pair.evidence,
        )


@dataclass(frozen=True)
class ConsensusVerifier:
    """Run independent validators; every one may veto and none may upgrade."""

    verifiers: tuple[SemanticVerifier, ...]

    def __post_init__(self) -> None:
        if not self.verifiers:
            raise ValueError("consensus verifier requires at least one verifier")

    def verify(self, pair: ClaimEvidencePair) -> VerifierSignal:
        signals = tuple(verifier.verify(pair) for verifier in self.verifiers)
        scores = tuple(
            signal.score for signal in signals if signal.score is not None
        )
        score = min(scores) if scores else None
        if any(signal.status == VERIFIER_REJECTED for signal in signals):
            status = VERIFIER_REJECTED
            reason = "consensus_rejected"
        elif any(signal.status == VERIFIER_UNAVAILABLE for signal in signals):
            status = VERIFIER_UNAVAILABLE
            reason = "consensus_verifier_unavailable"
        else:
            status = VERIFIER_ACCEPTED
            reason = "consensus_accepted"
        return VerifierSignal(
            status,
            reason,
            model_id="+".join(
                signal.model_id for signal in signals if signal.model_id
            ),
            score=score,
            used_spans=pair.evidence,
        )


def verifier_signals(
    verifier: SemanticVerifier | None,
    pairs: Sequence[ClaimEvidencePair],
) -> tuple[VerifierSignal, ...]:
    if verifier is None or not pairs:
        return ()
    return tuple(verifier.verify(pair) for pair in pairs)


__all__ = [
    "DEFAULT_QWEN_SUPPORT_THRESHOLD",
    "ConsensusVerifier",
    "DeterministicSupportResult",
    "MiniCheckVerifier",
    "QwenSupportVerifier",
    "SemanticVerifier",
    "apply_veto_only_verifier",
    "build_claim_evidence_pair",
    "derive_rule_day_weekday",
    "evaluate_deterministic_claim_support",
    "evaluate_temporal_validity",
    "verifier_signals",
]
