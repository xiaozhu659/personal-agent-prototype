"""Controlled adapter from relationship-room contexts to the existing local core.

This module reuses the production local template answer path without a model
adapter. It accepts only explicitly synthetic profiles and in-memory synthetic
stores. The adapter translates one public question into one room position; it
does not reinterpret arbitrary private text.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Callable

PROTO_ROOT = Path(__file__).resolve().parents[3]
V1_ROOT = Path(__file__).resolve().parents[1] / "v1"
if str(PROTO_ROOT) not in sys.path:
    sys.path.insert(0, str(PROTO_ROOT))
if str(V1_ROOT) not in sys.path:
    sys.path.insert(0, str(V1_ROOT))

from core import Answer, answer_question  # noqa: E402
from models import (  # noqa: E402
    AgentContext,
    AgentResponse,
    MessageKind,
    Position,
    PositionState,
    PublicMessageDraft,
    Stance,
)
from storage import Storage  # noqa: E402


@dataclass(frozen=True)
class ScenarioProbe:
    """A public scenario question, never a hidden expected answer."""

    topic: str
    label: str
    question: str
    supported_stance: Stance
    negotiation_question: str = ""


class CoreAgentAdapter:
    """Call the existing personal core once per authored public scenario probe."""

    offline_synthetic = True

    def __init__(
        self,
        owner_id: str,
        store: Storage,
        probes_by_event: dict[str, tuple[ScenarioProbe, ...]],
        *,
        answer_fn: Callable[[Storage, str], Answer] = answer_question,
    ) -> None:
        if not owner_id.startswith("synthetic-"):
            raise ValueError("v2 适配器只接受 synthetic- 开头的合成参与者")
        attached_files = [
            row["file"]
            for row in store.db.execute("PRAGMA database_list").fetchall()
            if row["file"]
        ]
        if attached_files:
            raise ValueError("v2 适配器只接受内存中的合成画像库，不能连接磁盘数据库")
        self.owner_id = owner_id
        self._store = store
        self._probes_by_event = {
            event_id: tuple(probes) for event_id, probes in probes_by_event.items()
        }
        self._answer_fn = answer_fn
        self.stats = {
            "respond_questions": 0,
            "negotiation_questions": 0,
            "rule_applications": 0,
            "local_template_outcomes": 0,
            "external_model_calls": 0,
        }

    def _ask(self, question: str, purpose: str) -> Answer:
        # Adapter is intentionally omitted: this path can only use local
        # retrieval/template/validation behavior and cannot reach a model API.
        answer = self._answer_fn(self._store, question)
        self.stats[f"{purpose}_questions"] += 1
        if answer.outcome.status in ("本机规则接管", "未运行"):
            self.stats["local_template_outcomes"] += 1
        return answer

    def _position_from_answer(
        self,
        probe: ScenarioProbe,
        answer: Answer,
    ) -> Position:
        statuses = [item.status for item in answer.evidence]
        if not answer.evidence or "尚未知晓" in statuses:
            state = PositionState.UNKNOWN
            evidence_refs: tuple[str, ...] = ()
        elif "模型推断" in statuses:
            state = PositionState.INFERENCE
            evidence_refs = tuple(item.id for item in answer.evidence)
        elif statuses and all(status == "用户确认" for status in statuses):
            state = PositionState.CONFIRMED
            evidence_refs = tuple(item.id for item in answer.evidence)
        else:
            state = PositionState.UNKNOWN
            evidence_refs = ()
        return Position(
            topic=probe.topic,
            label=probe.label,
            stance=(
                Stance.UNSURE
                if state is PositionState.UNKNOWN
                else probe.supported_stance
            ),
            statement=answer.reply.strip(),
            state=state,
            evidence_refs=evidence_refs,
            follow_up=answer.follow_up.strip(),
        )

    @staticmethod
    def _rule_position(probe: ScenarioProbe, rule) -> Position:
        return Position(
            topic=probe.topic,
            label=probe.label,
            stance=Stance.SUPPORT,
            statement=(
                f"按双方真人确认的第 {rule.version} 版规则，本轮模拟会这样处理："
                f"{rule.text} 这只描述确认过的模拟安排，不构成现实承诺。"
            ),
            state=PositionState.CONFIRMED_RULE,
            rule_refs=(f"{rule.rule_id}@v{rule.version}",),
        )

    def respond(self, context: AgentContext) -> AgentResponse:
        if context.owner_id != self.owner_id:
            raise ValueError("个人核心适配器收到了不属于自己的上下文")
        if not context.profile.synthetic or not context.owner_id.startswith("synthetic-"):
            raise ValueError("v2 只允许合成画像进入个人核心适配器")
        try:
            probes = self._probes_by_event[context.event.event_id]
        except KeyError as exc:
            raise ValueError("事件缺少公开场景探针，不能转换成个人核心问题") from exc
        rules = {rule.topic: rule for rule in context.confirmed_rules}
        positions: list[Position] = []
        for probe in probes:
            rule = rules.get(probe.topic)
            if rule is not None:
                self.stats["rule_applications"] += 1
                positions.append(self._rule_position(probe, rule))
                continue
            answer = self._ask(probe.question, "respond")
            positions.append(self._position_from_answer(probe, answer))
        return AgentResponse(self.owner_id, context.event.event_id, tuple(positions))

    def negotiate(self, context: AgentContext) -> tuple[PublicMessageDraft, ...]:
        if context.owner_id != self.owner_id or context.round_kind != "negotiation":
            raise ValueError("个人核心适配器只处理自己的公开协商回合")
        drafts: list[PublicMessageDraft] = [
            PublicMessageDraft(
                kind=MessageKind.CLARIFICATION,
                topic=item.topic,
                text=(
                    "我本人的补充已明确允许用于本轮模拟："
                    f"{item.answer}"
                ),
            )
            for item in context.owner_clarifications
        ]
        for probe in self._probes_by_event.get(context.event.event_id, ()):
            if not probe.negotiation_question:
                continue
            answer = self._ask(probe.negotiation_question, "negotiation")
            evidence_statuses = [item.status for item in answer.evidence]
            has_usable_evidence = bool(evidence_statuses) and "尚未知晓" not in evidence_statuses
            text = answer.reply.strip()
            if answer.follow_up.strip():
                text = f"{text} {answer.follow_up.strip()}"
            drafts.append(
                PublicMessageDraft(
                    kind=MessageKind.RESPONSE if has_usable_evidence else MessageKind.QUESTION,
                    topic=probe.topic,
                    text=text,
                )
            )
        return tuple(drafts)
