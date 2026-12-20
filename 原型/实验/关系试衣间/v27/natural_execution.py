"""Two-call Flash-only natural utterance execution and evidence capture.

Only the encrypted evidence vault may persist wording. Public rows contain
digests, counts, status and host label codes, never candidate text.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
V24_ROOT = HERE.parent / "v24"
if str(V24_ROOT) not in sys.path:
    sys.path.append(str(V24_ROOT))

from evidence_vault import (
    MAX_GENERATED_RAW_BYTES,
    MAX_REVIEW_RAW_BYTES,
    utc_now,
)
# The shared helper resolves from v24, while v27's own modules must always win
# for local names such as offline_fixture_ports and development_cases.
while str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))
from utterance_contract import (
    REVIEW_SCHEMA,
    UtteranceContractError,
    generation_request,
    parse_and_validate_review,
    parse_utterance_candidate,
    render_presentation_view,
    review_request,
    seal_utterance_frame,
)


ALLOWED_MODEL_ID = "deepseek-flash"
_IDENTITY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")


def _identity(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _IDENTITY_PATTERN.fullmatch(value) is None:
        raise UtteranceContractError(
            f"{field} 无效",
            code="UTTERANCE_PORT_IDENTITY_INVALID",
        )
    return value


def _snapshot(
    port: object,
    *,
    call_key: str,
    field: str,
) -> tuple[int, int]:
    try:
        snapshot = port.snapshot()  # type: ignore[attr-defined]
    except Exception:
        raise UtteranceContractError(
            "提供器缺少调用快照",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        ) from None
    if not isinstance(snapshot, dict):
        raise UtteranceContractError(
            "提供器调用快照无效",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or calls < 0
        or type(external) is not int
        or external < 0
    ):
        raise UtteranceContractError(
            f"{field} 调用统计无效",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    return calls, external


def _delta(
    before: tuple[int, int],
    after: tuple[int, int],
    *,
    field: str,
) -> tuple[int, int]:
    calls = after[0] - before[0]
    external = after[1] - before[1]
    if calls != 1 or external not in {0, 1}:
        raise UtteranceContractError(
            f"{field} 每次调用必须且只能增加一次",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    return calls, external


def execute_natural_case(
    case: dict[str, Any],
    generator: object,
    reviewer: object,
) -> dict[str, Any]:
    generator_id = _identity(
        getattr(generator, "provider_id", None),
        field="自然台词生成端口",
    )
    generator_model = _identity(
        getattr(generator, "model_id", None),
        field="自然台词生成模型",
    )
    reviewer_id = _identity(
        getattr(reviewer, "reviewer_id", None),
        field="台词复核端口",
    )
    reviewer_model = _identity(
        getattr(reviewer, "model_id", None),
        field="台词复核模型",
    )
    if (
        generator_model != ALLOWED_MODEL_ID
        or reviewer_model != ALLOWED_MODEL_ID
    ):
        raise UtteranceContractError(
            "v27 调用固定使用 deepseek-flash",
            code="FLASH_ONLY_MODEL_REQUIRED",
        )
    if generator_id == reviewer_id:
        raise UtteranceContractError(
            "生成与复核必须使用身份不同的端口",
            code="UTTERANCE_PORTS_NOT_DISTINCT",
        )

    request = generation_request(case)
    generator_before = _snapshot(
        generator,
        call_key="generation_calls",
        field="自然台词生成端口",
    )
    try:
        raw_candidate = generator.generate(deepcopy(request))  # type: ignore[attr-defined]
    except Exception as error:
        code = str(getattr(error, "code", "UTTERANCE_GENERATION_FAILED"))
        raise UtteranceContractError(
            "自然台词生成失败，不自动重试",
            code=code,
        ) from None
    generator_after = _snapshot(
        generator,
        call_key="generation_calls",
        field="自然台词生成端口",
    )
    generation_calls, generation_external = _delta(
        generator_before,
        generator_after,
        field="自然台词生成端口",
    )
    bundle = parse_utterance_candidate(raw_candidate, case)

    reviewer_before = _snapshot(
        reviewer,
        call_key="review_calls",
        field="台词复核端口",
    )
    try:
        raw_review = reviewer.review(  # type: ignore[attr-defined]
            deepcopy(review_request(case, bundle))
        )
    except Exception as error:
        code = str(getattr(error, "code", "UTTERANCE_REVIEW_FAILED"))
        raise UtteranceContractError(
            "台词复核失败，不自动重试",
            code=code,
        ) from None
    reviewer_after = _snapshot(
        reviewer,
        call_key="review_calls",
        field="台词复核端口",
    )
    review_calls, review_external = _delta(
        reviewer_before,
        reviewer_after,
        field="台词复核端口",
    )
    fidelity = parse_and_validate_review(raw_review, case, bundle)
    view = render_presentation_view(case, bundle.candidate_text)
    return {
        "case_id": case["case_id"],
        "accepted": True,
        "frame_digest": bundle.frame["frame_digest"],
        "candidate_digest": bundle.candidate_digest,
        "generation_calls": generation_calls,
        "review_calls": review_calls,
        "external_model_calls": generation_external + review_external,
        "generator_id": generator_id,
        "generator_model_id": generator_model,
        "reviewer_id": reviewer_id,
        "reviewer_model_id": reviewer_model,
        "same_model_two_call_review": True,
        "review_model_independence": False,
        "semantic_review_schema": REVIEW_SCHEMA,
        "verdict": fidelity.verdict,
        "label_codes": [label["code"] for label in view["labels"]],
        "host_suffix_appended": view["host_suffix_appended"],
    }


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


def execute_captured_natural_case(
    case: dict[str, Any],
    generator: object,
    reviewer: object,
    *,
    sequence: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run once and return a sanitized public row plus encrypted-only evidence."""

    captured_generator = _CapturingGenerator(generator)
    captured_reviewer = _CapturingReviewer(reviewer)
    before_generation = generator.snapshot()  # type: ignore[attr-defined]
    before_review = reviewer.snapshot()  # type: ignore[attr-defined]
    accepted = False
    code = ""
    row: dict[str, Any] = {"case_id": case["case_id"]}
    try:
        row.update(
            execute_natural_case(
                case,
                captured_generator,
                captured_reviewer,
            )
        )
        accepted = True
    except UtteranceContractError as error:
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
            bundle = parse_utterance_candidate(raw_candidate, case)
        except UtteranceContractError:
            bundle = None
    generated_capture = _capture(
        raw_candidate,
        limit=MAX_GENERATED_RAW_BYTES,
    )
    reviewed_capture = _capture(
        raw_review,
        limit=MAX_REVIEW_RAW_BYTES,
    )
    frame = seal_utterance_frame(case)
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
            bundle.candidate_digest if bundle is not None else None
        ),
        "candidate_text": bundle.candidate_text if bundle is not None else None,
        "rendered_text": bundle.rendered_text if bundle is not None else None,
        "generated": generated_capture,
        "reviewed": reviewed_capture,
        "captured_at": utc_now(),
    }
    row["evidence_candidate_raw_saved"] = generated_capture["raw"] is not None
    row["evidence_review_raw_saved"] = reviewed_capture["raw"] is not None
    row["evidence_candidate_digest"] = generated_capture["sha256"]
    row["evidence_review_digest"] = reviewed_capture["sha256"]
    return row, evidence


__all__ = [
    "ALLOWED_MODEL_ID",
    "execute_captured_natural_case",
    "execute_natural_case",
]
