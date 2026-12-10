"""Optional independent span-level verifier adapters for v9."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol


VERIFIER_SIGNALS = frozenset(
    {"no_unsupported_span", "flagged", "unavailable"}
)


class SpanDetector(Protocol):
    def detect(self, request: Any) -> Any: ...


@dataclass(frozen=True)
class FlaggedSpan:
    start: int
    end: int
    text: str
    score: float


@dataclass(frozen=True)
class SpanVerifierSignal:
    """A verification signal, not a substitute for deterministic fact support."""

    status: str
    spans: tuple[FlaggedSpan, ...] = ()
    model_id: str = ""
    reason: str = ""

    def __post_init__(self) -> None:
        if self.status not in VERIFIER_SIGNALS:
            raise ValueError("invalid span verifier signal")


@dataclass(frozen=True)
class LettuceDetectSpanVerifier:
    """Adapter for a caller-provided LettuceDetect detector.

    Importing LettuceDetect is delayed until a call, and no model is downloaded by
    this module. The EuroBERT Chinese checkpoint requires remote code review and a
    compatible transformers version before it can be enabled outside this adapter.
    """

    detector: SpanDetector | None
    model_id: str = ""

    def verify(
        self,
        *,
        claim: str,
        sources: Mapping[str, str],
    ) -> SpanVerifierSignal:
        if self.detector is None:
            return SpanVerifierSignal(
                "unavailable",
                model_id=self.model_id,
                reason="detector_not_configured",
            )
        try:
            from lettucedetect.detectors.types import Chunk, SourcesInput
        except Exception:
            return SpanVerifierSignal(
                "unavailable",
                model_id=self.model_id,
                reason="lettucedetect_not_installed",
            )
        request = SourcesInput(
            sources=[
                Chunk(id=source_id, text=text)
                for source_id, text in sources.items()
            ],
            answer=claim,
        )
        try:
            detection = self.detector.detect(request)
            spans = tuple(
                FlaggedSpan(
                    start=span.start,
                    end=span.end,
                    text=span.text,
                    score=span.score,
                )
                for span in detection.spans
            )
        except Exception:
            return SpanVerifierSignal(
                "unavailable",
                model_id=self.model_id,
                reason="detector_error",
            )
        return SpanVerifierSignal(
            "flagged" if spans else "no_unsupported_span",
            spans=spans,
            model_id=self.model_id,
            reason="unsupported_span_detected" if spans else "no_span_detected",
        )


def require_no_unsupported_span(
    support_status: str,
    signal: SpanVerifierSignal | None,
) -> tuple[str, str]:
    """Downgrade supported claims when an independent verifier flags them."""
    if support_status != "SUPPORTED":
        return support_status, "deterministic_support_not_satisfied"
    if signal is None:
        return "INSUFFICIENT", "independent_verifier_missing"
    if signal.status == "unavailable":
        return "INSUFFICIENT", "independent_verifier_unavailable"
    if signal.status == "flagged":
        return "INSUFFICIENT", "independent_verifier_flagged_span"
    return "SUPPORTED", "deterministic_support_and_no_flagged_span"
