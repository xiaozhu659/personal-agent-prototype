"""Structured, provenance-aware protocol for v4 multi-agent negotiation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProtocolViolation(ValueError):
    """Raised when an agent output breaks the public negotiated protocol."""


class ExpressionKind(str, Enum):
    CONCERN = "concern"
    PREFERENCE = "preference"
    BOUNDARY = "boundary"
    CLARIFICATION = "clarification"
    QUESTION = "question"
    RESPONSE = "response"
    PROPOSAL = "proposal"
    CONDITION = "condition"
    UNKNOWN = "unknown"


class ExpressionStance(str, Enum):
    INFORM = "inform"
    SUPPORT = "support"
    CONCERN = "concern"
    OPPOSE = "oppose"
    UNCERTAIN = "uncertain"
    ASK = "ask"


@dataclass(frozen=True)
class RuleTerms:
    """Structured terms proposed in public; never a real-world commitment."""

    title: str
    trigger: str
    action: str
    exception: str = ""
    scope: str = "仅用于本轮宿舍模拟，不自动成为现实承诺。"

    def canonical(self) -> tuple[str, str, str, str, str]:
        return (
            self.title.strip(),
            self.trigger.strip(),
            self.action.strip(),
            self.exception.strip(),
            self.scope.strip(),
        )


@dataclass(frozen=True)
class ExpressionDraft:
    """One public turn returned by an agent deliberator."""

    topic: str
    kind: ExpressionKind
    stance: ExpressionStance
    summary: str
    reply_to: str = ""
    conditions: tuple[str, ...] = ()
    proposal: RuleTerms | None = None
    source_refs: tuple[str, ...] = ()
    ready_for_rules: bool = False


@dataclass(frozen=True)
class PublicExpression:
    """Validated public expression; source refs are own profile or authorized gaps."""

    expression_id: str
    turn: int
    event_id: str
    speaker_id: str
    topic: str
    kind: ExpressionKind
    stance: ExpressionStance
    summary: str
    reply_to: str = ""
    conditions: tuple[str, ...] = ()
    proposal: RuleTerms | None = None
    source_refs: tuple[str, ...] = ()
    ready_for_rules: bool = False
    created_at: str = ""


@dataclass(frozen=True)
class AuthorizedSupplement:
    """Simulation-scoped owner answer visible only to its own deliberator."""

    request_id: str
    topic: str
    question: str
    answer: str


@dataclass(frozen=True)
class DeliberationContext:
    owner_id: str
    event: object
    topics: tuple[str, ...]
    transcript: tuple[PublicExpression, ...]
    own_authorized: tuple[AuthorizedSupplement, ...]
    confirmed_rules: tuple[object, ...]
    turn_index: int
    max_turns: int

    @property
    def own_expressions(self) -> tuple[PublicExpression, ...]:
        return tuple(item for item in self.transcript if item.speaker_id == self.owner_id)

    @property
    def other_expressions(self) -> tuple[PublicExpression, ...]:
        return tuple(item for item in self.transcript if item.speaker_id != self.owner_id)


@dataclass(frozen=True)
class NegotiationSession:
    event_id: str
    status: str
    stop_reason: str
    expressions: tuple[PublicExpression, ...]
    ready_by: tuple[str, ...]
    max_turns: int

    @property
    def converged(self) -> bool:
        return self.status == "converged"


@dataclass(frozen=True)
class CoordinatorProposal:
    topic: str
    terms: RuleTerms
    rationale: str
    source_expression_ids: tuple[str, ...]
    source_refs: tuple[str, ...]


@dataclass(frozen=True)
class OpenItem:
    topic: str
    reason: str
    expression_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class CoordinatorReport:
    event_id: str
    session_status: str
    proposals: tuple[CoordinatorProposal, ...]
    open_items: tuple[OpenItem, ...]
    considered_expression_ids: tuple[str, ...]
    rule_ids: tuple[str, ...] = ()


def expression_to_dict(expression: PublicExpression) -> dict[str, object]:
    return {
        "expression_id": expression.expression_id,
        "turn": expression.turn,
        "event_id": expression.event_id,
        "speaker_id": expression.speaker_id,
        "topic": expression.topic,
        "kind": expression.kind.value,
        "stance": expression.stance.value,
        "summary": expression.summary,
        "reply_to": expression.reply_to,
        "conditions": list(expression.conditions),
        "proposal": None
        if expression.proposal is None
        else {
            "title": expression.proposal.title,
            "trigger": expression.proposal.trigger,
            "action": expression.proposal.action,
            "exception": expression.proposal.exception,
            "scope": expression.proposal.scope,
        },
        "source_refs": list(expression.source_refs),
        "ready_for_rules": expression.ready_for_rules,
        "created_at": expression.created_at,
    }


def session_to_dict(session: NegotiationSession) -> dict[str, object]:
    return {
        "event_id": session.event_id,
        "status": session.status,
        "stop_reason": session.stop_reason,
        "ready_by": list(session.ready_by),
        "max_turns": session.max_turns,
        "expressions": [expression_to_dict(item) for item in session.expressions],
    }


def report_to_dict(report: CoordinatorReport) -> dict[str, object]:
    return {
        "event_id": report.event_id,
        "session_status": report.session_status,
        "considered_expression_ids": list(report.considered_expression_ids),
        "rule_ids": list(report.rule_ids),
        "proposals": [
            {
                "topic": item.topic,
                "title": item.terms.title,
                "trigger": item.terms.trigger,
                "action": item.terms.action,
                "exception": item.terms.exception,
                "scope": item.terms.scope,
                "rationale": item.rationale,
                "source_expression_ids": list(item.source_expression_ids),
                "source_refs": list(item.source_refs),
            }
            for item in report.proposals
        ],
        "open_items": [
            {
                "topic": item.topic,
                "reason": item.reason,
                "expression_ids": list(item.expression_ids),
            }
            for item in report.open_items
        ],
    }
