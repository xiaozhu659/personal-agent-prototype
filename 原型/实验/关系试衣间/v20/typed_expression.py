"""Sealed v38 typed-expression adapter for mechanism-fixed v20 actions.

The v20 mechanism owns the action decision.  This module gives the actor's
typed personal core a narrow expression task: render that already-fixed public
intent as an inference grounded only in the actor's own confirmed profile
evidence.  The existing v38 validator reviews the candidate before its
rendered text can be attached to an action contract.

The default provider is deterministic and offline.  v20 also defines a closed
port for an explicitly injected generative-model client, but the host builds
the request, accounts for every call, parses raw JSON with strict limits and
keeps the same exact-decision binding.  No client or saved key is loaded by
default.  v38 ``review_candidate`` is a structural, source and safety
validator, not an independent semantic LLM judge.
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


HERE = Path(__file__).resolve().parent
V38_ROOT = HERE.parent.parent / "开源分身" / "v38"
if str(V38_ROOT) not in sys.path:
    sys.path.insert(0, str(V38_ROOT))

import v38_protocol  # noqa: E402
import v38_typed  # noqa: E402
from model_rules import ModelValidationError  # noqa: E402


SCHEMA = "relationship-fitting-room-typed-expression-v2"
PROVIDER = "offline_v38_typed_personal_core"
MODEL_PORT_PROVIDER = "injected_generative_model_expression_port"
ALLOWED_PROVIDERS = {PROVIDER, MODEL_PORT_PROVIDER}
VALIDATOR = "v38_protocol.review_candidate"
RENDERER = "v38_typed.render_candidate"
FIXED_UNCERTAINTY = "这是本次宿舍模拟中的有限行动表达，不是新的现实决定。"
REQUEST_SCHEMA = "relationship-fitting-room-expression-request-v1"
MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")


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


def _digest_ok(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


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


def expression_request(
    context: SealedExpressionContext,
    decision: dict[str, Any],
) -> dict[str, Any]:
    """Build the only request an expression model is allowed to see.

    Private decision payloads and reasons are deliberately excluded.  The
    model sees the actor-scoped evidence and the already-fixed public intent,
    not the mechanism's internal scoring data.
    """

    if decision.get("actor_id") != context.actor_id:
        raise TypedExpressionError(
            "表达请求不属于当前行动者",
            code="ACTOR_MISMATCH",
        )
    if (
        decision.get("action_type") != context.action_type
        or decision.get("resource") != context.resource
        or decision.get("public_intent") != context.fixed_public_intent
    ):
        raise TypedExpressionError(
            "表达请求与固定行动不一致",
            code="DECISION_CONTEXT_MISMATCH",
        )
    return {
        "schema": REQUEST_SCHEMA,
        "task": "controlled_v38_inference_expression",
        "actor_id": context.actor_id,
        "fixed_decision": {
            "action_type": context.action_type,
            "resource": context.resource,
            "scope": decision.get("scope"),
            "commitment": decision.get("commitment"),
            "public_intent": context.fixed_public_intent,
        },
        "allowed_evidence": deepcopy(list(context.evidence)),
        "output_contract": {
            "top_level_keys": ["claims", "follow_up"],
            "claims_count": 1,
            "claim_type": "inference_text",
            "status": "inference",
            "text_must_equal": context.fixed_public_intent,
            "uncertainty_must_equal": FIXED_UNCERTAINTY,
            "evidence_ids_from_allowed_only": True,
            "principle_ids": [],
            "follow_up": None,
        },
    }


class OfflineTypedExpressionProvider:
    """Deterministic provider that can relay, but never add to, fixed intent."""

    provider_id = PROVIDER

    def __init__(self) -> None:
        self._generation_calls = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "generation_calls": getattr(self, "_generation_calls", 0),
            "external_model_calls": 0,
            "model_id": None,
        }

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
        self._generation_calls = getattr(self, "_generation_calls", 0) + 1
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
    provider_id: str
    provider_audit: dict[str, Any]
    decision_digest: str
    context_digest: str
    validation_digest: str
    context_evidence_ids: tuple[str, ...]
    source_evidence_ids: tuple[str, ...]

    def as_contract_metadata(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "provider": self.provider_id,
            "provider_audit": deepcopy(self.provider_audit),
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


def build_provider_audit(
    *,
    provider_id: str,
    before: dict[str, Any],
    after: dict[str, Any],
    candidate: object,
    context: SealedExpressionContext,
    decision: dict[str, Any],
) -> dict[str, Any]:
    """Account for exactly one expression generation without trusting output."""

    if provider_id not in ALLOWED_PROVIDERS:
        raise TypedExpressionError(
            "未知的类型化表达提供器",
            code="EXPRESSION_PROVIDER_INVALID",
        )
    snapshots: list[tuple[int, int]] = []
    for snapshot in (before, after):
        if not isinstance(snapshot, dict):
            raise TypedExpressionError(
                "表达提供器缺少调用统计",
                code="EXPRESSION_AUDIT_INVALID",
            )
        generation_calls = snapshot.get("generation_calls")
        external_calls = snapshot.get("external_model_calls")
        if (
            not isinstance(generation_calls, int)
            or isinstance(generation_calls, bool)
            or generation_calls < 0
            or not isinstance(external_calls, int)
            or isinstance(external_calls, bool)
            or external_calls < 0
        ):
            raise TypedExpressionError(
                "表达提供器调用统计无效",
                code="EXPRESSION_AUDIT_INVALID",
            )
        snapshots.append((generation_calls, external_calls))
    generation_delta = snapshots[1][0] - snapshots[0][0]
    external_delta = snapshots[1][1] - snapshots[0][1]
    expected_generation = 1 if provider_id == MODEL_PORT_PROVIDER else (0, 1)
    generation_ok = (
        generation_delta == expected_generation
        if provider_id == MODEL_PORT_PROVIDER
        else generation_delta in expected_generation
    )
    if not generation_ok or external_delta not in {0, 1}:
        raise TypedExpressionError(
            "一次表达生成必须且只能记作一次调用",
            code="EXPRESSION_AUDIT_INVALID",
        )
    if provider_id == PROVIDER and external_delta != 0:
        raise TypedExpressionError(
            "离线表达提供器不能报告外部模型调用",
            code="EXPRESSION_AUDIT_INVALID",
        )
    model_id = after.get("model_id")
    if provider_id == PROVIDER:
        if model_id is not None:
            raise TypedExpressionError(
                "离线表达提供器不应声明模型编号",
                code="EXPRESSION_AUDIT_INVALID",
            )
        kind = "offline_deterministic"
    else:
        if not isinstance(model_id, str) or not MODEL_ID_PATTERN.fullmatch(model_id):
            raise TypedExpressionError(
                "注入客户端缺少合法模型编号",
                code="EXPRESSION_AUDIT_INVALID",
            )
        kind = "injected_generative_client"
    request = expression_request(context, decision)
    return {
        "kind": kind,
        "model_id": model_id,
        "request_digest": _sha256(request),
        "response_digest": _sha256(candidate),
        # The engine invokes generate() exactly once on this path.  Provider
        # counters are checked for consistency; the host owns the emitted count.
        "generation_calls": 1,
        "external_model_calls": external_delta,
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


def validate_provider_audit(
    audit: object,
    *,
    provider_id: str,
    candidate: object,
    context: SealedExpressionContext,
    decision: dict[str, Any],
) -> None:
    """Validate the host-owned generation accounting record."""

    expected_keys = {
        "kind",
        "model_id",
        "request_digest",
        "response_digest",
        "generation_calls",
        "external_model_calls",
    }
    if not isinstance(audit, dict) or set(audit) != expected_keys:
        raise TypedExpressionError(
            "表达生成审计结构无效",
            code="EXPRESSION_AUDIT_INVALID",
        )
    if provider_id == PROVIDER:
        expected_kind = "offline_deterministic"
        model_ok = audit.get("model_id") is None
        external_ok = (
            type(audit.get("external_model_calls")) is int
            and audit.get("external_model_calls") == 0
        )
    elif provider_id == MODEL_PORT_PROVIDER:
        expected_kind = "injected_generative_client"
        model_id = audit.get("model_id")
        model_ok = isinstance(model_id, str) and MODEL_ID_PATTERN.fullmatch(model_id)
        external_ok = (
            type(audit.get("external_model_calls")) is int
            and audit.get("external_model_calls") in {0, 1}
        )
    else:
        raise TypedExpressionError(
            "未知的类型化表达提供器",
            code="EXPRESSION_PROVIDER_INVALID",
        )
    if (
        audit.get("kind") != expected_kind
        or not model_ok
        or not external_ok
        or type(audit.get("generation_calls")) is not int
        or audit.get("generation_calls") != 1
        or not _digest_ok(audit.get("request_digest"))
        or not _digest_ok(audit.get("response_digest"))
    ):
        raise TypedExpressionError(
            "表达生成审计字段无效",
            code="EXPRESSION_AUDIT_INVALID",
        )
    if audit["request_digest"] != _sha256(expression_request(context, decision)):
        raise TypedExpressionError(
            "模型请求上下文与密封行动不一致",
            code="EXPRESSION_AUDIT_INVALID",
        )
    if audit["response_digest"] != _sha256(candidate):
        raise TypedExpressionError(
            "模型原始候选摘要不一致",
            code="EXPRESSION_AUDIT_INVALID",
        )


def validate_typed_expression(
    candidate: object,
    context: SealedExpressionContext,
    decision: dict[str, Any],
    *,
    provider_id: str = PROVIDER,
    provider_audit: dict[str, Any] | None = None,
) -> TypedExpressionResult:
    """Run the real v38 review, then enforce the mechanism/expression binding."""

    if provider_audit is None:
        provider_audit = build_provider_audit(
            provider_id=provider_id,
            before={
                "generation_calls": 0,
                "external_model_calls": 0,
                "model_id": None,
            },
            after={
                "generation_calls": 1,
                "external_model_calls": 0,
                "model_id": None,
            },
            candidate=candidate,
            context=context,
            decision=decision,
        )
    validate_provider_audit(
        provider_audit,
        provider_id=provider_id,
        candidate=candidate,
        context=context,
        decision=decision,
    )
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
            "provider": provider_id,
            "provider_audit": provider_audit,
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
        provider_id=provider_id,
        provider_audit=deepcopy(provider_audit),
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
        raise TypedExpressionError("已保存表达缺少 v20 协议", code="EXPRESSION_META_INVALID")
    provider_id = metadata.get("provider")
    if provider_id not in ALLOWED_PROVIDERS:
        raise TypedExpressionError("已保存表达提供器无效", code="EXPRESSION_META_INVALID")
    provider_audit = metadata.get("provider_audit")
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
        provider_id=provider_id,
        provider_audit=provider_audit,
    )
    if result.as_contract_metadata() != metadata:
        raise TypedExpressionError(
            "已保存表达摘要或渲染片段与重新复核结果不一致",
            code="EXPRESSION_META_INVALID",
        )
    return result


__all__ = [
    "FIXED_UNCERTAINTY",
    "ALLOWED_PROVIDERS",
    "MODEL_PORT_PROVIDER",
    "OfflineTypedExpressionProvider",
    "PROVIDER",
    "REQUEST_SCHEMA",
    "RENDERER",
    "SCHEMA",
    "SealedExpressionContext",
    "TypedExpressionError",
    "TypedExpressionResult",
    "VALIDATOR",
    "ModelValidationError",
    "actor_evidence_rows",
    "build_provider_audit",
    "expression_request",
    "revalidate_saved_expression",
    "seal_context",
    "validate_provider_audit",
    "validate_typed_expression",
]
