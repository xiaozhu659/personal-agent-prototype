"""v25 semantic-review boundary for model-controlled wording.

v22 sends both the model's ``text`` and the host-rendered final sentence to
the reviewer.  The fixed host suffix can then be mistaken for material added
by the model.  v25 keeps the v22 parser, v38 checks and review validator, but
separates those two ownership domains in the request:

* generation may express only the already sealed meaning atoms;
* semantic review judges ``candidate.text`` only;
* the host-owned fixed suffix remains checked and rendered outside review.

The reviewer request does not contain the host suffix or rendered sentence.
No case ID or wording-specific rule is used.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from fidelity_contract import (
    FIXED_UNCERTAINTY,
    GENERATION_SCHEMA,
    REVIEW_REQUEST_SCHEMA,
    CandidateBundle,
    FidelityError,
    generation_request,
    review_request,
)


V25_GENERATION_SCHEMA = "relationship-fitting-room-free-paraphrase-request-v25"
V25_REVIEW_REQUEST_SCHEMA = (
    "relationship-fitting-room-model-text-only-review-request-v25"
)
REVIEW_SUBJECT = "model_generated_text_only"


def prepare_generation_request_from_v22(
    request: dict[str, Any],
) -> dict[str, Any]:
    """Apply v25's generic qualifier ban to a v22 generation payload."""

    expected_keys = {
        "schema",
        "task",
        "actor_id",
        "meaning_frame",
        "fixed_decision",
        "allowed_evidence",
        "output_contract",
    }
    if (
        not isinstance(request, dict)
        or set(request) != expected_keys
        or request.get("schema") != GENERATION_SCHEMA
        or not isinstance(request.get("output_contract"), dict)
    ):
        raise FidelityError(
            "v25 仅接受 v22 生成请求作为上游",
            code="V25_GENERATION_UPSTREAM_INVALID",
        )
    prepared = deepcopy(request)
    contract = prepared["output_contract"]
    contract.update(
        {
            "express_only_sealed_meaning_atoms": True,
            "do_not_add_qualifiers": True,
            "forbidden_unstated_qualifiers": [
                "前提",
                "可用性",
                "时长",
                "频率",
                "程度",
                "方式",
                "例子",
                "其他限定",
            ],
        }
    )
    prepared["schema"] = V25_GENERATION_SCHEMA
    prepared["task"] = "free_dorm_paraphrase_without_added_qualifiers"
    prepared["boundary"] = {
        "meaning_source": "sealed_meaning_frame_only",
        "extra_common_sense_details_allowed": False,
    }
    return prepared


def prepare_generation_request(
    case: dict[str, Any],
) -> dict[str, Any]:
    """Build the v25 generator payload from the unchanged v22 meaning frame."""

    return prepare_generation_request_from_v22(generation_request(case))


def prepare_review_request_from_v22(
    request: dict[str, Any],
) -> dict[str, Any]:
    """Replace v22's mixed ownership payload with a model-text-only payload."""

    expected_keys = {
        "schema",
        "task",
        "meaning_frame",
        "candidate",
        "output_contract",
    }
    if (
        not isinstance(request, dict)
        or set(request) != expected_keys
        or request.get("schema") != REVIEW_REQUEST_SCHEMA
    ):
        raise FidelityError(
            "v25 仅接受 v22 复核请求作为上游",
            code="V25_REVIEW_UPSTREAM_INVALID",
        )
    candidate = request.get("candidate")
    if (
        not isinstance(candidate, dict)
        or set(candidate) != {"text", "rendered_text", "candidate_digest"}
        or not isinstance(candidate.get("text"), str)
        or not isinstance(candidate.get("candidate_digest"), str)
    ):
        raise FidelityError(
            "v22 复核候选结构无效",
            code="V25_REVIEW_UPSTREAM_INVALID",
        )

    output_contract = deepcopy(request["output_contract"])
    output_contract.update(
        {
            "review_subject": REVIEW_SUBJECT,
            "judge_only_candidate_text": True,
            "host_owned_output_excluded": True,
            "do_not_report_host_fixed_suffix_as_added_claim": True,
        }
    )
    return {
        "schema": V25_REVIEW_REQUEST_SCHEMA,
        "task": "judge_model_controlled_paraphrase_only",
        "meaning_frame": deepcopy(request["meaning_frame"]),
        "candidate": {
            "text": candidate["text"],
            "candidate_digest": candidate["candidate_digest"],
            "semantic_scope": REVIEW_SUBJECT,
        },
        "excluded_host_output": {
            "rendered_text_included": False,
            "fixed_uncertainty_suffix_included": False,
            "validated_and_rendered_separately_by_host": True,
        },
        "output_contract": output_contract,
    }


def prepare_review_request(
    case: dict[str, Any],
    bundle: CandidateBundle,
) -> dict[str, Any]:
    """Build a v25 review payload without exposing host-appended wording."""

    return prepare_review_request_from_v22(
        review_request(case, bundle)
    )


def boundary_metadata() -> dict[str, Any]:
    """Return safe constants for plans, reports and audits."""

    return {
        "review_subject": REVIEW_SUBJECT,
        "host_rendered_suffix_in_review": False,
        "fixed_uncertainty_remains_host_owned": True,
        "fixed_uncertainty_length": len(FIXED_UNCERTAINTY),
        "generation_base_schema": GENERATION_SCHEMA,
    }


__all__ = [
    "REVIEW_SUBJECT",
    "V25_GENERATION_SCHEMA",
    "V25_REVIEW_REQUEST_SCHEMA",
    "boundary_metadata",
    "prepare_generation_request",
    "prepare_generation_request_from_v22",
    "prepare_review_request",
    "prepare_review_request_from_v22",
]
