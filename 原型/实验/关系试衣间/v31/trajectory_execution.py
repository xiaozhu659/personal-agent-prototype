"""One deduplicated v31 multi-trajectory bubble execution with capture split.

The v24 evidence payload format is reused unchanged for encrypted capture.
Public rows contain only digests, counts, status, verdict and host label codes.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V24_ROOT = HERE.parent / "v24"
V28_ROOT = HERE.parent / "v28"
V30_ROOT = HERE.parent / "v30"
for directory in (V24_ROOT, V28_ROOT, V30_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import runtime as v30_runtime  # noqa: E402
from evidence_vault import (  # noqa: E402
    MAX_GENERATED_RAW_BYTES,
    MAX_REVIEW_RAW_BYTES,
    utc_now,
)


timeline = v30_runtime.timeline


class _CapturingGenerator:
    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.provider_id = inner.provider_id  # type: ignore[attr-defined]
        self.model_id = inner.model_id  # type: ignore[attr-defined]
        self.last_raw: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return self._inner.snapshot()  # type: ignore[attr-defined]

    def generate(self, request: dict[str, Any]) -> str:
        try:
            raw = self._inner.generate(request)  # type: ignore[attr-defined]
        except Exception:
            self.last_raw = None
            raise
        self.last_raw = raw if isinstance(raw, str) else None
        return raw


class _CapturingReviewer:
    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.reviewer_id = inner.reviewer_id  # type: ignore[attr-defined]
        self.model_id = inner.model_id  # type: ignore[attr-defined]
        self.last_raw: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return self._inner.snapshot()  # type: ignore[attr-defined]

    def review(self, request: dict[str, Any]) -> str:
        try:
            raw = self._inner.review(request)  # type: ignore[attr-defined]
        except Exception:
            self.last_raw = None
            raise
        self.last_raw = raw if isinstance(raw, str) else None
        return raw


def _capture(raw: str | None, *, limit: int) -> dict[str, Any]:
    if raw is None:
        return {
            "raw": None,
            "sha256": None,
            "bytes": None,
            "omitted_due_to_limit": False,
        }
    encoded = raw.encode("utf-8")
    omitted = len(encoded) > limit
    return {
        "raw": None if omitted else raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": omitted,
    }


def execute_captured_dialogue_action(
    action: dict[str, Any],
    generator: object,
    reviewer: object,
    *,
    sequence: int,
    case_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run one unique sealed utterance frame once and capture raw responses."""

    captured_generator = _CapturingGenerator(generator)
    captured_reviewer = _CapturingReviewer(reviewer)
    before_generation = generator.snapshot()  # type: ignore[attr-defined]
    before_review = reviewer.snapshot()  # type: ignore[attr-defined]
    accepted = False
    code = ""
    execution: Any = None
    row: dict[str, Any] = {
        "case_id": case_id,
        "representative_action_id": action["id"],
        "mode": "dialogue",
    }
    try:
        execution = timeline.execute_dialogue_action(
            action,
            captured_generator,
            captured_reviewer,
        )
        accepted = True
    except timeline.TimelinePresentationError as error:
        code = error.code
    except Exception as error:
        code = str(getattr(error, "code", "UTTERANCE_EXECUTION_FAILED"))
    after_generation = generator.snapshot()  # type: ignore[attr-defined]
    after_review = reviewer.snapshot()  # type: ignore[attr-defined]
    generation_delta = (
        after_generation["generation_calls"]
        - before_generation["generation_calls"]
    )
    review_delta = (
        after_review["review_calls"]
        - before_review["review_calls"]
    )
    external_delta = (
        after_generation["external_model_calls"]
        - before_generation["external_model_calls"]
        + after_review["external_model_calls"]
        - before_review["external_model_calls"]
    )
    frame = timeline.seal_utterance_frame(action)
    raw_candidate = captured_generator.last_raw
    raw_review = captured_reviewer.last_raw
    bundle: Any = None
    if raw_candidate is not None:
        try:
            bundle = timeline.parse_utterance_candidate(raw_candidate, action)
        except timeline.TimelinePresentationError:
            bundle = None
    generated_capture = _capture(
        raw_candidate,
        limit=MAX_GENERATED_RAW_BYTES,
    )
    reviewed_capture = _capture(
        raw_review,
        limit=MAX_REVIEW_RAW_BYTES,
    )
    verdict = ""
    labels: list[dict[str, str]] = []
    if execution is not None:
        verdict = execution.view["utterance_review"]["verdict"]
        labels = execution.view["labels"]
    row.update(
        {
            "accepted": accepted,
            "result_code": code,
            "frame_digest": frame["frame_digest"],
            "candidate_digest": (
                bundle.candidate_digest if bundle is not None else None
            ),
            "verdict": verdict,
            "label_codes": [label["code"] for label in labels],
            "generation_calls_delta": generation_delta,
            "review_calls_delta": review_delta,
            "external_model_calls_delta": external_delta,
            "same_model_two_call_review": True,
            "review_model_independence": False,
            "host_suffix_appended": False,
            "evidence_candidate_raw_saved": generated_capture["raw"] is not None,
            "evidence_review_raw_saved": reviewed_capture["raw"] is not None,
            "evidence_candidate_digest": generated_capture["sha256"],
            "evidence_review_digest": reviewed_capture["sha256"],
        }
    )
    evidence = {
        "case_id": case_id,
        "sequence": sequence,
        "accepted": accepted,
        "result_code": code,
        "verdict": verdict,
        "generation_calls_delta": generation_delta,
        "review_calls_delta": review_delta,
        "frame_digest": frame["frame_digest"],
        "candidate_digest": (
            bundle.candidate_digest if bundle is not None else None
        ),
        "candidate_text": bundle.candidate_text if bundle is not None else None,
        "rendered_text": bundle.rendered_text if bundle is not None else None,
        "generated": generated_capture,
        "reviewed": reviewed_capture,
        "captured_at": utc_now(),
    }
    return row, evidence


__all__ = ["execute_captured_dialogue_action", "timeline"]
