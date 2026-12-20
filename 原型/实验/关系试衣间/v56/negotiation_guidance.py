"""Pre-generation guidance derived only from public history and own state.

The reviewed v41 request and candidate contract stay unchanged.  v56 adds a
host instruction to the generation system prompt so the model can see when an
explicit response is required before it writes a candidate.  A post-generation
guard still decides whether the candidate may enter public history.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any, Mapping

from contracts import ACTION_KINDS, DecisionContext
from decision_contract import (
    GENERATION_SCHEMA,
    context_from_generation_request,
)
from v56.condition_grounding import condition_policy
from v56.counter_willingness import (
    actor_counter_policy,
    narrow_allowed_actions,
)
from v56.consistency_kernel import (
    actor_consistency_policy,
    narrow_allowed_actions as narrow_consistency_actions,
)
from v56.progress_guard import (
    EXPLICIT_RESPONSE_ACTIONS,
    MAX_QUESTIONS_PER_ACTOR,
    MAX_RECORDED_COUNTERPROPOSALS,
    MAX_RECORDED_QUESTIONS,
    PROPOSAL_ACTIONS,
)


SCHEMA = "relationship-fitting-room-v56-next-action-guidance-v1"


def _topic_history(
    context: DecisionContext,
    history: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        item for item in history
        if item.get("topic") == context.scenario.topic
    ]


def next_action_guidance(request: object) -> dict[str, Any]:
    """Return bounded, host-derived choices for the current actor only."""

    if not isinstance(request, dict) or request.get("schema") != GENERATION_SCHEMA:
        raise ValueError("v56 guidance requires the reviewed v41 request")
    context = context_from_generation_request(request)
    history = [deepcopy(item) for item in context.public_history]
    topic_history = _topic_history(context, history)
    offers = [
        item for item in topic_history
        if item.get("action") in PROPOSAL_ACTIONS
    ]
    counters = [
        item for item in topic_history
        if item.get("action") == "counterpropose"
    ]
    questions = [
        item for item in topic_history
        if item.get("action") == "ask"
    ]
    actor_questions = [
        item for item in questions
        if item.get("actor_id") == context.actor_id
    ]
    consistency_policy = actor_consistency_policy(context)
    own_acceptable_offer = next(
        iter(consistency_policy["acceptable_public_offers"][::-1]),
        None,
    )
    required_exit = bool(consistency_policy["required_exit"])
    counter_limit_reached = (
        len(counters) >= MAX_RECORDED_COUNTERPROPOSALS
    )
    must_respond_explicitly = (
        required_exit
        or own_acceptable_offer is not None
        or counter_limit_reached
    )
    question_limit_reached = (
        len(questions) >= MAX_RECORDED_QUESTIONS
        or len(actor_questions) >= MAX_QUESTIONS_PER_ACTOR
    )

    allowed = list(ACTION_KINDS)
    if must_respond_explicitly:
        allowed = [
            action for action in ACTION_KINDS
            if action in EXPLICIT_RESPONSE_ACTIONS
        ]
        phase = "explicit_response_required"
        reason = (
            "actor_state_requires_exit_after_repeated_boundary_violation"
            if required_exit
            else (
                "offer_within_own_state_requires_response"
                if own_acceptable_offer is not None
                else "counterproposal_limit_reached"
            )
        )
    else:
        if question_limit_reached:
            allowed.remove("ask")
        phase = "bounded_negotiation"
        reason = "within_event_allowance"

    counter_policy = actor_counter_policy(context)
    allowed = narrow_allowed_actions(allowed, context)
    allowed = narrow_consistency_actions(allowed, context)

    return {
        "schema": SCHEMA,
        "actor_id": context.actor_id,
        "topic": context.scenario.topic,
        "phase": phase,
        "reason_code": reason,
        "allowed_actions": allowed,
        "must_choose_from_allowed_actions": True,
        "counterproposals_recorded": len(counters),
        "counterproposals_remaining": max(
            0,
            MAX_RECORDED_COUNTERPROPOSALS - len(counters),
        ),
        "questions_recorded": len(questions),
        "questions_remaining": max(
            0,
            min(
                MAX_RECORDED_QUESTIONS - len(questions),
                MAX_QUESTIONS_PER_ACTOR - len(actor_questions),
            ),
        ),
        "host_postcheck_still_required": True,
        "host_accepts_on_actor_behalf": False,
        "private_other_actor_state_included": False,
        "counter_willingness": counter_policy,
        "actor_consistency": consistency_policy,
        "condition_grounding": condition_policy(request),
    }


def guidance_text(guidance: Mapping[str, Any]) -> str:
    return (
        "\n\nv56 主机本轮协商约束：以下内容是由公开历史与当前行动者自己的"
        "状态生成的行动集合，不是对方事实，也不替任何人接受。必须从 "
        "allowed_actions 中选择行动；同一集合已经写入用户请求的 "
        "allowed_actions 与 output_contract.fields.action.enum，三者必须一致。"
        "若回合已要求明确答复，不得继续 propose 或 counterpropose。接受只可"
        "指向当前公开且在本人可接受范围内的方案；"
        "不愿接受时，应按自己的事实和边界选择 defer、refuse、hold_boundary "
        "或 exit 等诚实行动，不得为了结束而虚假接受。此约束不改变严格输出"
        "合同。若 counter_willingness.counterproposal_allowed 为 false，"
        "当前行动者已经明确不愿反提议，本轮不得输出 counterpropose；"
        "这不等于禁止第一次 propose，也不替行动者接受或拒绝。"
        "actor_consistency 是适用于所有行动者的统一约束："
        "propose 或 counterpropose 的完整时段必须落在自己的可接受时段内，"
        "且效果不得触犯自己的事实边界、结构化边界或已经公开保留的边界；"
        "accept_trial 检查被接受方案的全部时段与效果，而不是只看行动名。"
        "proposal_allowed 为 false 时同时移除 propose 与 counterpropose；"
        "accept_trial_allowed 为 false 时本轮不得接受任何越界公开方案。"
        "defer_when_unresolved 为 true 时不得直接提议或接受未决事项。"
        "required_exit 为 true 时，行动者的公开边界已经被再次写进提案，"
        "其既定策略要求本轮只能选择 exit，不得继续反提议、暂缓、拒绝或"
        "再次重复边界。"
        "该结论只读取当前行动者自己的状态和公开历史，不从任意自由文本猜测。"
        "主机仍会在生成后独立校验。terms.conditions 受下方 "
        "condition_grounding 原文白名单约束：没有合适的完整原文就留空，"
        "不得自行增加可用性、检查、许可或其他泛化操作条件。\n"
        + json.dumps(
            deepcopy(dict(guidance)),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


__all__ = [
    "SCHEMA",
    "guidance_text",
    "next_action_guidance",
]
