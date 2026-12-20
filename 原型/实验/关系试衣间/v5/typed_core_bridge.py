"""Bridge validated v38 typed answers into v4 structured negotiation turns."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Callable


HERE = Path(__file__).resolve().parent
V4_ROOT = HERE.parent / "v4"
V38_ROOT = HERE.parent.parent / "开源分身" / "v38"
for path in (V4_ROOT, V38_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from protocol import (  # noqa: E402
    DeliberationContext,
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    ProtocolViolation,
    RuleTerms,
)
from structured_agents import OfflineStructuredAgent  # noqa: E402
import v38_protocol as _v38_protocol  # noqa: E402
from model_rules import ModelValidationError  # noqa: E402


@dataclass(frozen=True)
class TypedEvidence:
    """One owner-scoped piece of evidence in the existing v38 row shape."""

    evidence_id: str
    content: str
    condition: str = ""
    status: str = "用户确认"

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (self.evidence_id, self.content, self.status)
        ):
            raise ValueError("类型化证据必须包含编号、内容和确认状态")

    def as_row(self) -> dict[str, str]:
        return {
            "id": self.evidence_id,
            "content": self.content,
            "condition": self.condition,
            "status": self.status,
        }


@dataclass(frozen=True)
class TypedTurnDirective:
    """Negotiation meaning chosen for one validated typed answer."""

    topic: str
    kind: ExpressionKind
    stance: ExpressionStance
    reply_to: str = ""
    proposal: RuleTerms | None = None
    ready_for_rules: bool = False


@dataclass(frozen=True)
class TypedTurn:
    """A v38 candidate plus the explicit structured frame for this turn."""

    candidate: object
    directive: TypedTurnDirective


TypedTurnProvider = Callable[
    [DeliberationContext, dict[str, object]],
    TypedTurn,
]


@dataclass(frozen=True)
class TypedCoreAgent:
    """Offline agent adapter that always validates narrative through v38."""

    owner_id: str
    positions_by_event: dict[str, tuple]
    provider: TypedTurnProvider
    evidence: tuple[TypedEvidence, ...]
    initiative: object | None = None
    offline_synthetic: bool = True
    trace: list[dict[str, object]] = field(default_factory=list)

    def respond(self, context):
        delegate = OfflineStructuredAgent(
            owner_id=self.owner_id,
            positions_by_event=self.positions_by_event,
            deliberator=lambda _: (_ for _ in ()).throw(
                ValueError("类型化核心初始回答不经过 deliberate")
            ),
            initiative=self.initiative,
        )
        return delegate.respond(context)

    def _typed_context(self, context: DeliberationContext) -> dict[str, object]:
        evidence_rows = [item.as_row() for item in self.evidence]
        existing = {item["id"] for item in evidence_rows}
        for supplement in context.own_authorized:
            if supplement.request_id in existing:
                continue
            evidence_rows.append(
                {
                    "id": supplement.request_id,
                    "content": supplement.answer,
                    "condition": "",
                    "status": "用户确认",
                }
            )
            existing.add(supplement.request_id)
        public_history = " ".join(
            f"{item.speaker_id}：{item.summary}" for item in context.transcript
        )
        question = (
            f"{context.event.title}。{context.event.description}"
            + (f" 当前公开讨论：{public_history}" if public_history else "")
        )
        return {
            "question": question,
            "evidence": evidence_rows,
            "facts": [],
            "common_baselines": [],
        }

    @staticmethod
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

    @staticmethod
    def _claim_types(candidate: object) -> set[str]:
        if not isinstance(candidate, dict):
            return set()
        claims = candidate.get("claims")
        if not isinstance(claims, list):
            return set()
        return {
            claim["type"]
            for claim in claims
            if isinstance(claim, dict) and isinstance(claim.get("type"), str)
        }

    def deliberate(self, context: DeliberationContext) -> ExpressionDraft:
        if context.owner_id != self.owner_id:
            raise ProtocolViolation("类型化核心收到了不属于自己的协商上下文")
        typed_context = self._typed_context(context)
        turn = self.provider(context, deepcopy(typed_context))
        if not isinstance(turn, TypedTurn) or not isinstance(
            turn.directive, TypedTurnDirective
        ):
            raise ProtocolViolation("类型化提供器必须返回 TypedTurn")

        view = _v38_protocol.review_candidate(turn.candidate, typed_context)
        claims = turn.candidate["claims"]
        claim_types = self._claim_types(turn.candidate)
        has_gap = (
            turn.candidate["follow_up"] is not None
            or "unknown_text" in claim_types
            or "conditional_undecided" in claim_types
        )
        directive = turn.directive
        if has_gap:
            if directive.ready_for_rules:
                raise ProtocolViolation("v38 类型化回答仍有未知或追问，不能标记可起草")
            if directive.kind is not ExpressionKind.QUESTION:
                raise ProtocolViolation("含未知或追问的类型化回答必须作为公开追问")
            if directive.stance is not ExpressionStance.ASK:
                raise ProtocolViolation("公开追问的立场必须是 ask")
        elif directive.kind is ExpressionKind.QUESTION:
            raise ProtocolViolation("没有类型化缺口时不能伪装成公开追问")

        proposal_claims = [claim for claim in claims if claim["type"] == "proposal"]
        if directive.kind is ExpressionKind.PROPOSAL and not proposal_claims:
            raise ProtocolViolation("结构化提议必须伴随通过 v38 校验的 proposal 声明")
        if proposal_claims and directive.kind is not ExpressionKind.PROPOSAL:
            raise ProtocolViolation("v38 proposal 声明只能映射为结构化提议")

        evidence_by_id = {
            row["id"]: row for row in typed_context["evidence"]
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
        summary = self._render_summary(view)
        if not summary:
            raise ProtocolViolation("v38 类型化回答没有可公开渲染内容")

        draft = ExpressionDraft(
            topic=directive.topic,
            kind=directive.kind,
            stance=directive.stance,
            summary=summary,
            reply_to=directive.reply_to,
            conditions=tuple(conditions),
            proposal=directive.proposal,
            source_refs=tuple(source_refs),
            ready_for_rules=directive.ready_for_rules,
        )
        self.trace.append(
            {
                "event_id": context.event.event_id,
                "turn_index": context.turn_index,
                "speaker_id": self.owner_id,
                "validated_candidate": deepcopy(turn.candidate),
                "rendered_statuses": [
                    {
                        "text": segment["text"],
                        "status": segment["status"],
                        "evidence_ids": list(segment.get("evidence_ids", [])),
                        "principle_ids": list(segment.get("principle_ids", [])),
                    }
                    for segment in view["segments"]
                ],
                "directive": {
                    "topic": directive.topic,
                    "kind": directive.kind.value,
                    "stance": directive.stance.value,
                    "reply_to": directive.reply_to,
                    "ready_for_rules": directive.ready_for_rules,
                },
                "expression_summary": summary,
                "source_refs": source_refs,
                "conditions": conditions,
            }
        )
        return draft


__all__ = [
    "ModelValidationError",
    "TypedCoreAgent",
    "TypedEvidence",
    "TypedTurn",
    "TypedTurnDirective",
]
