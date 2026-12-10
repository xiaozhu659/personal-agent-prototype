"""Isolated v16 orchestration for conservative claim-evidence support."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from evidence_models import GroundedFact
from evidence_verifier import (
    SemanticVerifier,
    apply_veto_only_verifier,
    build_claim_evidence_pair,
    evaluate_deterministic_claim_support,
    evaluate_temporal_validity,
    verifier_signals,
)
from lifecycle_consistency import require_lifecycle_consistency
from models import (
    CONTRADICTED,
    INSUFFICIENT,
    SUPPORTED,
    Diagnostic,
    LifecycleNormalizationResult,
    PrimaryExtractionResult,
    ProfileClaim,
    SupportDecision,
)
from time_expressions import (
    TIME_PARSE_AVAILABLE,
    RecognizersTextAdapter,
    TimeParseResult,
)


class PrimaryExtractor(Protocol):
    def extract(
        self,
        question: str,
        claims: Sequence[ProfileClaim],
    ) -> PrimaryExtractionResult: ...


class LifecycleNormalizer(Protocol):
    def normalize(
        self,
        question: str,
        primary: PrimaryExtractionResult,
    ) -> LifecycleNormalizationResult: ...


@dataclass(frozen=True)
class PipelineResult:
    decisions: tuple[SupportDecision, ...]
    primary: PrimaryExtractionResult
    lifecycle: LifecycleNormalizationResult
    time_parse: TimeParseResult
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def all_supported(self) -> bool:
        return bool(self.decisions) and all(
            decision.status == SUPPORTED for decision in self.decisions
        )

    @property
    def any_contradicted(self) -> bool:
        return any(
            decision.status == CONTRADICTED for decision in self.decisions
        )


class SupportPipeline:
    """Compose extraction, lifecycle, deterministic support, and veto-only checks."""

    def __init__(
        self,
        *,
        primary_extractor: PrimaryExtractor | None = None,
        lifecycle_normalizer: LifecycleNormalizer | None = None,
        time_adapter: RecognizersTextAdapter | None = None,
        semantic_verifier: SemanticVerifier | None = None,
        require_semantic_verification: bool = True,
    ):
        self.primary_extractor = primary_extractor
        self.lifecycle_normalizer = lifecycle_normalizer
        self.time_adapter = time_adapter or RecognizersTextAdapter(
            auto_discover=False
        )
        self.semantic_verifier = semantic_verifier
        self.require_semantic_verification = require_semantic_verification

    def process(
        self,
        question: str,
        claims: Sequence[ProfileClaim],
        *,
        sources: Mapping[str, str],
        reference_time: str | None = None,
        timezone: str | None = None,
    ) -> PipelineResult:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be non-empty text")
        if self.primary_extractor is None or self.lifecycle_normalizer is None:
            raise ValueError(
                "process requires both primary_extractor and lifecycle_normalizer"
            )
        primary = self.primary_extractor.extract(question, claims)
        lifecycle = self.lifecycle_normalizer.normalize(question, primary)
        time_parse = self.time_adapter.parse(question)
        decisions = tuple(
            self.evaluate_claim(
                question=question,
                profile=claim,
                primary=primary,
                lifecycle=lifecycle,
                sources=sources,
                reference_time=reference_time,
                timezone=timezone,
                time_parse=time_parse,
            )
            for claim in claims
        )
        return PipelineResult(
            decisions=decisions,
            primary=primary,
            lifecycle=lifecycle,
            time_parse=time_parse,
        )

    def evaluate_claim(
        self,
        *,
        question: str,
        profile: ProfileClaim,
        primary: PrimaryExtractionResult,
        lifecycle: LifecycleNormalizationResult,
        sources: Mapping[str, str],
        reference_time: str | None = None,
        timezone: str | None = None,
        time_parse: TimeParseResult | None = None,
    ) -> SupportDecision:
        del question
        consistency = require_lifecycle_consistency(primary, lifecycle)
        if not consistency.consistent:
            return SupportDecision(
                INSUFFICIENT,
                consistency.reason,
                profile.claim_id,
                diagnostics=consistency.diagnostics,
            )

        validity_status, validity_reason = evaluate_temporal_validity(
            profile.validity,
            reference_time=reference_time,
        )
        if validity_status != SUPPORTED:
            return SupportDecision(
                validity_status,
                validity_reason,
                profile.claim_id,
                diagnostics=(
                    Diagnostic(
                        code="PROFILE_CLAIM_VALIDITY_NOT_SUPPORTED",
                        stage="profile_validity",
                        message="profile claim validity does not permit current support",
                        details={
                            "reference_time": reference_time,
                            "validity": profile.validity.as_dict(),
                        },
                    ),
                ),
            )

        parsed_time = time_parse or TimeParseResult(
            "unavailable",
            "time_parser_not_invoked",
            parser_id="microsoft-recognizers-text",
        )
        if (
            profile.requires_explicit_time
            and parsed_time.status != TIME_PARSE_AVAILABLE
        ):
            return SupportDecision(
                INSUFFICIENT,
                "time_parser_unavailable",
                profile.claim_id,
                diagnostics=(
                    Diagnostic(
                        code="TIME_PARSER_UNAVAILABLE",
                        stage="time_normalization",
                        message=(
                            "an explicit-time profile condition requires a "
                            "working optional time parser"
                        ),
                        details=parsed_time.as_dict(),
                    ),
                ),
            )
        if (
            profile.requires_explicit_time
            and parsed_time.available
            and not parsed_time.expressions
        ):
            return SupportDecision(
                INSUFFICIENT,
                "explicit_time_not_recognized",
                profile.claim_id,
                diagnostics=(
                    Diagnostic(
                        code="EXPLICIT_TIME_NOT_RECOGNIZED",
                        stage="time_normalization",
                        message=(
                            "the time-dependent profile condition requires an "
                            "explicit recognized time expression"
                        ),
                        details=parsed_time.as_dict(),
                    ),
                ),
            )

        deterministic = evaluate_deterministic_claim_support(
            profile,
            consistency.facts,
            sources=sources,
            timezone=timezone,
        )
        claim_rows = tuple(
            row
            for row in consistency.facts
            if row.evidence_id == profile.claim_id
        )
        pairs = tuple(
            build_claim_evidence_pair(profile, row, sources=sources)
            for row in claim_rows
        )
        if deterministic.status != SUPPORTED:
            return SupportDecision(
                deterministic.status,
                deterministic.reason,
                profile.claim_id,
                deterministic_status=deterministic.status,
                deterministic_reason=deterministic.reason,
                verification_pairs=pairs,
            )

        signals = verifier_signals(self.semantic_verifier, pairs)
        if not signals and self.require_semantic_verification:
            return SupportDecision(
                INSUFFICIENT,
                "semantic_verifier_missing",
                profile.claim_id,
                deterministic_status=deterministic.status,
                deterministic_reason=deterministic.reason,
                verification_pairs=pairs,
            )
        final_status, final_reason = apply_veto_only_verifier(
            deterministic.status,
            deterministic.reason,
            signals,
        )
        if not signals and not self.require_semantic_verification:
            final_status = SUPPORTED
            final_reason = "deterministic_support_semantic_verification_not_required"
        return SupportDecision(
            final_status,
            final_reason,
            profile.claim_id,
            deterministic_status=deterministic.status,
            deterministic_reason=deterministic.reason,
            verifier_signals=signals,
            verification_pairs=pairs,
        )


def evaluate_claim_without_model_passes(
    *,
    profile: ProfileClaim,
    primary_fact: GroundedFact,
    lifecycle_fact: GroundedFact,
    sources: Mapping[str, str],
    verifier: SemanticVerifier,
    time_parse: TimeParseResult | None = None,
    reference_time: str | None = None,
    timezone: str | None = None,
) -> SupportDecision:
    """Convenience entry for already-extracted offline fixtures."""
    pipeline = SupportPipeline(
        semantic_verifier=verifier,
        require_semantic_verification=True,
    )
    primary = PrimaryExtractionResult(candidates=(primary_fact,))
    lifecycle = LifecycleNormalizationResult(candidates=(lifecycle_fact,))
    return pipeline.evaluate_claim(
        question=primary_fact.fact.source_span,
        profile=profile,
        primary=primary,
        lifecycle=lifecycle,
        sources=sources,
        reference_time=reference_time,
        timezone=timezone,
        time_parse=time_parse,
    )


__all__ = [
    "LifecycleNormalizer",
    "PipelineResult",
    "PrimaryExtractor",
    "SupportPipeline",
    "evaluate_claim_without_model_passes",
]
