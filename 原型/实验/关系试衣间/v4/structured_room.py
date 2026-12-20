"""Bounded multi-turn negotiation layered on the v1 governance engine."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
for path in (HERE, V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from engine import RelationshipRoom  # noqa: E402
from models import (  # noqa: E402
    ClarificationStatus,
    MessageKind,
    PublicMessage,
    RuleProposal,
)
from protocol import (  # noqa: E402
    AuthorizedSupplement,
    CoordinatorReport,
    DeliberationContext,
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    NegotiationSession,
    ProtocolViolation,
    PublicExpression,
    RuleTerms,
    now_iso,
    report_to_dict,
    session_to_dict,
)


MAX_NEGOTIATION_TURNS = 24
_SUBSTANTIVE = {
    ExpressionKind.CONCERN,
    ExpressionKind.PREFERENCE,
    ExpressionKind.BOUNDARY,
    ExpressionKind.CLARIFICATION,
    ExpressionKind.PROPOSAL,
    ExpressionKind.CONDITION,
}


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _privacy_key(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


class StructuredNegotiationRoom(RelationshipRoom):
    """v1 governance plus finite, provenance-checked public deliberation."""

    def __init__(self, profiles, agents) -> None:
        super().__init__(profiles, agents)
        self.negotiation_sessions: dict[str, NegotiationSession] = {}
        self.coordinator_reports: dict[str, CoordinatorReport] = {}
        self._expression_sequence = 0
        self._expression_message_ids: dict[str, str] = {}

    def _authorized_supplements(
        self,
        owner_id: str,
        event_id: str,
    ) -> tuple[AuthorizedSupplement, ...]:
        return tuple(
            AuthorizedSupplement(
                request_id=item.request_id,
                topic=item.topic,
                question=item.question,
                answer=item.answer,
            )
            for item in self._owner_clarifications(owner_id, event_id)
        )

    def _event_topic_tuple(self, event_id: str) -> tuple[str, ...]:
        trajectory = next(
            item
            for item in reversed(self.trajectories)
            if item.event_id == event_id
        )
        return tuple(item.topic for item in trajectory.items)

    def _validate_terms(self, draft: ExpressionDraft) -> None:
        if draft.kind is ExpressionKind.PROPOSAL and draft.proposal is None:
            raise ProtocolViolation("提议必须同时提供结构化条款")
        if draft.kind is not ExpressionKind.PROPOSAL and draft.proposal is not None:
            raise ProtocolViolation("只有 proposal 可以携带规则条款")
        if draft.proposal is None:
            return
        terms = draft.proposal
        if not isinstance(terms, RuleTerms):
            raise ProtocolViolation("规则条款必须是 RuleTerms")
        required = (terms.title, terms.trigger, terms.action, terms.scope)
        if not all(isinstance(value, str) and value.strip() for value in required):
            raise ProtocolViolation("规则条款必须包含标题、触发条件、行动和模拟范围")
        if "模拟" not in terms.scope or "不" not in terms.scope or "承诺" not in terms.scope:
            raise ProtocolViolation("规则范围必须明确仅用于模拟且不自动成为现实承诺")

    def _contains_unauthorized_reply(
        self,
        event_id: str,
        draft: ExpressionDraft,
    ) -> bool:
        public_texts = [draft.summary, *draft.conditions]
        if draft.proposal is not None:
            terms = draft.proposal
            public_texts.extend(
                (terms.title, terms.trigger, terms.action, terms.exception, terms.scope)
            )
        normalized = [_privacy_key(item) for item in public_texts if item.strip()]
        private_replies = [
            item.reply.text
            for item in self.clarifications
            if item.event_id == event_id
            and item.status is ClarificationStatus.ANSWERED
            and item.reply is not None
            and not item.reply.use_in_simulation
        ]
        for reply in private_replies:
            secret = _privacy_key(reply)
            if len(secret) >= 4:
                if any(secret in text for text in normalized):
                    return True
            elif any(secret == text for text in normalized):
                return True
        return False

    def _validate_draft(
        self,
        *,
        owner_id: str,
        event_id: str,
        allowed_topics: set[str],
        transcript: tuple[PublicExpression, ...],
        draft: ExpressionDraft,
    ) -> None:
        if not isinstance(draft, ExpressionDraft):
            raise ProtocolViolation("Agent 协商回合必须返回 ExpressionDraft")
        if draft.topic not in allowed_topics:
            raise ProtocolViolation("协商表达必须对应当前事件已公开的主题")
        if not isinstance(draft.kind, ExpressionKind):
            raise ProtocolViolation("协商表达类型不合法")
        if not isinstance(draft.stance, ExpressionStance):
            raise ProtocolViolation("协商立场不合法")
        if not isinstance(draft.summary, str) or not draft.summary.strip():
            raise ProtocolViolation("协商表达不能为空")
        if not isinstance(draft.ready_for_rules, bool):
            raise ProtocolViolation("ready_for_rules 必须是布尔值")
        if not isinstance(draft.conditions, tuple) or not all(
            isinstance(item, str) and item.strip() for item in draft.conditions
        ):
            raise ProtocolViolation("公开条件必须是非空字符串元组")
        if not isinstance(draft.source_refs, tuple) or not all(
            isinstance(item, str) and item.strip() for item in draft.source_refs
        ):
            raise ProtocolViolation("来源编号必须是非空字符串元组")
        if len(draft.source_refs) != len(set(draft.source_refs)):
            raise ProtocolViolation("来源编号不能重复")
        self._validate_terms(draft)

        if draft.reply_to:
            target = next(
                (item for item in transcript if item.expression_id == draft.reply_to),
                None,
            )
            if target is None:
                raise ProtocolViolation("reply_to 只能引用当前事件已经公开的表达")
            if target.speaker_id == owner_id:
                raise ProtocolViolation("公开回应应指向另一方，而不是自己的上一条表达")

        if draft.kind in _SUBSTANTIVE and not draft.source_refs:
            raise ProtocolViolation("涉及个人立场或条件的表达必须标明自己的来源")
        valid_refs = {
            record.record_id for record in self.profiles[owner_id].records
        } | {
            item.request_id
            for item in self._owner_clarifications(owner_id, event_id)
        }
        leaked_refs = [item for item in draft.source_refs if item not in valid_refs]
        if leaked_refs:
            raise ProtocolViolation("公开表达只能引用自己的画像记录或本人已授权补充")
        if self._contains_unauthorized_reply(event_id, draft):
            raise ProtocolViolation("未授权用于本轮模拟的私人回答不得进入公开表达")

    @staticmethod
    def _fingerprint(owner_id: str, draft: ExpressionDraft) -> tuple[object, ...]:
        return (
            owner_id,
            draft.topic,
            draft.kind.value,
            draft.stance.value,
            _clean(draft.summary),
            draft.reply_to,
            tuple(_clean(item) for item in draft.conditions),
            None if draft.proposal is None else draft.proposal.canonical(),
            tuple(sorted(draft.source_refs)),
            draft.ready_for_rules,
        )

    @staticmethod
    def _message_kind(kind: ExpressionKind) -> MessageKind:
        mapping = {
            ExpressionKind.CLARIFICATION: MessageKind.CLARIFICATION,
            ExpressionKind.QUESTION: MessageKind.QUESTION,
            ExpressionKind.PROPOSAL: MessageKind.PROPOSAL,
            ExpressionKind.RESPONSE: MessageKind.RESPONSE,
        }
        return mapping.get(kind, MessageKind.CONCERN)

    def _publish_compatibility_messages(
        self,
        event_id: str,
        expressions: tuple[PublicExpression, ...],
    ) -> None:
        for expression in expressions:
            self._message_sequence += 1
            message_id = f"message-{self._message_sequence:03d}"
            self._expression_message_ids[expression.expression_id] = message_id
            self.messages.append(
                PublicMessage(
                    message_id=message_id,
                    turn=expression.turn,
                    event_id=event_id,
                    sender_id=expression.speaker_id,
                    kind=self._message_kind(expression.kind),
                    topic=expression.topic,
                    text=expression.summary,
                    reply_to=self._expression_message_ids.get(expression.reply_to, ""),
                    created_at=expression.created_at,
                )
            )

    def run_negotiation(
        self,
        event_id: str,
        *,
        max_turns: int = 8,
    ) -> tuple[PublicExpression, ...]:
        self._require_active()
        self._authorized_initiative_for(event_id)
        if event_id not in self.events:
            raise ValueError("公开事件不存在")
        if any(item.event_id == event_id for item in self.trajectories) is False:
            raise ValueError("先让双方分别表达，再进行结构化协商")
        if event_id in self.negotiation_sessions:
            raise ValueError("该事件已经完成一次结构化协商；不能覆盖既有轨迹")
        if self._event_has_open_gaps(event_id):
            raise PermissionError("仍有待本人处理的未知项；先回答或明确保留未知")
        if (
            not isinstance(max_turns, int)
            or isinstance(max_turns, bool)
            or not 1 <= max_turns <= MAX_NEGOTIATION_TURNS
        ):
            raise ValueError(f"协商轮数必须是 1 到 {MAX_NEGOTIATION_TURNS} 的整数")

        event = self.events[event_id]
        topics = self._event_topic_tuple(event_id)
        allowed_topics = set(topics)
        confirmed = self._confirmed_versions()
        working: list[PublicExpression] = []
        seen: set[tuple[object, ...]] = set()
        ready: set[str] = set()
        pending_questions: set[str] = set()
        status = "max_turns_reached"
        stop_reason = "max_turns_reached"

        for turn_index in range(max_turns):
            owner_id = self.participants[turn_index % len(self.participants)]
            context = DeliberationContext(
                owner_id=owner_id,
                event=event,
                topics=topics,
                transcript=tuple(working),
                own_authorized=self._authorized_supplements(owner_id, event_id),
                confirmed_rules=confirmed,
                turn_index=turn_index,
                max_turns=max_turns,
            )
            deliberate = getattr(self.agents[owner_id], "deliberate", None)
            if not callable(deliberate):
                raise ValueError("当前事件没有 Agent 实现结构化协商回合")
            draft = deliberate(context)
            self._validate_draft(
                owner_id=owner_id,
                event_id=event_id,
                allowed_topics=allowed_topics,
                transcript=tuple(working),
                draft=draft,
            )
            fingerprint = self._fingerprint(owner_id, draft)
            if fingerprint in seen:
                status = "stalled_duplicate"
                stop_reason = f"turn_{turn_index + 1}_duplicate"
                break
            seen.add(fingerprint)

            expression = PublicExpression(
                expression_id=(
                    f"expression-{self._expression_sequence + len(working) + 1:03d}"
                ),
                turn=turn_index + 1,
                event_id=event_id,
                speaker_id=owner_id,
                topic=draft.topic,
                kind=draft.kind,
                stance=draft.stance,
                summary=_clean(draft.summary),
                reply_to=draft.reply_to,
                conditions=tuple(_clean(item) for item in draft.conditions),
                proposal=draft.proposal,
                source_refs=draft.source_refs,
                ready_for_rules=draft.ready_for_rules,
                created_at=now_iso(),
            )
            working.append(expression)

            if expression.reply_to in pending_questions:
                pending_questions.remove(expression.reply_to)
            if expression.kind is ExpressionKind.QUESTION:
                pending_questions.add(expression.expression_id)
            if expression.kind in (ExpressionKind.PROPOSAL, ExpressionKind.QUESTION):
                ready.clear()
            if expression.ready_for_rules:
                ready.add(owner_id)
            else:
                ready.discard(owner_id)

            has_proposal = any(
                item.kind is ExpressionKind.PROPOSAL for item in working
            )
            if ready == set(self.participants) and has_proposal and not pending_questions:
                status = "converged"
                stop_reason = "both_ready_with_supported_proposal"
                break

        self._expression_sequence += len(working)
        ready_by = tuple(owner for owner in self.participants if owner in ready)
        session = NegotiationSession(
            event_id=event_id,
            status=status,
            stop_reason=stop_reason,
            expressions=tuple(working),
            ready_by=ready_by,
            max_turns=max_turns,
        )
        self.negotiation_sessions[event_id] = session
        self._publish_compatibility_messages(event_id, session.expressions)
        self._record_audit(
            "structured_negotiation",
            "agents",
            (
                f"{event_id} 完成 {len(session.expressions)} 个公开表达回合，"
                f"状态 {session.status}；只含已校验公开表达和本人授权补充"
            ),
        )
        return session.expressions

    def _validate_report(
        self,
        event_id: str,
        session: NegotiationSession,
        topics: tuple[str, ...],
        report: CoordinatorReport,
    ) -> None:
        if not isinstance(report, CoordinatorReport):
            raise ProtocolViolation("协调器必须返回 CoordinatorReport")
        if report.event_id != event_id or report.session_status != session.status:
            raise ProtocolViolation("协调报告必须绑定当前事件和协商状态")
        if report.rule_ids:
            raise ProtocolViolation("协调器不能自行填写尚未创建的规则编号")
        session_ids = tuple(item.expression_id for item in session.expressions)
        if report.considered_expression_ids != session_ids:
            raise ProtocolViolation("协调报告必须考虑完整且仅考虑本次公开表达")
        allowed_topics = set(topics)
        by_id = {item.expression_id: item for item in session.expressions}
        if report.proposals and not session.converged:
            raise ProtocolViolation("未收敛的协商不能生成规则提案")

        proposal_topics: set[str] = set()
        for proposal in report.proposals:
            if proposal.topic not in allowed_topics or proposal.topic in proposal_topics:
                raise ProtocolViolation("协调提案的主题不合法或重复")
            proposal_topics.add(proposal.topic)
            if not isinstance(proposal.terms, RuleTerms):
                raise ProtocolViolation("协调规则条款必须是 RuleTerms")
            if not proposal.rationale.strip() or not proposal.source_refs:
                raise ProtocolViolation("协调提案必须说明理由并保留公开来源")
            if len(proposal.source_expression_ids) != len(
                set(proposal.source_expression_ids)
            ):
                raise ProtocolViolation("协调提案的来源表达编号不能重复")
            if (
                not proposal.source_expression_ids
                or any(
                    item not in by_id
                    for item in proposal.source_expression_ids
                )
            ):
                raise ProtocolViolation("协调提案只能引用本次公开表达")
            referenced = tuple(
                by_id[item] for item in proposal.source_expression_ids
            )
            allowed_refs = {
                ref
                for expression in referenced
                for ref in expression.source_refs
            }
            if not set(proposal.source_refs).issubset(allowed_refs):
                raise ProtocolViolation("协调提案引用了来源表达之外的依据")
            terms = proposal.terms
            if not all(
                (
                    terms.title.strip(),
                    terms.trigger.strip(),
                    terms.action.strip(),
                    terms.scope.strip(),
                )
            ):
                raise ProtocolViolation("协调规则条款不完整")
            if "模拟" not in terms.scope or "不" not in terms.scope or "承诺" not in terms.scope:
                raise ProtocolViolation("协调规则必须限定为本轮模拟且不自动成为承诺")

            topic_expressions = tuple(
                item for item in session.expressions if item.topic == proposal.topic
            )
            proposal_rows = [
                item
                for item in topic_expressions
                if item.kind is ExpressionKind.PROPOSAL
            ]
            signatures = {item.proposal.canonical() for item in proposal_rows}
            if not proposal_rows or len(signatures) != 1:
                raise ProtocolViolation("协调提案缺少唯一公开提议或存在冲突提议")
            public_proposal = proposal_rows[0]
            supports = tuple(
                item
                for item in topic_expressions
                if item.turn > public_proposal.turn
                and item.speaker_id != public_proposal.speaker_id
                and item.reply_to == public_proposal.expression_id
                and item.kind in (ExpressionKind.RESPONSE, ExpressionKind.CONDITION)
                and item.stance is ExpressionStance.SUPPORT
            )
            if not supports:
                raise ProtocolViolation("协调提案没有得到另一方公开支持")
            support = supports[-1]
            if not {
                public_proposal.expression_id,
                support.expression_id,
            }.issubset(set(proposal.source_expression_ids)):
                raise ProtocolViolation("协调提案必须把公开提议和另一方支持列为主要来源")
            base_terms = public_proposal.proposal
            if (
                terms.title.strip() != base_terms.title.strip()
                or terms.trigger.strip() != base_terms.trigger.strip()
                or terms.action.strip() != base_terms.action.strip()
                or terms.scope.strip() != base_terms.scope.strip()
            ):
                raise ProtocolViolation("协调器不能改写公开提议的触发、行动或范围")
            allowed_exceptions: set[str] = set()
            for value in (
                base_terms.exception,
                *(
                    condition
                    for expression in referenced
                    for condition in expression.conditions
                ),
            ):
                allowed_exceptions.update(
                    item.strip().rstrip("。.")
                    for item in value.split("；")
                    if item.strip().rstrip("。.")
                )
            for item in terms.exception.split("；"):
                cleaned = item.strip().rstrip("。.")
                if cleaned and cleaned not in allowed_exceptions:
                    raise ProtocolViolation("协调规则加入了公开表达中没有的例外")

        open_topics: set[str] = set()
        for item in report.open_items:
            if (
                item.topic not in allowed_topics
                or item.topic in open_topics
                or not item.reason.strip()
                or any(expression_id not in by_id for expression_id in item.expression_ids)
            ):
                raise ProtocolViolation("开放事项必须绑定当前公开主题和公开表达")
            open_topics.add(item.topic)
        if proposal_topics & open_topics:
            raise ProtocolViolation("同一主题不能同时生成规则提案和开放事项")
        if proposal_topics | open_topics != allowed_topics:
            raise ProtocolViolation("协调报告必须覆盖全部公开主题，不得静默漏项")

    @staticmethod
    def _render_rule_text(terms) -> str:
        def sentence(value: str) -> str:
            return value.strip().rstrip("。；;.") + "。"

        sections = [
            f"触发条件：{sentence(terms.trigger)}",
            f"模拟安排：{sentence(terms.action)}",
        ]
        if terms.exception.strip():
            sections.append(f"例外与公开条件：{sentence(terms.exception)}")
        sections.append(f"范围：{sentence(terms.scope)}")
        return "".join(sections)

    def propose_structured_rules(
        self,
        event_id: str,
        coordinator,
    ) -> tuple:
        self._require_active()
        try:
            session = self.negotiation_sessions[event_id]
        except KeyError as exc:
            raise ValueError("先完成该事件的结构化协商，再由协调器起草规则") from exc
        existing = self.coordinator_reports.get(event_id)
        if existing is not None:
            return tuple(self.rules[rule_id] for rule_id in existing.rule_ids)
        if self.latest_trajectory.event_id != event_id:
            raise ValueError("只能为最近一轮公开事件起草规则，不能倒序补写旧事件")
        topics = self._event_topic_tuple(event_id)
        propose = getattr(coordinator, "propose", None)
        if not callable(propose):
            raise ValueError("协调器没有实现 propose")
        report = propose(self.events[event_id], session, topics)
        self._validate_report(event_id, session, topics, report)

        rule_ids: list[str] = []
        for item in report.proposals:
            draft = self.propose_rule(
                RuleProposal(
                    topic=item.topic,
                    title=item.terms.title.strip(),
                    text=self._render_rule_text(item.terms),
                    rationale=item.rationale.strip(),
                ),
                actor="evidence-coordinator",
            )
            rule_ids.append(draft.rule_id)
        stored = replace(report, rule_ids=tuple(rule_ids))
        self.coordinator_reports[event_id] = stored
        self._record_audit(
            "structured_rule_drafts",
            "evidence-coordinator",
            (
                f"{event_id} 依据公开表达生成 {len(rule_ids)} 条规则草案，"
                f"保留 {len(report.open_items)} 项开放事项，等待双方真人确认"
            ),
        )
        return tuple(self.rules[rule_id] for rule_id in stored.rule_ids)

    def relationship_manual(self) -> dict[str, object]:
        manual = super().relationship_manual()
        manual["manual_schema"] = "relationship-manual-v4"
        manual["structured_sessions"] = [
            {
                "event_id": item.event_id,
                "status": item.status,
                "stop_reason": item.stop_reason,
                "expressions": len(item.expressions),
            }
            for item in self.negotiation_sessions.values()
        ]
        manual["structured_open_items"] = [
            {
                "event_id": report.event_id,
                "topic": item.topic,
                "reason": item.reason,
                "expression_ids": list(item.expression_ids),
            }
            for report in self.coordinator_reports.values()
            for item in report.open_items
        ]
        return manual

    def snapshot(self) -> dict[str, object]:
        state = super().snapshot()
        state["schema"] = "relationship-fitting-room-v4-structured-negotiation"
        state["negotiation_sessions"] = [
            session_to_dict(item) for item in self.negotiation_sessions.values()
        ]
        state["coordinator_reports"] = [
            report_to_dict(item) for item in self.coordinator_reports.values()
        ]
        return state
