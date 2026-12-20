"""Flash-only two-call fidelity pipeline for v23.

v22 requires generator and reviewer model IDs to differ.  The project owner
subsequently fixed all future calls to ``deepseek-flash``, so v23 cannot claim
that stronger independent-model property.  This module keeps v22's meaning
frames, v38 review, semantic report validation, distinct port identities,
separate prompts/ledgers and exact one-call accounting, while explicitly
recording that both calls use the same Flash model and may share errors.
"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from fidelity_contract import (
    FidelityError,
    generation_request,
    parse_and_validate_review,
    parse_paraphrase_candidate,
    review_request,
)
from fidelity_adapters import GENERATOR_MODEL_ID, REVIEWER_MODEL_ID


IDENTITY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
ALLOWED_MODEL_ID = "deepseek-flash"


def _identity(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not IDENTITY_PATTERN.fullmatch(value):
        raise FidelityError(f"{field} 无效", code="PORT_IDENTITY_INVALID")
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
        raise FidelityError("提供器缺少调用快照", code="PORT_AUDIT_INVALID") from None
    if not isinstance(snapshot, dict):
        raise FidelityError("提供器调用快照无效", code="PORT_AUDIT_INVALID")
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or calls < 0
        or type(external) is not int
        or external < 0
    ):
        raise FidelityError(f"{field} 调用统计无效", code="PORT_AUDIT_INVALID")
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
        raise FidelityError(
            f"{field} 每次调用必须且只能增加一次",
            code="PORT_AUDIT_INVALID",
        )
    return calls, external


def execute_flash_case(
    case: dict[str, Any],
    generator: object,
    reviewer: object,
) -> dict[str, Any]:
    """Generate once and review once, both with Flash and distinct ports."""

    generator_id = _identity(
        getattr(generator, "provider_id", None),
        field="生成提供器",
    )
    generator_model = _identity(
        getattr(generator, "model_id", None),
        field="生成模型",
    )
    reviewer_id = _identity(
        getattr(reviewer, "reviewer_id", None),
        field="复核器",
    )
    reviewer_model = _identity(
        getattr(reviewer, "model_id", None),
        field="复核模型",
    )
    if (
        generator_model != ALLOWED_MODEL_ID
        or reviewer_model != ALLOWED_MODEL_ID
        or GENERATOR_MODEL_ID != ALLOWED_MODEL_ID
        or REVIEWER_MODEL_ID != ALLOWED_MODEL_ID
    ):
        raise FidelityError(
            "v23 所有调用固定使用 deepseek-flash",
            code="FLASH_ONLY_MODEL_REQUIRED",
        )
    if generator_id == reviewer_id:
        raise FidelityError(
            "生成与复核必须使用身份不同的端口",
            code="FIDELITY_PORTS_NOT_DISTINCT",
        )

    request = generation_request(case)
    generator_before = _snapshot(
        generator,
        call_key="generation_calls",
        field="生成提供器",
    )
    try:
        raw_candidate = generator.generate(deepcopy(request))  # type: ignore[attr-defined]
    except Exception as error:
        code = getattr(error, "code", "FIDELITY_GENERATION_FAILED")
        raise FidelityError("自由表达生成失败，不自动重试", code=str(code)) from None
    generator_after = _snapshot(
        generator,
        call_key="generation_calls",
        field="生成提供器",
    )
    generation_calls, generation_external = _delta(
        generator_before,
        generator_after,
        field="生成提供器",
    )
    bundle = parse_paraphrase_candidate(raw_candidate, case)

    reviewer_before = _snapshot(
        reviewer,
        call_key="review_calls",
        field="语义复核器",
    )
    try:
        raw_review = reviewer.review(  # type: ignore[attr-defined]
            deepcopy(review_request(case, bundle))
        )
    except Exception as error:
        code = getattr(error, "code", "FIDELITY_REVIEW_FAILED")
        raise FidelityError("语义复核失败，不自动重试", code=str(code)) from None
    reviewer_after = _snapshot(
        reviewer,
        call_key="review_calls",
        field="语义复核器",
    )
    review_calls, review_external = _delta(
        reviewer_before,
        reviewer_after,
        field="语义复核器",
    )
    fidelity = parse_and_validate_review(raw_review, case, bundle)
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
        "v38_validated": True,
        "verdict": fidelity.verdict,
    }


__all__ = [
    "ALLOWED_MODEL_ID",
    "execute_flash_case",
]
