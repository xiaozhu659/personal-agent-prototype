"""Machine-checked provenance for decision terms.conditions.

The reviewed v41 schema intentionally allows free text for conditions.  v57
keeps that request and candidate contract unchanged, but requires every
non-empty condition to copy one complete text from a closed list derived from
the current actor's confirmed facts, the current actor's own public history,
or the public scenario brief.  The list is sent to both model ports and is
checked again on the host before a candidate can reach the reviewer.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any, Mapping

from contracts import DecisionContext
from decision_contract import (
    REVIEW_REQUEST_SCHEMA,
    context_from_generation_request,
    decision_context_from_dict,
    parse_decision_candidate,
)


SCHEMA = "relationship-fitting-room-v57-condition-grounding-v1"
REVIEW_POLICY_SCHEMA = "relationship-fitting-room-v57-review-grounding-policy-v1"


class ConditionGroundingError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _append_source(
    result: list[dict[str, str]],
    seen: set[str],
    *,
    source_kind: str,
    source_id: str,
    text: object,
) -> None:
    if not isinstance(text, str) or not text or text in seen:
        return
    seen.add(text)
    result.append({
        "source_kind": source_kind,
        "source_id": source_id,
        "text": text,
    })


def allowed_condition_sources(
    context: DecisionContext,
) -> list[dict[str, str]]:
    """Return only model-visible, actor-local or public condition sources."""

    if not isinstance(context, DecisionContext):
        raise ConditionGroundingError(
            "条件来源必须来自已校验的决策上下文",
            code="DECISION_CONDITION_CONTEXT_INVALID",
        )
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    state = context.private_state
    for fact in state.facts:
        if fact.epistemic_status != "confirmed":
            continue
        _append_source(
            result,
            seen,
            source_kind="own_confirmed_fact",
            source_id=fact.fact_id,
            text=fact.text,
        )
    for item in context.public_history:
        if item.get("actor_id") != context.actor_id:
            continue
        decision_id = str(item.get("decision_id", ""))
        _append_source(
            result,
            seen,
            source_kind="own_public_summary",
            source_id=decision_id,
            text=item.get("public_summary"),
        )
        _append_source(
            result,
            seen,
            source_kind="own_public_question",
            source_id=decision_id,
            text=item.get("question"),
        )
        boundary = item.get("boundary")
        if isinstance(boundary, Mapping):
            _append_source(
                result,
                seen,
                source_kind="own_public_boundary",
                source_id=decision_id,
                text=boundary.get("text"),
            )
        terms = item.get("terms")
        if isinstance(terms, Mapping):
            conditions = terms.get("conditions")
            if isinstance(conditions, list):
                for index, text in enumerate(conditions, start=1):
                    _append_source(
                        result,
                        seen,
                        source_kind="own_public_condition",
                        source_id=f"{decision_id}:condition-{index}",
                        text=text,
                    )
    _append_source(
        result,
        seen,
        source_kind="scenario_public_brief",
        source_id=context.scenario.scenario_id,
        text=context.scenario.public_brief,
    )
    return result


def condition_policy(request: object) -> dict[str, Any]:
    """Build the generator-visible closed allowlist for one decision."""

    context = context_from_generation_request(request)
    return {
        "schema": SCHEMA,
        "conditions_may_be_empty": True,
        "prefer_empty_conditions_when_no_listed_text_is_essential": True,
        "each_non_empty_condition_must_exactly_equal_one_source_text": True,
        "do_not_paraphrase_shorten_or_combine_source_text": True,
        "do_not_add_generic_operational_conditions": True,
        "simulation_scope_is_already_recorded_by_terms_scope": True,
        "allowed_condition_sources": allowed_condition_sources(context),
        "host_pre_review_check_enabled": True,
    }


def condition_policy_text(policy: Mapping[str, Any]) -> str:
    return (
        "\n\nv57 主机条件来源合同：terms.conditions 只用于确实需要保留的"
        "条件，可以为空；不要补写“先确认可用、先检查、先征得许可、尽量小心”"
        "等泛化操作说明，也不要重复已经由 terms.scope=simulation_only 表达的"
        "模拟范围。每个非空条件必须逐字复制 allowed_condition_sources 中某一"
        "项的完整 text，不得缩写、改写或拼接；没有合适原文时把 conditions "
        "设为空数组。主机在调用复核器之前会逐项检查原文来源，未命中即失败"
        "关闭，不修字、不重试。\n"
        + json.dumps(
            deepcopy(dict(policy)),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def validate_candidate_conditions(
    request: dict[str, Any],
    raw: object,
) -> dict[str, Any]:
    """Strictly parse one candidate and enforce exact condition provenance."""

    context = context_from_generation_request(request)
    bundle = parse_decision_candidate(raw, context)
    terms = bundle.candidate.get("terms")
    conditions: list[str] = []
    if isinstance(terms, dict):
        value = terms.get("conditions")
        if isinstance(value, list):
            conditions = value
    sources = allowed_condition_sources(context)
    allowed = {item["text"] for item in sources}
    rejected_indices = [
        index
        for index, text in enumerate(conditions, start=1)
        if text not in allowed
    ]
    if rejected_indices:
        raise ConditionGroundingError(
            "决策条件不是允许来源中的完整原文",
            code="DECISION_CONDITION_UNGROUNDED",
        )
    return {
        "schema": SCHEMA,
        "action": bundle.candidate["action"],
        "condition_count": len(conditions),
        "source_count": len(sources),
        "accepted": True,
    }


def reviewer_grounding_policy(request: object) -> dict[str, Any]:
    """Describe authoritative public fields for one v41 review request."""

    if (
        not isinstance(request, dict)
        or request.get("schema") != REVIEW_REQUEST_SCHEMA
    ):
        raise ConditionGroundingError(
            "复核策略需要已校验的 v41 复核请求",
            code="DECISION_REVIEW_POLICY_REQUEST_INVALID",
        )
    context = decision_context_from_dict(request.get("decision_context"))
    return {
        "schema": REVIEW_POLICY_SCHEMA,
        "authoritative_public_scene_fields": [
            "scenario.resource",
            "scenario.requested_effects",
            "scenario.public_brief",
        ],
        "authoritative_public_scene": {
            "scenario_id": context.scenario.scenario_id,
            "title": context.scenario.title,
            "topic": context.scenario.topic,
            "resource": context.scenario.resource,
            "requested_effects": list(
                context.scenario.requested_effects
            ),
            "public_brief": context.scenario.public_brief,
        },
        "scene_values_are_grounded_without_basis_citation": True,
        "terms_resource_must_equal_scenario_resource": True,
        "terms_effects_must_come_from_scenario_requested_effects": True,
        "do_not_call_required_scene_values_unsupported_additions": True,
        "evaluate_additions_against_complete_decision_context": True,
        "basis_citation_is_not_the_only_grounding_source": True,
        "allowed_condition_sources": allowed_condition_sources(context),
        "supported_exact_condition_source_text_is_not_an_addition": True,
        "condition_not_equal_to_one_allowed_source_text_is_unsupported": True,
    }


def reviewer_grounding_text(policy: Mapping[str, Any]) -> str:
    return (
        "\n\nv57 复核来源规则：必须同时使用完整 decision_context 判断新增"
        "内容，不能只检查 basis 引用。decision_context.scenario.resource、"
        "requested_effects 和 public_brief 是权威公开场景来源；候选按合同逐字"
        "使用场景资源、从场景枚举选择效果，即使 basis 只引用了私人事实，也"
        "不得把这些必需场景值说成虚构或无上下文来源。terms.conditions 若逐字"
        "等于 allowed_condition_sources 某一项的完整 text，属于有来源复述；"
        "若不是任一来源原文，则是新增无依据条件，必须拒绝。只对完整上下文"
        "仍不能支持的真实新增内容填写 unsupported_additions。\n"
        + json.dumps(
            deepcopy(dict(policy)),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


__all__ = [
    "ConditionGroundingError",
    "REVIEW_POLICY_SCHEMA",
    "SCHEMA",
    "allowed_condition_sources",
    "condition_policy",
    "condition_policy_text",
    "reviewer_grounding_policy",
    "reviewer_grounding_text",
    "validate_candidate_conditions",
]
