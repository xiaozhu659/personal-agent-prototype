"""Agent adapter for one unified v6 typed-negotiation turn candidate."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Callable


HERE = Path(__file__).resolve().parent
V4_ROOT = HERE.parent / "v4"
for path in (HERE, V4_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from protocol import (  # noqa: E402
    DeliberationContext,
    ExpressionDraft,
    ProtocolViolation,
)
from structured_agents import OfflineStructuredAgent  # noqa: E402
from turn_contract import SCHEMA_ID, validate_turn  # noqa: E402


@dataclass(frozen=True)
class OwnerEvidence:
    evidence_id: str
    content: str
    condition: str = ""
    status: str = "用户确认"

    def as_row(self) -> dict[str, str]:
        return {
            "id": self.evidence_id,
            "content": self.content,
            "condition": self.condition,
            "status": self.status,
        }


UnifiedTurnProvider = Callable[
    [DeliberationContext, dict[str, object]],
    object,
]


@dataclass(frozen=True)
class UnifiedTurnAgent:
    owner_id: str
    positions_by_event: dict[str, tuple]
    provider: UnifiedTurnProvider
    evidence: tuple[OwnerEvidence, ...]
    initiative: object | None = None
    offline_synthetic: bool = True
    trace: list[dict[str, object]] = field(default_factory=list)

    def respond(self, context):
        delegate = OfflineStructuredAgent(
            owner_id=self.owner_id,
            positions_by_event=self.positions_by_event,
            deliberator=lambda _: (_ for _ in ()).throw(
                ValueError("统一协商回合不经过初始 respond")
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
        history = " ".join(
            f"{item.speaker_id}：{item.summary}" for item in context.transcript
        )
        question = (
            f"{context.event.title}。{context.event.description}"
            + (f" 当前公开讨论：{history}" if history else "")
        )
        return {
            "question": question,
            "evidence": evidence_rows,
            "facts": [],
            "common_baselines": [],
        }

    def deliberate(self, context: DeliberationContext) -> ExpressionDraft:
        if context.owner_id != self.owner_id:
            raise ProtocolViolation("统一协商 Agent 收到了不属于自己的上下文")
        typed_context = self._typed_context(context)
        raw = self.provider(context, deepcopy(typed_context))
        validated = validate_turn(raw, typed_context)
        self.trace.append(
            {
                "schema": SCHEMA_ID,
                "event_id": context.event.event_id,
                "turn_index": context.turn_index,
                "speaker_id": self.owner_id,
                "candidate": deepcopy(validated.raw),
                "claim_types": list(validated.claim_types),
                "rendered_statuses": [
                    {
                        "text": segment["text"],
                        "status": segment["status"],
                        "evidence_ids": list(segment.get("evidence_ids", [])),
                        "principle_ids": list(segment.get("principle_ids", [])),
                    }
                    for segment in validated.view["segments"]
                ],
                "source_refs": list(validated.source_refs),
                "conditions": list(validated.conditions),
                "expression_summary": validated.summary,
            }
        )
        return validated.draft


__all__ = ["OwnerEvidence", "UnifiedTurnAgent", "UnifiedTurnProvider"]
