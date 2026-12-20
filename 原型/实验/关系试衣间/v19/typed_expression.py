"""Sealed v38 typed-expression adapter for mechanism-fixed v19 actions.

The v19 mechanism owns the action decision.  This module gives the actor's
typed personal core a narrow expression task: render that already-fixed public
intent as an inference grounded only in the actor's own confirmed profile
evidence.  The existing v38 validator reviews the candidate before its
rendered text can be attached to an action contract.

This is an offline deterministic adapter, not a language model.  It proves the
trust boundary and provenance chain; v38 ``review_candidate`` is a structural,
source and safety validator, not an independent semantic LLM judge.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V38_ROOT = HERE.parent.parent / "开源分身" / "v38"
if str(V38_ROOT) not in sys.path:
    sys.path.insert(0, str(V38_ROOT))

import v38_protocol  # noqa: E402
import v38_typed  # noqa: E402
from model_rules import ModelValidationError  # noqa: E402


SCHEMA = "relationship-fitting-room-typed-expression-v1"
PROVIDER = "offline_v38_typed_personal_core"
VALIDATOR = "v38_protocol.review_candidate"
RENDERER = "v38_typed.render_candidate"
FIXED_UNCERTAINTY = "这是本次宿舍模拟中的有限行动表达，不是新的现实决定。"


class TypedExpressionError(ValueError):
    """Raised when expression output cannot remain bound to a fixed action."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _canonical(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _question_for(decision: dict[str, Any]) -> str:
    return (
        "大学宿舍合成模拟中，行动机制已经固定行动类型"
        f"“{decision['action_type']}”和资源“{decision['resource']}”。"
        "需要表达并保持不变的公开意图是："
        f"{decision['public_intent']}"
    )


def actor_evidence_rows(profile: dict[str, Any]) -> tuple[dict[str, str], ...]:
    """Map one synthetic owner's profile into displayed v38 evidence rows."""

    if not isinstance(profile, dict) or not isinstance(profile.get("id"), str):
        raise TypedExpressionError("合成画像无效", code="PROFILE_INVALID")
    rows: list[dict[str, str]] = []
    for collection in ("confirmed", "boundaries"):
        items = profile.get(collection)
        if not isinstance(items, list):
            raise TypedExpressionError("合成画像缺少确认资料", code="PROFILE_INVALID")
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not item["id"].strip()
                or not isinstance(item.get("text"), str)
                or not item["text"].strip()
            ):
                raise TypedExpressionError("合成确认资料格式无效", code="PROFILE_INVALID")
            rows.append(
                {
                    "id": item["id"],
                    "content": item["text"],
                    "condition": "",
                    "status": "用户确认",
                }
            )
    ids = [row["id"] for row in rows]
    if not rows or len(ids) != len(set(ids)):
        raise TypedExpressionError("合成确认资料编号无效", code="PROFILE_INVALID")
    return tuple(rows)


@dataclass(frozen=True)
class SealedExpressionContext:
    """Owner-scoped context constructed by the host, never by the provider."""

    actor_id: str
    action_type: str
    resource: str
    fixed_public_intent: str
    question: str
    evidence: tuple[dict[str, str], ...]

    @property
    def context_evidence_ids(self) -> tuple[str, ...]:
        return tuple(row["id"] for row in self.evidence)

    def as_v38_context(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "evidence": deepcopy(list(self.evidence)),
            "facts": [],
            "common_baselines": [],
        }


def seal_context(
    profile: dict[str, Any],
    *,
    actor_id: str,
    decision: dict[str, Any],
    preferred_evidence_ids: list[str],
) -> SealedExpressionContext:
    """Build the only context that one actor's typed provider may receive."""

    if decision.get("actor_id") != actor_id or profile.get("id") != actor_id:
        raise TypedExpressionError("表达上下文不属于行动者", code="ACTOR_MISMATCH")
    for key in ("action_type", "resource", "public_intent"):
        if not isinstance(decision.get(key), str) or not decision[key].strip():
            raise TypedExpressionError(
                f"固定决策缺少 {key}",
                code="DECISION_INVALID",
            )
    rows = actor_evidence_rows(profile)
    by_id = {row["id"]: row for row in rows}
    ordered: list[str] = []
    for evidence_id in preferred_evidence_ids:
        if evidence_id in by_id and evidence_id not in ordered:
            ordered.append(evidence_id)
    if not ordered:
        raise TypedExpressionError(
            "行动没有可显示给该行动者的本人确认依据",
            code="EXPRESSION_EVIDENCE_REQUIRED",
        )
    selected = tuple(deepcopy(by_id[item]) for item in ordered[:3])
    return SealedExpressionContext(
        actor_id=actor_id,
        action_type=decision["action_type"],
        resource=decision["resource"],
        fixed_public_intent=decision["public_intent"],
        question=_question_for(decision),
        evidence=selected,
    )


class OfflineTypedExpressionProvider:
    """Deterministic provider that can relay, but never add to, fixed intent."""

    provider_id = PROVIDER

    def generate(
        self,
        context: SealedExpressionContext,
        decision: dict[str, Any],
    ) -> dict[str, Any]:
        if decision.get("public_intent") != context.fixed_public_intent:
            raise TypedExpressionError(
                "提供器看到的固定意图发生变化",
                code="DECISION_CONTEXT_MISMATCH",
            )
        return {
            "claims": [
                {
                    "type": "inference_text",
                    "text": context.fixed_public_intent,
                    "status": "inference",
                    "evidence_ids": list(context.context_evidence_ids),
                    "principle_ids": [],
                    "uncertainty": FIXED_UNCERTAINTY,
                }
            ],
            "follow_up": None,
        }


@dataclass(frozen=True)
class TypedExpressionResult:
    rendered_text: str
    candidate: dict[str, Any]
    review: dict[str, Any]
    decision_digest: str
    context_digest: str
    validation_digest: str
    context_evidence_ids: tuple[str, ...]
    source_evidence_ids: tuple[str, ...]

    def as_contract_metadata(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "provider": PROVIDER,
            "validator": VALIDATOR,
            "renderer": RENDERER,
            "validated": True,
            "decision_digest": self.decision_digest,
            "context_digest": self.context_digest,
            "validation_digest": self.validation_digest,
            "context_evidence_ids": list(self.context_evidence_ids),
            "source_evidence_ids": list(self.source_evidence_ids),
            "claims": deepcopy(self.candidate["claims"]),
            "segments": deepcopy(self.review["segments"]),
            "follow_up": self.review["follow_up"],
            "rendered_text": self.rendered_text,
        }


def _assert_bound_to_fixed_intent(
    candidate: dict[str, Any],
    context: SealedExpressionContext,
) -> None:
    if not isinstance(candidate, dict) or set(candidate) != {"claims", "follow_up"}:
        raise TypedExpressionError(
            "类型化候选顶层结构无效",
            code="EXPRESSION_SHAPE_INVALID",
        )
    if candidate.get("follow_up") is not None:
        raise TypedExpressionError(
            "机制行动表达不能伪装成未知或追问",
            code="EXPRESSION_REWRITES_INTENT",
        )
    claims = candidate.get("claims")
    if not isinstance(claims, list) or len(claims) != 1:
        raise TypedExpressionError(
            "机制行动表达只能包含一个受控推断声明",
            code="EXPRESSION_REWRITES_INTENT",
        )
    claim = claims[0]
    expected_keys = {
        "type",
        "text",
        "status",
        "evidence_ids",
        "principle_ids",
        "uncertainty",
    }
    if not isinstance(claim, dict) or set(claim) != expected_keys:
        raise TypedExpressionError(
            "表达声明结构无效",
            code="EXPRESSION_SHAPE_INVALID",
        )
    if (
        claim.get("type") != "inference_text"
        or claim.get("status") != "inference"
        or claim.get("text") != context.fixed_public_intent
        or claim.get("uncertainty") != FIXED_UNCERTAINTY
        or claim.get("principle_ids") != []
    ):
        raise TypedExpressionError(
            "表达候选改写了机制已经固定的行动意图或认识状态",
            code="EXPRESSION_REWRITES_INTENT",
        )
    evidence_ids = claim.get("evidence_ids")
    allowed = set(context.context_evidence_ids)
    if (
        not isinstance(evidence_ids, list)
        or not evidence_ids
        or len(evidence_ids) != len(set(evidence_ids))
        or any(item not in allowed for item in evidence_ids)
    ):
        raise TypedExpressionError(
            "表达候选引用了行动者本次未获准展示的依据",
            code="EXPRESSION_SOURCE_INVALID",
        )


def validate_typed_expression(
    candidate: object,
    context: SealedExpressionContext,
    decision: dict[str, Any],
) -> TypedExpressionResult:
    """Run the real v38 review, then enforce the mechanism/expression binding."""

    v38_context = context.as_v38_context()
    reviewed = v38_protocol.review_candidate(candidate, v38_context)
    rendered = v38_typed.render_candidate(candidate, v38_context)
    assert isinstance(candidate, dict)
    _assert_bound_to_fixed_intent(candidate, context)

    claim = candidate["claims"][0]
    expected_text = f"{context.fixed_public_intent} {FIXED_UNCERTAINTY}"
    expected_segment = {
        "text": context.fixed_public_intent,
        "status": "inference",
        "evidence_ids": list(claim["evidence_ids"]),
        "principle_ids": [],
        "uncertainty": FIXED_UNCERTAINTY,
    }
    if (
        rendered != expected_text
        or reviewed.get("follow_up") is not None
        or reviewed.get("segments") != [expected_segment]
    ):
        raise TypedExpressionError(
            "v38 渲染结果夹带了固定行动意图之外的公开文字",
            code="EXPRESSION_RENDER_INVALID",
        )

    decision_digest = _sha256(decision)
    context_digest = _sha256(v38_context)
    validation_digest = _sha256(
        {
            "schema": SCHEMA,
            "validator": VALIDATOR,
            "renderer": RENDERER,
            "decision_digest": decision_digest,
            "context_digest": context_digest,
            "claims": candidate["claims"],
            "segments": reviewed["segments"],
            "follow_up": reviewed["follow_up"],
            "rendered_text": rendered,
        }
    )
    return TypedExpressionResult(
        rendered_text=rendered,
        candidate=deepcopy(candidate),
        review=deepcopy(reviewed),
        decision_digest=decision_digest,
        context_digest=context_digest,
        validation_digest=validation_digest,
        context_evidence_ids=context.context_evidence_ids,
        source_evidence_ids=tuple(claim["evidence_ids"]),
    )


def revalidate_saved_expression(
    metadata: dict[str, Any],
    decision: dict[str, Any],
    *,
    profile: dict[str, Any],
    actor_id: str,
) -> TypedExpressionResult:
    """Rebuild the sealed context and re-run v38 for a persisted expression."""

    if not isinstance(metadata, dict) or metadata.get("schema") != SCHEMA:
        raise TypedExpressionError("已保存表达缺少 v19 协议", code="EXPRESSION_META_INVALID")
    if metadata.get("provider") != PROVIDER:
        raise TypedExpressionError("已保存表达提供器无效", code="EXPRESSION_META_INVALID")
    context_ids = metadata.get("context_evidence_ids")
    if not isinstance(context_ids, list) or not context_ids:
        raise TypedExpressionError("已保存表达缺少上下文依据", code="EXPRESSION_META_INVALID")
    context = seal_context(
        profile,
        actor_id=actor_id,
        decision=decision,
        preferred_evidence_ids=context_ids,
    )
    result = validate_typed_expression(
        {
            "claims": metadata.get("claims"),
            "follow_up": metadata.get("follow_up"),
        },
        context,
        decision,
    )
    if result.as_contract_metadata() != metadata:
        raise TypedExpressionError(
            "已保存表达摘要或渲染片段与重新复核结果不一致",
            code="EXPRESSION_META_INVALID",
        )
    return result


__all__ = [
    "FIXED_UNCERTAINTY",
    "OfflineTypedExpressionProvider",
    "PROVIDER",
    "RENDERER",
    "SCHEMA",
    "SealedExpressionContext",
    "TypedExpressionError",
    "TypedExpressionResult",
    "VALIDATOR",
    "ModelValidationError",
    "actor_evidence_rows",
    "revalidate_saved_expression",
    "seal_context",
    "validate_typed_expression",
]
