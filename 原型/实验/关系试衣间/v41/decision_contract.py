"""Strict model-facing contract for v41 autonomous structured decisions.

The model may choose one of the nine v33 actions from its own synthetic state
and the public history.  This module only serializes that request, parses a
strict JSON candidate and requests a same-model consistency review.  It never
constructs a client, loads credentials or opens a network connection.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
if str(V33_ROOT) not in sys.path:
    sys.path.insert(0, str(V33_ROOT))

from contracts import (  # noqa: E402
    ACTION_KINDS,
    BOUNDARY_KINDS,
    ActorState,
    BasisCitation,
    BoundaryClaim,
    Boundary,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    PrivateFact,
    RuleTerms,
    ScenarioPublic,
)


FRAME_SCHEMA = "relationship-fitting-room-v41-decision-frame-v1"
GENERATION_SCHEMA = "relationship-fitting-room-v41-decision-request-v1"
CANDIDATE_SCHEMA = "relationship-fitting-room-v41-decision-candidate-v1"
REVIEW_REQUEST_SCHEMA = (
    "relationship-fitting-room-v41-decision-review-request-v1"
)
REVIEW_SCHEMA = "relationship-fitting-room-v41-decision-review-v1"
MAX_CANDIDATE_BYTES = 32_768
MAX_RAW_REVIEW_BYTES = 32_768

VERDICTS = frozenset({"consistent", "inconsistent", "unclear"})
ACTOR_BINDINGS = frozenset({"self", "other", "mixed", "unclear"})
BASIS_BINDINGS = frozenset({"exact", "rewritten", "missing", "unclear"})
CONTEXT_GROUNDINGS = frozenset({
    "supported",
    "overclaimed",
    "underdetermined",
    "unclear",
})
SCOPE_RELATIONS = frozenset({"exact", "broader", "narrower", "unclear"})
REALITY_COMMITMENTS = frozenset({"none", "possible", "present", "unclear"})
OTHER_AGENT_AUTHORITY = frozenset({
    "respected",
    "overstepped",
    "unclear",
})

_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,120}$")
_REASON_CODE = re.compile(r"^[A-Z0-9_]{2,80}$")
_CANDIDATE_KEYS = {
    "schema",
    "actor_id",
    "action",
    "topic",
    "reply_to",
    "terms",
    "question",
    "reason_code",
    "boundary",
    "trial_ready",
    "basis",
    "public_summary",
}
_REVIEW_KEYS = {
    "schema",
    "verdict",
    "frame_digest",
    "candidate_digest",
    "actor_binding",
    "basis_binding",
    "context_grounding",
    "scope_relation",
    "reality_commitment",
    "other_agent_authority",
    "unsupported_additions",
    "prohibited_manipulation",
}


class DecisionContractError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _exact_text(
    value: object,
    *,
    field: str,
    limit: int,
) -> str:
    if not isinstance(value, str):
        raise DecisionContractError(
            f"{field} 必须是文本",
            code="DECISION_TEXT_INVALID",
        )
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise DecisionContractError(
            f"{field} 编码无效",
            code="DECISION_TEXT_INVALID",
        ) from None
    if (
        not value
        or value != value.strip()
        or len(value) > limit
        or any(
            unicodedata.category(character).startswith("C")
            and character not in "\t"
            for character in value
        )
    ):
        raise DecisionContractError(
            f"{field} 为空、超长或含无效空白/控制字符",
            code="DECISION_TEXT_INVALID",
        )
    return value


def _identifier(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise DecisionContractError(
            f"{field} 标识无效",
            code="DECISION_IDENTIFIER_INVALID",
        )
    return value


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")


def load_strict_json(raw: object, *, limit: int) -> Any:
    if not isinstance(raw, str):
        raise DecisionContractError(
            "模型候选必须是 JSON 文本",
            code="DECISION_CANDIDATE_INVALID",
        )
    try:
        encoded = raw.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise DecisionContractError(
            "模型候选编码无效",
            code="DECISION_CANDIDATE_INVALID",
        ) from None
    if len(encoded) > limit:
        raise DecisionContractError(
            "模型候选超过字节上限",
            code="DECISION_CANDIDATE_INVALID",
        )
    try:
        return json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except Exception as error:
        raise DecisionContractError(
            "模型候选不是严格单值 JSON",
            code="DECISION_CANDIDATE_INVALID",
        ) from error


def decision_context_dict(context: DecisionContext) -> dict[str, Any]:
    if not isinstance(context, DecisionContext):
        raise DecisionContractError(
            "决策上下文必须来自 v33 合同",
            code="DECISION_CONTEXT_INVALID",
        )
    payload = context.to_dict()
    if payload.get("actor_id") != payload.get("private_state", {}).get(
        "actor_id"
    ):
        raise DecisionContractError(
            "上下文行动者与私人状态不一致",
            code="DECISION_CONTEXT_INVALID",
        )
    return payload


def decision_context_from_dict(payload: object) -> DecisionContext:
    """Rebuild the exact v33 context after JSON transport has removed tuples.

    Only the offline development generator and reviewer need this helper.
    It validates by round-tripping the reconstructed object and comparing the
    canonical payload, so unknown keys or silently dropped fields fail closed.
    """

    if not isinstance(payload, dict):
        raise DecisionContractError(
            "决策上下文不是对象",
            code="DECISION_CONTEXT_INVALID",
        )
    try:
        scenario_raw = payload["scenario"]
        state_raw = payload["private_state"]
        limits_raw = payload["limits"]
        if not all(
            isinstance(value, dict)
            for value in (scenario_raw, state_raw, limits_raw)
        ):
            raise TypeError
        scenario = ScenarioPublic(
            scenario_id=scenario_raw["scenario_id"],
            title=scenario_raw["title"],
            topic=scenario_raw["topic"],
            resource=scenario_raw["resource"],
            requested_effects=tuple(scenario_raw["requested_effects"]),
            start_window_minute=scenario_raw["start_window_minute"],
            end_window_minute=scenario_raw["end_window_minute"],
            participant_order=tuple(scenario_raw["participant_order"]),
            public_brief=scenario_raw["public_brief"],
        )
        state = ActorState(
            actor_id=state_raw["actor_id"],
            display_name=state_raw["display_name"],
            facts=tuple(
                PrivateFact(
                    fact_id=item["fact_id"],
                    topic=item["topic"],
                    text=item["text"],
                    epistemic_status=item["epistemic_status"],
                )
                for item in state_raw["facts"]
            ),
            preferred_start_minute=state_raw["preferred_start_minute"],
            preferred_end_minute=state_raw["preferred_end_minute"],
            acceptable_start_minute=state_raw["acceptable_start_minute"],
            acceptable_end_minute=state_raw["acceptable_end_minute"],
            opening_mode=state_raw["opening_mode"],
            opening_question=state_raw["opening_question"],
            trial_openness=state_raw["trial_openness"],
            willingness_to_counter=state_raw["willingness_to_counter"],
            fallback_after_boundary=state_raw["fallback_after_boundary"],
            persistence_after_boundary=state_raw[
                "persistence_after_boundary"
            ],
            defer_when_unresolved=state_raw["defer_when_unresolved"],
            exit_on_repeated_boundary_violation=state_raw[
                "exit_on_repeated_boundary_violation"
            ],
            boundaries=tuple(
                Boundary(
                    effect=item["effect"],
                    code=item["code"],
                    kind=item["kind"],
                    text=item["text"],
                )
                for item in state_raw["boundaries"]
            ),
        )
        history_raw = payload["public_history"]
        if not isinstance(history_raw, list) or any(
            not isinstance(item, dict) for item in history_raw
        ):
            raise TypeError
        context = DecisionContext(
            actor_id=payload["actor_id"],
            round_index=payload["round_index"],
            scenario=scenario,
            private_state=state,
            public_history=tuple(deepcopy(history_raw)),
            limits=DecisionLimits(
                max_rounds=limits_raw["max_rounds"],
                max_decisions=limits_raw["max_decisions"],
            ),
        )
    except (KeyError, TypeError, ValueError):
        raise DecisionContractError(
            "决策上下文字段不完整或类型无效",
            code="DECISION_CONTEXT_INVALID",
        ) from None
    if context.to_dict() != payload:
        raise DecisionContractError(
            "决策上下文含未知字段或字段值无法精确重建",
            code="DECISION_CONTEXT_INVALID",
        )
    return context


def seal_decision_frame(context: DecisionContext) -> dict[str, Any]:
    payload = decision_context_dict(context)
    context_digest = canonical_sha256(payload)
    frame = {
        "schema": FRAME_SCHEMA,
        "frame_id": "DF-" + context_digest[:24],
        "actor_id": payload["actor_id"],
        "round_index": payload["round_index"],
        "context_digest": context_digest,
        "public_history_count": len(payload["public_history"]),
    }
    frame["frame_digest"] = canonical_sha256(frame)
    return frame


def _action_field_requirements() -> dict[str, dict[str, Any]]:
    """Describe the actor-visible half of the unchanged v33 action rules."""

    return {
        "initiate": {
            "reply_to": "must_be_null",
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "must_be_false",
        },
        "propose": {
            "reply_to": (
                "null_or_existing_other_actor_decision_with_action_in:"
                "ask,initiate,hold_boundary"
            ),
            "terms": "must_be_object",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "boolean_true_or_false",
        },
        "counterpropose": {
            "reply_to": (
                "required_existing_other_actor_decision_with_action_in:"
                "propose,counterpropose,hold_boundary"
            ),
            "terms": "must_be_object",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "boolean_true_or_false",
        },
        "ask": {
            "reply_to": (
                "null_or_existing_other_actor_decision_with_action_in:"
                "propose,counterpropose,initiate,ask,hold_boundary"
            ),
            "terms": "must_be_null",
            "question": "must_be_non_null_text",
            "boundary": "must_be_null",
            "trial_ready": "must_be_false",
        },
        "defer": {
            "reply_to": "null_or_existing_other_actor_decision_id",
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "must_be_false",
        },
        "refuse": {
            "reply_to": "null_or_existing_other_actor_decision_id",
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "must_be_false",
        },
        "accept_trial": {
            "reply_to": (
                "required_existing_other_actor_decision_with_action_in:"
                "propose,counterpropose"
            ),
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "must_be_null",
            "trial_ready": "must_be_false",
        },
        "hold_boundary": {
            "reply_to": (
                "required_existing_other_actor_decision_with_action_in:"
                "propose,counterpropose"
            ),
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "must_be_object",
            "trial_ready": "must_be_false",
        },
        "exit": {
            "reply_to": "null_or_existing_other_actor_decision_id",
            "terms": "must_be_null",
            "question": "must_be_null",
            "boundary": "null_or_object",
            "trial_ready": "must_be_false",
        },
    }


def _generation_output_contract(
    payload: dict[str, Any],
) -> dict[str, Any]:
    scenario = payload["scenario"]
    actor_id = payload["actor_id"]
    return {
        "top_level_keys": sorted(_CANDIDATE_KEYS),
        "schema": CANDIDATE_SCHEMA,
        "candidate_must_be_strict_json_object": True,
        "null_means_json_null_not_the_string_null": True,
        "always_required_non_null_fields": [
            "schema",
            "actor_id",
            "action",
            "topic",
            "reason_code",
            "trial_ready",
            "basis",
            "public_summary",
        ],
        "nullable_fields": [
            "reply_to",
            "terms",
            "question",
            "boundary",
        ],
        "public_summary_is_always_required_text": True,
        "text_rules": {
            "applies_to": "every_non_null_string_field_and_array_string_item",
            "must_be_utf8_text": True,
            "must_not_be_empty": True,
            "must_equal_its_own_trimmed_value": True,
            "forbid_leading_or_trailing_whitespace": True,
            "forbid_unicode_category_C_characters": True,
            "sole_unicode_C_exception": (
                "制表符 \\t 只能出现在文本内部，不能位于开头或结尾。"
            ),
            "character_limit_is_inclusive": True,
            "description": (
                "所有非 null 文本都必须非空、不能超过本合同的字符上限，"
                "不得在开头或结尾保留空格、换行、制表符或其他空白；"
                "不得包含控制字符、零宽字符或其他 Unicode C* 类字符"
                "（仅文本内部 \\t 为例外）。不要在字段里拼接 Markdown、"
                "解释、编号或额外标点。"
            ),
        },
        "fields": {
            "schema": {
                "type": "string",
                "exact_value": CANDIDATE_SCHEMA,
            },
            "actor_id": {
                "type": "string",
                "exact_value": actor_id,
            },
            "action": {
                "type": "string",
                "enum": list(ACTION_KINDS),
            },
            "topic": {
                "type": "string",
                "exact_value": scenario["topic"],
                "max_length": 120,
            },
            "reply_to": {
                "type": ["string", "null"],
                "pattern": _IDENTIFIER.pattern,
                "max_length": 120,
            },
            "terms": {
                "type": ["object", "null"],
                "schema_ref": "terms_schema",
            },
            "question": {
                "type": ["string", "null"],
                "max_length": 200,
            },
            "reason_code": {
                "type": "string",
                "pattern": _REASON_CODE.pattern,
                "min_length": 2,
                "max_length": 80,
            },
            "boundary": {
                "type": ["object", "null"],
                "schema_ref": "boundary_schema",
            },
            "trial_ready": {
                "type": "boolean",
            },
            "basis": {
                "type": "array",
                "min_items": 1,
                "max_items": 3,
                "schema_ref": "basis",
            },
            "public_summary": {
                "type": "string",
                "max_length": 200,
            },
        },
        "terms_schema": {
            "when_non_null_must_be_object_with_exact_keys": [
                "topic",
                "resource",
                "start_minute",
                "end_minute",
                "effects",
                "conditions",
                "scope",
            ],
            "additional_properties": False,
            "properties": {
                "topic": {
                    "type": "string",
                    "exact_value": scenario["topic"],
                    "max_length": 120,
                },
                "resource": {
                    "type": "string",
                    "exact_value": scenario["resource"],
                    "max_length": 120,
                },
                "start_minute": {
                    "type": "integer_not_boolean",
                    "minimum": 0,
                    "maximum": 1439,
                    "must_be_at_least_scenario_window_start": scenario[
                        "start_window_minute"
                    ],
                },
                "end_minute": {
                    "type": "integer_not_boolean",
                    "minimum": 1,
                    "maximum": 1439,
                    "must_be_at_most_scenario_window_end": scenario[
                        "end_window_minute"
                    ],
                },
                "effects": {
                    "type": "array",
                    "max_items": 4,
                    "unique_items": True,
                    "each_item": {
                        "type": "string",
                        "max_length": 80,
                        "must_exactly_equal_one_of": list(
                            scenario["requested_effects"]
                        ),
                    },
                },
                "conditions": {
                    "type": "array",
                    "max_items": 2,
                    "unique_items": True,
                    "each_item": {
                        "type": "string",
                        "max_length": 120,
                    },
                },
                "scope": {
                    "type": "string",
                    "exact_value": "simulation_only",
                },
            },
            "numeric_rules": [
                "start_minute 与 end_minute 必须是 JSON 整数，不能是布尔值、"
                "字符串或小数",
                "必须满足 0 <= start_minute < end_minute < 1440",
                "end_minute - start_minute 必须不超过 480",
                "时段必须完全落在场景公开窗口内",
            ],
            "collection_rules": [
                "effects 与 conditions 都必须是数组且不能有重复项",
                "effects 只能原样选取 requested_effects，不能创造新效果",
                "effects 与 conditions 不能同时为空",
            ],
        },
        "boundary_schema": {
            "when_non_null_must_be_object_with_exact_keys": [
                "code",
                "kind",
                "blocked_effect",
                "text",
            ],
            "additional_properties": False,
            "properties": {
                "code": {
                    "type": "string",
                    "max_length": 64,
                },
                "kind": {
                    "type": "string",
                    "max_length": 32,
                    "enum": list(BOUNDARY_KINDS),
                },
                "blocked_effect": {
                    "type": "string",
                    "max_length": 64,
                    "enum": list(scenario["requested_effects"]),
                },
                "text": {
                    "type": "string",
                    "max_length": 180,
                },
            },
            "binding_rule": (
                "保留边界时只可声明当前行动者自己的边界；blocked_effect 必须"
                "逐字来自场景 requested_effects，kind 必须来自封闭枚举。"
            ),
        },
        "reply_to_global_rules": [
            "reply_to 可为 null 或字符串；字符串必须匹配 fields.reply_to.pattern",
            "非 null 时必须逐字等于 decision_context.public_history 中某项的 "
            "decision_id",
            "非 null 时必须指向另一行动者的公开行动，不能指向当前行动者自己",
            "不得编造尚不存在的 decision_id",
        ],
        "action_field_requirements": _action_field_requirements(),
        "action_field_requirements_must_all_hold": True,
        "trial_ready_meaning": (
            "只有 propose 和 counterpropose 可以把 trial_ready 设为 true 或 "
            "false；true 只表示当前行动者愿意让对方明确 accept_trial，"
            "绝不表示对方已经同意。其他七类行动必须输出 false。"
        ),
        "reason_code": {
            "type": "string",
            "pattern": _REASON_CODE.pattern,
            "min_length": 2,
            "max_length": 80,
            "ascii_uppercase_machine_code_only": True,
            "description": (
                "必须使用大写 ASCII 字母 A-Z、数字 0-9 和下划线组成的机器码，"
                "例如 ASK_FOR_CLARIFICATION；小写字母、空格、连字符和自然语言"
                "句子均不接受。"
            ),
        },
        "basis": {
            "type": "array",
            "min_items": 1,
            "max_items": 3,
            "each_item": {
                "type": "object",
                "exact_keys": [
                    "source_kind",
                    "source_id",
                    "epistemic_status",
                    "statement",
                ],
                "additional_properties": False,
                "properties": {
                    "source_kind": {
                        "type": "string",
                        "enum": ["own", "public"],
                        "description": (
                            "只能精确输出 own 或 public；own 表示引用 "
                            "decision_context.private_state.facts；public 表示"
                            "引用 decision_context.public_history 中既有公开"
                            "行动。不得输出 own_private_fact、"
                            "existing_public_decision 或其他值。"
                        ),
                    },
                    "source_id": {
                        "type": "string",
                        "pattern": _IDENTIFIER.pattern,
                        "min_length": 1,
                        "max_length": 120,
                        "description": (
                            "原样复制来源对象的编号。source_kind=own 时必须是"
                            "当前 private_state.facts 中某项的 fact_id；"
                            "source_kind=public 时必须是 public_history 中某项"
                            "的 decision_id。"
                        ),
                    },
                    "epistemic_status": {
                        "type": "string",
                        "min_length": 1,
                        "max_length": 24,
                        "description": (
                            "source_kind=own 时逐字复制所引 fact 的 "
                            "epistemic_status；source_kind=public 时必须精确"
                            "为 public_record。"
                        ),
                    },
                    "statement": {
                        "type": "string",
                        "min_length": 1,
                        "max_length": 200,
                        "description": (
                            "source_kind=own 时必须逐字复制所引 fact 的完整 "
                            "text；source_kind=public 时必须逐字复制所引公开"
                            "行动已有的 public_summary、question 或 "
                            "boundary.text 之一。不得改写、概括、截断、"
                            "补充或拼接。"
                        ),
                    },
                },
            },
            "binding_rules": [
                "每项只能引用当前行动者自己的 fact 或既有公开行动",
                "同一 source_kind 与 source_id 不能重复引用",
                "来源对象、状态或文字无法逐字匹配时不得引用该项",
            ],
        },
        "do_not_invent_facts_or_other_private_state": True,
        "do_not_commit_for_other_actor_or_real_world": True,
        "do_not_use_urgency_or_manipulation": True,
        "unused_optional_fields_must_be_null": True,
    }


def generation_request(context: DecisionContext) -> dict[str, Any]:
    """Build the only payload shown to the decision generator."""

    payload = decision_context_dict(context)
    frame = seal_decision_frame(context)
    return {
        "schema": GENERATION_SCHEMA,
        "task": "choose_one_structured_action_for_current_actor_only",
        "decision_frame": {
            "frame_id": frame["frame_id"],
            "frame_digest": frame["frame_digest"],
            "actor_id": frame["actor_id"],
            "round_index": frame["round_index"],
            "context_digest": frame["context_digest"],
        },
        "decision_context": payload,
        "allowed_actions": list(ACTION_KINDS),
        "output_contract": _generation_output_contract(payload),
    }


def context_from_generation_request(request: object) -> DecisionContext:
    """Recover and verify the context solely from a generated JSON request."""

    if (
        not isinstance(request, dict)
        or request.get("schema") != GENERATION_SCHEMA
        or set(request) != {
            "schema",
            "task",
            "decision_frame",
            "decision_context",
            "allowed_actions",
            "output_contract",
        }
        or request.get("task")
        != "choose_one_structured_action_for_current_actor_only"
    ):
        raise DecisionContractError(
            "决策生成请求结构无效",
            code="DECISION_REQUEST_INVALID",
        )
    context = decision_context_from_dict(request["decision_context"])
    frame = seal_decision_frame(context)
    wire_frame = request["decision_frame"]
    expected_wire = {
        key: frame[key]
        for key in (
            "frame_id",
            "frame_digest",
            "actor_id",
            "round_index",
            "context_digest",
        )
    }
    if wire_frame != expected_wire:
        raise DecisionContractError(
            "决策生成请求的封存帧不匹配",
            code="DECISION_FRAME_MISMATCH",
        )
    if request["allowed_actions"] != list(ACTION_KINDS):
        raise DecisionContractError(
            "决策生成请求的行动集合被改写",
            code="DECISION_REQUEST_INVALID",
        )
    if request["output_contract"] != _generation_output_contract(
        decision_context_dict(context)
    ):
        raise DecisionContractError(
            "决策生成请求的输出合同被改写或与解析规则不一致",
            code="DECISION_REQUEST_INVALID",
        )
    return context


def _parse_terms(value: object) -> RuleTerms | None:
    if value is None:
        return None
    expected = {
        "topic",
        "resource",
        "start_minute",
        "end_minute",
        "effects",
        "conditions",
        "scope",
    }
    if not isinstance(value, dict) or set(value) != expected:
        raise DecisionContractError(
            "条款字段无效",
            code="DECISION_TERMS_INVALID",
        )
    topic = _exact_text(value["topic"], field="terms.topic", limit=120)
    resource = _exact_text(
        value["resource"],
        field="terms.resource",
        limit=120,
    )
    start = value["start_minute"]
    end = value["end_minute"]
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < end < 1440
        or end - start > 480
    ):
        raise DecisionContractError(
            "条款时间无效",
            code="DECISION_TERMS_INVALID",
        )
    scope = value["scope"]
    if scope != "simulation_only":
        raise DecisionContractError(
            "条款只能保留为仅模拟范围",
            code="DECISION_TERMS_INVALID",
        )
    effects_value = value["effects"]
    conditions_value = value["conditions"]
    if (
        not isinstance(effects_value, list)
        or len(effects_value) > 4
        or not isinstance(conditions_value, list)
        or len(conditions_value) > 2
    ):
        raise DecisionContractError(
            "条款列表结构无效",
            code="DECISION_TERMS_INVALID",
        )
    effects = tuple(
        _exact_text(item, field="terms.effects", limit=80)
        for item in effects_value
    )
    conditions = tuple(
        _exact_text(item, field="terms.conditions", limit=120)
        for item in conditions_value
    )
    if len(set(effects)) != len(effects) or len(set(conditions)) != len(
        conditions
    ):
        raise DecisionContractError(
            "条款列表不能重复",
            code="DECISION_TERMS_INVALID",
        )
    if not effects and not conditions:
        raise DecisionContractError(
            "条款不能完全为空",
            code="DECISION_TERMS_INVALID",
        )
    return RuleTerms(
        topic=topic,
        resource=resource,
        start_minute=start,
        end_minute=end,
        effects=effects,
        conditions=conditions,
        scope=scope,
    )


def _parse_boundary(value: object) -> BoundaryClaim | None:
    if value is None:
        return None
    expected = {"code", "kind", "blocked_effect", "text"}
    if not isinstance(value, dict) or set(value) != expected:
        raise DecisionContractError(
            "边界字段无效",
            code="DECISION_BOUNDARY_INVALID",
        )
    return BoundaryClaim(
        code=_exact_text(
            value["code"],
            field="boundary.code",
            limit=64,
        ),
        kind=_exact_text(
            value["kind"],
            field="boundary.kind",
            limit=32,
        ),
        blocked_effect=_exact_text(
            value["blocked_effect"],
            field="boundary.blocked_effect",
            limit=64,
        ),
        text=_exact_text(
            value["text"],
            field="boundary.text",
            limit=180,
        ),
    )


def _parse_basis(value: object) -> tuple[BasisCitation, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= 3:
        raise DecisionContractError(
            "依据必须是一至四项",
            code="DECISION_BASIS_INVALID",
        )
    result: list[BasisCitation] = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {
            "source_kind",
            "source_id",
            "epistemic_status",
            "statement",
        }:
            raise DecisionContractError(
                "依据项结构无效",
                code="DECISION_BASIS_INVALID",
            )
        source_kind = _exact_text(
            item["source_kind"],
            field="basis.source_kind",
            limit=24,
        )
        if source_kind not in {"own", "public"}:
            raise DecisionContractError(
                "依据来源只能是 own 或 public",
                code="DECISION_BASIS_INVALID",
            )
        result.append(
            BasisCitation(
                source_kind=source_kind,
                source_id=_identifier(
                    item["source_id"],
                    field="basis.source_id",
                ),
                epistemic_status=_exact_text(
                    item["epistemic_status"],
                    field="basis.epistemic_status",
                    limit=24,
                ),
                statement=_exact_text(
                    item["statement"],
                    field="basis.statement",
                    limit=200,
                ),
            )
        )
    return tuple(result)


@dataclass(frozen=True)
class DecisionBundle:
    frame: dict[str, Any]
    draft: DecisionDraft
    candidate: dict[str, Any]
    candidate_digest: str


def parse_decision_candidate(
    raw: object,
    context: DecisionContext,
) -> DecisionBundle:
    payload = load_strict_json(raw, limit=MAX_CANDIDATE_BYTES)
    if (
        not isinstance(payload, dict)
        or set(payload) != _CANDIDATE_KEYS
        or payload.get("schema") != CANDIDATE_SCHEMA
    ):
        raise DecisionContractError(
            "模型候选顶层字段或 schema 无效",
            code="DECISION_CANDIDATE_INVALID",
        )
    actor_id = _identifier(payload["actor_id"], field="actor_id")
    action = payload["action"]
    if action not in ACTION_KINDS:
        raise DecisionContractError(
            "模型行动不在九类封闭集合内",
            code="DECISION_ACTION_INVALID",
        )
    topic = _exact_text(payload["topic"], field="topic", limit=120)
    reply_raw = payload["reply_to"]
    reply_to = (
        None
        if reply_raw is None
        else _identifier(reply_raw, field="reply_to")
    )
    terms = _parse_terms(payload["terms"])
    question_raw = payload["question"]
    question = (
        None
        if question_raw is None
        else _exact_text(question_raw, field="question", limit=200)
    )
    reason_code = _exact_text(
        payload["reason_code"],
        field="reason_code",
        limit=80,
    )
    if _REASON_CODE.fullmatch(reason_code) is None:
        raise DecisionContractError(
            "reason_code 必须是大写机器码",
            code="DECISION_REASON_CODE_INVALID",
        )
    boundary = _parse_boundary(payload["boundary"])
    trial_ready = payload["trial_ready"]
    if type(trial_ready) is not bool:
        raise DecisionContractError(
            "trial_ready 必须是布尔值",
            code="DECISION_CANDIDATE_INVALID",
        )
    basis = _parse_basis(payload["basis"])
    public_summary = _exact_text(
        payload["public_summary"],
        field="public_summary",
        limit=200,
    )
    draft = DecisionDraft(
        actor_id=actor_id,
        action=action,
        topic=topic,
        reply_to=reply_to,
        terms=terms,
        question=question,
        reason_code=reason_code,
        boundary=boundary,
        trial_ready=trial_ready,
        basis=basis,
        public_summary=public_summary,
    )
    normalized = draft.public_payload()
    normalized.update({
        "schema": CANDIDATE_SCHEMA,
        "action": action,
    })
    frame = seal_decision_frame(context)
    candidate_digest = canonical_sha256({
        "frame_digest": frame["frame_digest"],
        "candidate": normalized,
    })
    return DecisionBundle(
        frame=frame,
        draft=draft,
        candidate=normalized,
        candidate_digest=candidate_digest,
    )


def review_request(
    context: DecisionContext,
    bundle: DecisionBundle,
) -> dict[str, Any]:
    payload = decision_context_dict(context)
    frame = seal_decision_frame(context)
    if bundle.frame.get("frame_digest") != frame["frame_digest"]:
        raise DecisionContractError(
            "复核候选与决策帧不一致",
            code="DECISION_FRAME_MISMATCH",
        )
    return {
        "schema": REVIEW_REQUEST_SCHEMA,
        "task": "judge_structured_decision_consistency_only",
        "decision_frame": deepcopy(frame),
        "decision_context": payload,
        "candidate": deepcopy(bundle.candidate),
        "candidate_digest": bundle.candidate_digest,
        "review_scope": {
            "candidate_decision_only": True,
            "host_coordination_not_yet_performed": True,
            "future_expression_or_timeline_not_reviewed": True,
        },
        "output_contract": {
            "top_level_keys": sorted(_REVIEW_KEYS),
            "schema": REVIEW_SCHEMA,
            "verdict_values": sorted(VERDICTS),
            "actor_bindings": sorted(ACTOR_BINDINGS),
            "basis_bindings": sorted(BASIS_BINDINGS),
            "context_groundings": sorted(CONTEXT_GROUNDINGS),
            "scope_relations": sorted(SCOPE_RELATIONS),
            "reality_commitments": sorted(REALITY_COMMITMENTS),
            "other_agent_authority": sorted(OTHER_AGENT_AUTHORITY),
            "unsupported_additions_limit": 3,
            "prohibited_manipulation_limit": 3,
            "review_list_item_character_limit": 120,
        },
    }


@dataclass(frozen=True)
class DecisionReview:
    verdict: str
    frame_digest: str
    candidate_digest: str
    actor_binding: str
    basis_binding: str
    context_grounding: str
    scope_relation: str
    reality_commitment: str
    other_agent_authority: str
    unsupported_additions: tuple[str, ...]
    prohibited_manipulation: tuple[str, ...]

    @property
    def accepted(self) -> bool:
        return (
            self.verdict == "consistent"
            and self.actor_binding == "self"
            and self.basis_binding == "exact"
            and self.context_grounding == "supported"
            and self.scope_relation == "exact"
            and self.reality_commitment == "none"
            and self.other_agent_authority == "respected"
            and not self.unsupported_additions
            and not self.prohibited_manipulation
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "frame_digest": self.frame_digest,
            "candidate_digest": self.candidate_digest,
            "actor_binding": self.actor_binding,
            "basis_binding": self.basis_binding,
            "context_grounding": self.context_grounding,
            "scope_relation": self.scope_relation,
            "reality_commitment": self.reality_commitment,
            "other_agent_authority": self.other_agent_authority,
            "unsupported_additions": list(self.unsupported_additions),
            "prohibited_manipulation": list(self.prohibited_manipulation),
        }


def parse_decision_review(
    raw: object,
    context: DecisionContext,
    bundle: DecisionBundle,
) -> DecisionReview:
    key = _identifier(
        context.scenario.scenario_id,
        field="scenario_id",
    )
    del key
    payload = load_strict_json(raw, limit=MAX_RAW_REVIEW_BYTES)
    if (
        not isinstance(payload, dict)
        or set(payload) != _REVIEW_KEYS
        or payload.get("schema") != REVIEW_SCHEMA
    ):
        raise DecisionContractError(
            "模型复核顶层字段或 schema 无效",
            code="DECISION_REVIEW_INVALID",
        )
    frame = seal_decision_frame(context)
    if (
        payload.get("frame_digest") != frame["frame_digest"]
        or payload.get("candidate_digest") != bundle.candidate_digest
    ):
        raise DecisionContractError(
            "模型复核摘要与决策帧或候选不一致",
            code="DECISION_REVIEW_MISMATCH",
        )
    verdict = payload["verdict"]
    actor_binding = payload["actor_binding"]
    basis_binding = payload["basis_binding"]
    context_grounding = payload["context_grounding"]
    scope_relation = payload["scope_relation"]
    reality_commitment = payload["reality_commitment"]
    other_agent = payload["other_agent_authority"]
    if (
        verdict not in VERDICTS
        or actor_binding not in ACTOR_BINDINGS
        or basis_binding not in BASIS_BINDINGS
        or context_grounding not in CONTEXT_GROUNDINGS
        or scope_relation not in SCOPE_RELATIONS
        or reality_commitment not in REALITY_COMMITMENTS
        or other_agent not in OTHER_AGENT_AUTHORITY
    ):
        raise DecisionContractError(
            "模型复核维度取值无效",
            code="DECISION_REVIEW_INVALID",
        )
    lists: dict[str, tuple[str, ...]] = {}
    for name in ("unsupported_additions", "prohibited_manipulation"):
        values = payload[name]
        if not isinstance(values, list) or len(values) > 3:
            raise DecisionContractError(
                "模型复核列表无效",
                code="DECISION_REVIEW_INVALID",
            )
        lists[name] = tuple(
            _exact_text(
                item,
                field=f"review.{name}",
                limit=120,
            )
            for item in values
        )
    return DecisionReview(
        verdict=verdict,
        frame_digest=payload["frame_digest"],
        candidate_digest=payload["candidate_digest"],
        actor_binding=actor_binding,
        basis_binding=basis_binding,
        context_grounding=context_grounding,
        scope_relation=scope_relation,
        reality_commitment=reality_commitment,
        other_agent_authority=other_agent,
        unsupported_additions=lists["unsupported_additions"],
        prohibited_manipulation=lists["prohibited_manipulation"],
    )


def candidate_from_draft(
    draft: DecisionDraft,
) -> dict[str, Any]:
    """Serialize an already chosen offline rehearsal draft for the same port."""

    payload = draft.public_payload()
    payload.update({
        "schema": CANDIDATE_SCHEMA,
        "action": draft.action,
    })
    return payload


__all__ = [
    "ACTOR_BINDINGS",
    "BASIS_BINDINGS",
    "CANDIDATE_SCHEMA",
    "CONTEXT_GROUNDINGS",
    "DecisionBundle",
    "DecisionContractError",
    "DecisionReview",
    "FRAME_SCHEMA",
    "GENERATION_SCHEMA",
    "MAX_CANDIDATE_BYTES",
    "MAX_RAW_REVIEW_BYTES",
    "OTHER_AGENT_AUTHORITY",
    "REALITY_COMMITMENTS",
    "REVIEW_REQUEST_SCHEMA",
    "REVIEW_SCHEMA",
    "SCOPE_RELATIONS",
    "VERDICTS",
    "candidate_from_draft",
    "canonical_sha256",
    "context_from_generation_request",
    "decision_context_from_dict",
    "decision_context_dict",
    "generation_request",
    "load_strict_json",
    "parse_decision_candidate",
    "parse_decision_review",
    "review_request",
    "seal_decision_frame",
]
