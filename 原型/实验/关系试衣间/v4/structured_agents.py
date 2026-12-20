"""Offline agent and evidence coordinator ports for structured negotiation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import sys
from typing import Callable


V1_ROOT = Path(__file__).resolve().parent.parent / "v1"
if str(V1_ROOT) not in sys.path:
    sys.path.insert(0, str(V1_ROOT))

from models import (  # noqa: E402
    AgentContext,
    AgentResponse,
    Position,
    PositionState,
    SharedEvent,
    Stance,
)
from protocol import (  # noqa: E402
    CoordinatorProposal,
    CoordinatorReport,
    DeliberationContext,
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    NegotiationSession,
    OpenItem,
    RuleTerms,
)


Deliberator = Callable[[DeliberationContext], ExpressionDraft]


@dataclass(frozen=True)
class OfflineStructuredAgent:
    """Deterministic synthetic adapter for the isolated v4 protocol."""

    owner_id: str
    positions_by_event: dict[str, tuple[Position, ...]]
    deliberator: Deliberator
    initiative: object | None = None
    offline_synthetic: bool = True

    def respond(self, context: AgentContext) -> AgentResponse:
        if context.owner_id != self.owner_id:
            raise ValueError("合成 Agent 收到了不属于自己的上下文")
        if not context.profile.synthetic:
            raise ValueError("v4 不能接收真人画像")
        try:
            positions = self.positions_by_event[context.event.event_id]
        except KeyError as exc:
            raise ValueError("合成 Agent 没有该事件的初始表达") from exc
        confirmed = {rule.topic: rule for rule in context.confirmed_rules}
        output: list[Position] = []
        for position in positions:
            rule = confirmed.get(position.topic)
            if rule is None:
                output.append(position)
                continue
            output.append(
                Position(
                    topic=position.topic,
                    label=position.label,
                    stance=Stance.SUPPORT,
                    statement=(
                        f"按双方真人确认的第 {rule.version} 版规则，本轮模拟会这样处理："
                        f"{rule.text} 这只描述确认过的模拟安排，不构成现实承诺。"
                    ),
                    state=PositionState.CONFIRMED_RULE,
                    rule_refs=(f"{rule.rule_id}@v{rule.version}",),
                )
            )
        return AgentResponse(self.owner_id, context.event.event_id, tuple(output))

    def deliberate(self, context: DeliberationContext) -> ExpressionDraft:
        if context.owner_id != self.owner_id:
            raise ValueError("合成 Agent 收到了不属于自己的协商上下文")
        draft = self.deliberator(context)
        if not isinstance(draft, ExpressionDraft):
            raise ValueError("Agent 协商回合必须返回 ExpressionDraft")
        return draft


def _dedupe(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        item = value.strip()
        if item and item not in result:
            result.append(item)
    return tuple(result)


def _unanswered_questions(expressions: tuple[object, ...]) -> tuple[object, ...]:
    pending: list[object] = []
    for expression in expressions:
        reply_to = getattr(expression, "reply_to", "")
        if reply_to:
            pending = [
                question
                for question in pending
                if not (
                    getattr(question, "expression_id", "") == reply_to
                    and getattr(expression, "speaker_id", "")
                    != getattr(question, "speaker_id", "")
                )
            ]
        if getattr(expression, "kind", None) is ExpressionKind.QUESTION:
            pending.append(expression)
    return tuple(pending)


def _ancestor_ids(
    expression: object,
    by_id: dict[str, object],
) -> tuple[str, ...]:
    ordered: list[str] = []
    current = expression
    visited: set[str] = set()
    while current is not None:
        expression_id = getattr(current, "expression_id", "")
        if not expression_id or expression_id in visited:
            break
        visited.add(expression_id)
        ordered.append(expression_id)
        reply_to = getattr(current, "reply_to", "")
        current = by_id.get(reply_to)
    return tuple(reversed(ordered))


def _merge_conditions(
    terms: RuleTerms,
    expressions: tuple[object, ...],
) -> RuleTerms:
    values = [terms.exception]
    for expression in expressions:
        values.extend(getattr(expression, "conditions", ()))
    parts: list[str] = []
    for value in values:
        for item in value.replace(";", "；").split("；"):
            cleaned = item.strip().rstrip("。.")
            if cleaned and cleaned not in parts:
                parts.append(cleaned)
    exception = "；".join(parts)
    return replace(terms, exception=exception)


class EvidenceCoordinator:
    """Draft rules only from supported public expressions in one session."""

    def propose(
        self,
        event: SharedEvent,
        session: NegotiationSession,
        topics: tuple[str, ...],
    ) -> CoordinatorReport:
        considered = tuple(item.expression_id for item in session.expressions)
        if not session.converged:
            reason = {
                "max_turns_reached": "协商在有限轮数内没有收敛；不能替双方选择规则。",
                "stalled_duplicate": "协商因重复表达而停止；不能把停滞当成共识。",
            }.get(
                session.status,
                f"协商状态为 {session.status}；只保留公开待决事项。",
            )
            items = tuple(
                OpenItem(
                    topic=topic,
                    reason=reason,
                    expression_ids=tuple(
                        item.expression_id
                        for item in session.expressions
                        if item.topic == topic
                    ),
                )
                for topic in topics
            )
            return CoordinatorReport(
                event_id=event.event_id,
                session_status=session.status,
                proposals=(),
                open_items=items,
                considered_expression_ids=considered,
            )

        by_topic: dict[str, tuple[object, ...]] = {
            topic: tuple(item for item in session.expressions if item.topic == topic)
            for topic in topics
        }
        proposals: list[CoordinatorProposal] = []
        open_items: list[OpenItem] = []
        for topic in topics:
            expressions = by_topic.get(topic, ())
            expression_ids = tuple(item.expression_id for item in expressions)
            pending = tuple(
                question
                for question in _unanswered_questions(expressions)
                if question.topic == topic
            )
            if pending:
                open_items.append(
                    OpenItem(
                        topic,
                        "仍有尚未得到另一方公开回应的追问；先完成回应。",
                        expression_ids,
                    )
                )
                continue
            proposal_rows = [
                item for item in expressions if item.kind is ExpressionKind.PROPOSAL
            ]
            if not proposal_rows:
                open_items.append(
                    OpenItem(
                        topic,
                        "公开协商中尚无以规则条款表达的提议。",
                        expression_ids,
                    )
                )
                continue
            signatures = {item.proposal.canonical() for item in proposal_rows}
            if len(signatures) != 1:
                open_items.append(
                    OpenItem(
                        topic,
                        "存在多个实质不同的提议；协调器不能替双方选择其中一个。",
                        expression_ids,
                    )
                )
                continue
            proposal = proposal_rows[0]
            supports = tuple(
                item
                for item in expressions
                if item.turn > proposal.turn
                and item.speaker_id != proposal.speaker_id
                and item.reply_to == proposal.expression_id
                and item.kind in (ExpressionKind.RESPONSE, ExpressionKind.CONDITION)
                and item.stance is ExpressionStance.SUPPORT
            )
            if not supports:
                open_items.append(
                    OpenItem(
                        topic,
                        "提案尚未得到另一方的公开支持回应；不能视为双方可据此起草。",
                        expression_ids,
                    )
                )
                continue

            support = supports[-1]
            by_id = {item.expression_id: item for item in expressions}
            relevant_ids: list[str] = []
            relevant_ids.extend(_ancestor_ids(proposal, by_id))
            relevant_ids.extend(_ancestor_ids(support, by_id))
            source_expression_ids = tuple(dict.fromkeys(relevant_ids))
            relevant = tuple(by_id[item_id] for item_id in source_expression_ids)
            terms = _merge_conditions(proposal.proposal, relevant)
            source_refs = _dedupe(
                tuple(
                    ref
                    for expression in relevant
                    for ref in expression.source_refs
                )
            )
            condition_count = sum(
                len(expression.conditions) for expression in relevant
            )
            rationale = (
                "依据公开表达 "
                + "、".join(source_expression_ids)
                + f"：提案 {proposal.expression_id} 得到另一方 "
                + f"{support.expression_id} 的明确支持"
                + (
                    f"，并合并了 {condition_count} 条公开条件。"
                    if condition_count
                    else "；公开记录中没有额外条件。"
                )
            )
            proposals.append(
                CoordinatorProposal(
                    topic=topic,
                    terms=terms,
                    rationale=rationale,
                    source_expression_ids=source_expression_ids,
                    source_refs=source_refs,
                )
            )

        return CoordinatorReport(
            event_id=event.event_id,
            session_status=session.status,
            proposals=tuple(proposals),
            open_items=tuple(open_items),
            considered_expression_ids=considered,
        )
