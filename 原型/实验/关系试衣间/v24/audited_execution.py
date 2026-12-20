"""Execute one Flash-only fidelity case while capturing auditable wording.

Only the encrypted vault may persist the captured raw responses.  The public
row returned here contains hashes, status and capture booleans, never text.
"""

from __future__ import annotations

import hashlib
from typing import Any

from fidelity_contract import (
    FidelityError,
    case_frame,
    parse_paraphrase_candidate,
)
from flash_execution import execute_flash_case
from evidence_vault import (
    MAX_GENERATED_RAW_BYTES,
    MAX_REVIEW_RAW_BYTES,
    utc_now,
)


class _CapturingGenerator:
    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.provider_id = inner.provider_id  # type: ignore[attr-defined]
        self.model_id = inner.model_id  # type: ignore[attr-defined]
        self.last_raw: str | None = None

    def reset(self) -> None:
        self.last_raw = None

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

    def reset(self) -> None:
        self.last_raw = None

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


def execute_captured_case(
    case: dict[str, Any],
    generator: object,
    reviewer: object,
    *,
    sequence: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run one case once and return a public row plus encrypted-only evidence."""

    captured_generator = _CapturingGenerator(generator)
    captured_reviewer = _CapturingReviewer(reviewer)
    before_generation = generator.snapshot()  # type: ignore[attr-defined]
    before_review = reviewer.snapshot()  # type: ignore[attr-defined]
    accepted = False
    code = ""
    row: dict[str, Any] = {"case_id": case["case_id"]}
    try:
        row.update(
            execute_flash_case(
                case,
                captured_generator,
                captured_reviewer,
            )
        )
        accepted = True
    except FidelityError as error:
        code = error.code
    except Exception as error:
        code = str(getattr(error, "code", "EVIDENCE_EXECUTION_FAILED"))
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
    row.update(
        {
            "case_id": case["case_id"],
            "accepted": accepted,
            "result_code": code,
            "generation_calls_delta": generation_delta,
            "review_calls_delta": review_delta,
        }
    )

    raw_candidate = captured_generator.last_raw
    raw_review = captured_reviewer.last_raw
    bundle = None
    if raw_candidate is not None:
        try:
            bundle = parse_paraphrase_candidate(raw_candidate, case)
        except FidelityError:
            bundle = None
    generated_capture = _capture(
        raw_candidate,
        limit=MAX_GENERATED_RAW_BYTES,
    )
    reviewed_capture = _capture(
        raw_review,
        limit=MAX_REVIEW_RAW_BYTES,
    )
    frame = case_frame(case)
    evidence = {
        "case_id": case["case_id"],
        "sequence": sequence,
        "accepted": accepted,
        "result_code": code,
        "verdict": "faithful" if accepted else "",
        "generation_calls_delta": generation_delta,
        "review_calls_delta": review_delta,
        "frame_digest": frame["frame_digest"],
        "candidate_digest": (
            bundle.candidate_digest
            if bundle is not None
            else row.get("candidate_digest")
        ),
        "candidate_text": (
            bundle.candidate["claims"][0]["text"]
            if bundle is not None
            else None
        ),
        "rendered_text": bundle.rendered_text if bundle is not None else None,
        "generated": generated_capture,
        "reviewed": reviewed_capture,
        "captured_at": utc_now(),
    }
    row["evidence_candidate_raw_saved"] = (
        generated_capture["raw"] is not None
    )
    row["evidence_review_raw_saved"] = reviewed_capture["raw"] is not None
    row["evidence_candidate_digest"] = generated_capture["sha256"]
    row["evidence_review_digest"] = reviewed_capture["sha256"]
    return row, evidence


__all__ = ["execute_captured_case"]
