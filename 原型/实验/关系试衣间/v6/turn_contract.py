"""Unified v38 claims plus structured negotiation turn contract for v6."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V4_ROOT = HERE.parent / "v4"
V38_ROOT = HERE.parent.parent / "开源分身" / "v38"
for path in (V4_ROOT, V38_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from protocol import (  # noqa: E402
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    ProtocolViolation,
    RuleTerms,
)
import v38_protocol as _v38_protocol  # noqa: E402
from model_rules import ModelValidationError  # noqa: E402


SCHEMA_ID = "dorm-agent-negotiation-turn-v6"
GENERATION_PROMPT = (
    "你是大学宿舍协商实验中的个人 Agent。输入是公开事件、公开轨迹、本人已确认证据"
    "和本人明确允许本轮模拟使用的补充。不要读取或推断对方的私人资料。"
    "\n\n只输出一个 JSON 对象，顶层恰有 claims、follow_up、turn。"
    "\n1. claims 与 follow_up 必须严格遵守本机随后调用的 v38 类型化声明合同；"
    "个人事实使用 quote，有限推断使用 inference_text，通用建议使用 general_norm_text"
    "或 proposal，资料不足使用 unknown_text，不能直接决定的现实动作使用"
    "conditional_undecided。不得输出现实承诺。"
    "\n2. turn 恰有 topic、kind、stance、reply_to、ready_for_rules、terms。"
    "topic 必须是公开轨迹中的主题；kind 是 concern/preference/boundary/"
    "clarification/question/response/proposal/condition/unknown 之一；stance 是"
    "inform/support/concern/oppose/uncertain/ask 之一。"
    "\n3. reply_to 为空，或指向当前事件中另一人的已有 expression_id。"
    "ready_for_rules 是布尔值，只表示是否愿意根据当前公开内容继续起草，"
    "不代表本人已经作出真实决定。"
    "\n4. kind 为 proposal 时，claims 必须同时含一个通过 v38 校验的 proposal，"
    "并且 terms 恰有 title、trigger、action、exception、scope。terms 只描述可用于"
    "本轮模拟的草案，scope 必须明确仅用于本轮模拟且不自动成为现实承诺。"
    "其他 kind 的 terms 必须为 null。"
    "\n5. 出现 unknown_text、conditional_undecided 或非空 follow_up 时，kind 必须是"
    "question、stance 必须是 ask、ready_for_rules 必须是 false。没有这类缺口时，"
    "不能伪装成 question。"
    "\n6. 只要输入含本人授权的本轮补充，只能在 claims 中通过对应 evidence id 引用；"
    "不能把临时补充改写成长期画像。"
    "\n只输出 JSON，不输出 Markdown、解释或额外字段；本提示不授权调用外部模型。"
)


@dataclass(frozen=True)
class ValidatedTurn:
    raw: dict[str, object]
    view: dict[str, object]
    draft: ExpressionDraft
    claim_types: tuple[str, ...]
    source_refs: tuple[str, ...]
    conditions: tuple[str, ...]
    summary: str


def _exact_keys(value: object, expected: set[str], message: str) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        raise ProtocolViolation(message)
    return value


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProtocolViolation(f"协商 turn.{field} 必须是非空字符串")
    return value.strip()


def _terms(value: object) -> RuleTerms | None:
    if value is None:
        return None
    row = _exact_keys(
        value,
        {"title", "trigger", "action", "exception", "scope"},
        "协商 terms 字段必须完整且不能增加未知字段",
    )
    fields = {
        key: _required_text(row[key], f"terms.{key}")
        for key in ("title", "trigger", "action", "scope")
    }
    exception = row["exception"]
    if not isinstance(exception, str):
        raise ProtocolViolation("协商 terms.exception 必须是字符串")
    return RuleTerms(
        title=fields["title"],
        trigger=fields["trigger"],
        action=fields["action"],
        exception=exception.strip(),
        scope=fields["scope"],
    )


def _render_summary(view: dict[str, object]) -> str:
    parts: list[str] = []
    for segment in view["segments"]:
        text = str(segment["text"]).strip()
        uncertainty = str(segment.get("uncertainty", "")).strip()
        if text:
            parts.append(text)
        if uncertainty and uncertainty not in text:
            parts.append(uncertainty)
    follow_up = view.get("follow_up")
    if isinstance(follow_up, str) and follow_up.strip():
        parts.append(follow_up.strip())
    return " ".join(parts).strip()


def validate_turn(
    raw: object,
    typed_context: dict[str, object],
) -> ValidatedTurn:
    envelope = _exact_keys(
        raw,
        {"claims", "follow_up", "turn"},
        "协商候选顶层必须恰有 claims、follow_up、turn",
    )
    typed_candidate = {
        "claims": envelope["claims"],
        "follow_up": envelope["follow_up"],
    }
    view = _v38_protocol.review_candidate(typed_candidate, typed_context)

    turn = _exact_keys(
        envelope["turn"],
        {
            "topic",
            "kind",
            "stance",
            "reply_to",
            "ready_for_rules",
            "terms",
        },
        "协商 turn 字段必须完整且不能增加未知字段",
    )
    topic = _required_text(turn["topic"], "topic")
    try:
        kind = ExpressionKind(turn["kind"])
        stance = ExpressionStance(turn["stance"])
    except (TypeError, ValueError) as exc:
        raise ProtocolViolation("协商 turn.kind 或 stance 不在协议枚举中") from exc
    reply_to = turn["reply_to"]
    if not isinstance(reply_to, str):
        raise ProtocolViolation("协商 turn.reply_to 必须是字符串")
    ready = turn["ready_for_rules"]
    if not isinstance(ready, bool):
        raise ProtocolViolation("协商 turn.ready_for_rules 必须是布尔值")
    terms = _terms(turn["terms"])

    claims = typed_candidate["claims"]
    if not isinstance(claims, list):
        raise ProtocolViolation("类型化 claims 必须是列表")
    claim_types = tuple(
        str(claim["type"])
        for claim in claims
        if isinstance(claim, dict) and isinstance(claim.get("type"), str)
    )
    has_gap = (
        typed_candidate["follow_up"] is not None
        or "unknown_text" in claim_types
        or "conditional_undecided" in claim_types
    )
    if has_gap:
        if kind is not ExpressionKind.QUESTION or stance is not ExpressionStance.ASK:
            raise ProtocolViolation("含未知或追问的候选必须映射为 ask 公开追问")
        if ready:
            raise ProtocolViolation("含未知或追问的候选不能标记可起草")
        if terms is not None:
            raise ProtocolViolation("未知或追问候选不能夹带规则条款")
    elif kind is ExpressionKind.QUESTION:
        raise ProtocolViolation("没有类型化缺口时不能伪装成公开追问")

    proposal_claims = "proposal" in claim_types
    if kind is ExpressionKind.PROPOSAL:
        if not proposal_claims or terms is None:
            raise ProtocolViolation("proposal 回合必须同时含类型化 proposal 和结构化条款")
    else:
        if proposal_claims:
            raise ProtocolViolation("类型化 proposal 只能出现在 proposal 回合")
        if terms is not None:
            raise ProtocolViolation("非 proposal 回合不能携带结构化条款")
    if terms is not None:
        if "模拟" not in terms.scope or "不" not in terms.scope or "承诺" not in terms.scope:
            raise ProtocolViolation("结构化条款必须仅限模拟且不自动成为现实承诺")

    evidence_by_id = {
        row["id"]: row
        for row in typed_context["evidence"]
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    source_refs: list[str] = []
    for segment in view["segments"]:
        for evidence_id in segment.get("evidence_ids", []):
            if evidence_id in evidence_by_id and evidence_id not in source_refs:
                source_refs.append(evidence_id)
    condition_refs: list[str] = []
    for claim in claims:
        if claim.get("type") == "quote":
            if claim.get("field") == "condition":
                condition_refs.append(claim["evidence_id"])
            continue
        condition_refs.extend(claim.get("evidence_ids", []))
    conditions: list[str] = []
    for evidence_id in dict.fromkeys(condition_refs):
        if evidence_id not in evidence_by_id:
            continue
        condition = str(evidence_by_id[evidence_id].get("condition", "")).strip()
        if condition and condition not in conditions:
            conditions.append(condition)
    summary = _render_summary(view)
    if not summary:
        raise ProtocolViolation("类型化回答没有可公开渲染内容")
    draft = ExpressionDraft(
        topic=topic,
        kind=kind,
        stance=stance,
        summary=summary,
        reply_to=reply_to,
        conditions=tuple(conditions),
        proposal=terms,
        source_refs=tuple(source_refs),
        ready_for_rules=ready,
    )
    return ValidatedTurn(
        raw=deepcopy(envelope),
        view=view,
        draft=draft,
        claim_types=claim_types,
        source_refs=tuple(source_refs),
        conditions=tuple(conditions),
        summary=summary,
    )


__all__ = [
    "GENERATION_PROMPT",
    "ModelValidationError",
    "SCHEMA_ID",
    "ValidatedTurn",
    "validate_turn",
]
