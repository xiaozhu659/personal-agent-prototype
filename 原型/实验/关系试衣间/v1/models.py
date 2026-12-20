"""Domain models for the isolated relationship fitting room v1."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PositionState(StrEnum):
    CONFIRMED = "confirmed"
    INFERENCE = "inference"
    UNKNOWN = "unknown"
    CONFIRMED_RULE = "confirmed_rule"


class Stance(StrEnum):
    SUPPORT = "support"
    CONDITIONAL = "conditional"
    CONCERN = "concern"
    OPPOSE = "oppose"
    UNSURE = "unsure"


class RuleStatus(StrEnum):
    PENDING = "pending"
    PARTIALLY_APPROVED = "partially_approved"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class InitiativeDecision(StrEnum):
    ACCEPT = "accept"
    DECLINE = "decline"


class InitiativeStatus(StrEnum):
    PENDING = "pending"
    PARTIALLY_ACCEPTED = "partially_accepted"
    ACCEPTED = "accepted"
    DECLINED = "declined"


class ClarificationStatus(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    KEPT_UNKNOWN = "kept_unknown"


class CandidateStatus(StrEnum):
    PENDING = "pending"
    APPROVED_FOR_PROFILE_WORKFLOW = "approved_for_profile_workflow"
    REJECTED = "rejected"


class MessageKind(StrEnum):
    CONCERN = "concern"
    QUESTION = "question"
    PROPOSAL = "proposal"
    CLARIFICATION = "clarification"
    RESPONSE = "response"


@dataclass(frozen=True)
class HumanControl:
    """Short-lived capability issued only to an owner-facing control surface."""

    owner_id: str
    _capability: object


@dataclass(frozen=True)
class ProfileRecord:
    record_id: str
    summary: str

    def __post_init__(self) -> None:
        if not self.record_id.strip() or not self.summary.strip():
            raise ValueError("画像记录必须包含编号和内容")


@dataclass(frozen=True)
class SyntheticProfile:
    owner_id: str
    display_name: str
    records: tuple[ProfileRecord, ...]
    synthetic: bool = True

    def __post_init__(self) -> None:
        if not self.synthetic:
            raise ValueError("v1 只接受明确标记的合成画像")
        if not self.owner_id.startswith("synthetic-"):
            raise ValueError("v1 的参与者编号必须以 synthetic- 开头")
        if not self.records:
            raise ValueError("合成画像至少需要一条记录")
        ids = [record.record_id for record in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("画像记录编号不能重复")

    def has_record(self, record_id: str) -> bool:
        return any(record.record_id == record_id for record in self.records)


@dataclass(frozen=True)
class SharedEvent:
    event_id: str
    title: str
    description: str
    participants: tuple[str, str]

    def __post_init__(self) -> None:
        if not self.event_id.strip() or not self.title.strip() or not self.description.strip():
            raise ValueError("公开事件必须包含编号、标题和描述")
        if len(self.participants) != 2 or len(set(self.participants)) != 2:
            raise ValueError("v1 只编排两个不同参与者")


@dataclass(frozen=True)
class InitiativeProposal:
    owner_id: str
    title: str
    reason: str
    event_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.title.strip() or not self.reason.strip() or not self.event_ids:
            raise ValueError("主动演练提议必须说明主题、原因和拟演练事件")


@dataclass(frozen=True)
class InitiativeVote:
    actor: str
    decision: InitiativeDecision
    note: str
    at: str


@dataclass(frozen=True)
class SimulationInitiative:
    initiative_id: str
    proposer_id: str
    title: str
    reason: str
    event_ids: tuple[str, ...]
    votes: tuple[InitiativeVote, ...] = ()


@dataclass(frozen=True)
class ClarificationReply:
    """Private owner input. It is never copied into the other agent's context."""

    text: str
    use_in_simulation: bool
    propose_profile_update: bool
    at: str


@dataclass(frozen=True)
class ClarificationRequest:
    request_id: str
    owner_id: str
    event_id: str
    trajectory_id: str
    topic: str
    label: str
    question: str
    status: ClarificationStatus = ClarificationStatus.OPEN
    reply: ClarificationReply | None = None


@dataclass(frozen=True)
class ProfileCandidate:
    candidate_id: str
    owner_id: str
    source_request_id: str
    text: str
    status: CandidateStatus
    created_at: str
    reviewed_by: str = ""
    reviewed_at: str = ""
    applied_to_profile: bool = False


@dataclass(frozen=True)
class PublicMessage:
    message_id: str
    turn: int
    event_id: str
    sender_id: str
    kind: MessageKind
    topic: str
    text: str
    reply_to: str
    created_at: str


@dataclass(frozen=True)
class PublicMessageDraft:
    kind: MessageKind
    topic: str
    text: str
    reply_to: str = ""

    def __post_init__(self) -> None:
        if not self.topic.strip() or not self.text.strip():
            raise ValueError("公开协商消息必须包含主题和内容")


@dataclass(frozen=True)
class OwnerClarification:
    request_id: str
    topic: str
    question: str
    answer: str


@dataclass(frozen=True)
class EpisodeSummary:
    event_id: str
    trajectory_id: str
    kind: str
    applied_rules: tuple[str, ...]
    open_topics: tuple[str, ...]
    aligned_topics: tuple[str, ...]


@dataclass(frozen=True)
class RuleVersion:
    version: int
    title: str
    text: str
    rationale: str
    created_by: str
    created_at: str

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError("规则版本必须从 1 开始")
        if not self.title.strip() or not self.text.strip():
            raise ValueError("规则必须包含标题和正文")


@dataclass(frozen=True)
class RuleApproval:
    actor: str
    version: int
    decision: ApprovalDecision
    note: str
    at: str


@dataclass(frozen=True)
class RuleDraft:
    rule_id: str
    topic: str
    versions: tuple[RuleVersion, ...]
    approvals: tuple[RuleApproval, ...] = ()

    def __post_init__(self) -> None:
        if not self.versions:
            raise ValueError("规则草案至少需要一个版本")
        numbers = [item.version for item in self.versions]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("规则版本必须连续递增")

    @property
    def current(self) -> RuleVersion:
        return self.versions[-1]


@dataclass(frozen=True)
class RuleProposal:
    topic: str
    title: str
    text: str
    rationale: str


@dataclass(frozen=True)
class ConfirmedRule:
    rule_id: str
    topic: str
    version: int
    title: str
    text: str


@dataclass(frozen=True)
class Position:
    topic: str
    label: str
    stance: Stance
    statement: str
    state: PositionState
    evidence_refs: tuple[str, ...] = ()
    rule_refs: tuple[str, ...] = ()
    follow_up: str = ""

    def __post_init__(self) -> None:
        if not self.topic.strip() or not self.label.strip() or not self.statement.strip():
            raise ValueError("公开表达必须包含主题、标签和陈述")
        if self.state in (PositionState.CONFIRMED, PositionState.INFERENCE) and not self.evidence_refs:
            raise ValueError("已确认信息或有限推断必须引用自己的画像记录")
        if self.state is PositionState.CONFIRMED_RULE and not self.rule_refs:
            raise ValueError("规则化表达必须引用已确认规则")
        if self.state is PositionState.UNKNOWN and (self.evidence_refs or self.rule_refs):
            raise ValueError("未知项不能伪装成已有依据")


@dataclass(frozen=True)
class AgentResponse:
    owner_id: str
    event_id: str
    positions: tuple[Position, ...]
    synthetic: bool = True

    def __post_init__(self) -> None:
        if not self.synthetic:
            raise ValueError("v1 只接受离线合成适配器的回答")
        if not self.positions:
            raise ValueError("Agent 必须返回至少一个公开表达")
        topics = [position.topic for position in self.positions]
        if len(topics) != len(set(topics)):
            raise ValueError("同一 Agent 不能重复回答同一主题")


@dataclass(frozen=True)
class AgentContext:
    """Everything one agent may see for one event; private inputs stay owner-scoped."""

    owner_id: str
    profile: SyntheticProfile
    event: SharedEvent
    confirmed_rules: tuple[ConfirmedRule, ...]
    round_kind: str
    round_number: int
    public_history: tuple[EpisodeSummary, ...] = ()
    public_messages: tuple[PublicMessage, ...] = ()
    owner_clarifications: tuple[OwnerClarification, ...] = ()

    def __post_init__(self) -> None:
        if self.profile.owner_id != self.owner_id:
            raise ValueError("Agent 只能接收自己的画像")
        if self.owner_id not in self.event.participants:
            raise ValueError("Agent 不在该事件参与者中")


@dataclass(frozen=True)
class CommunicationItem:
    topic: str
    label: str
    classification: str
    first_view: str
    second_view: str
    needs_conversation: bool
    prompt_to_owners: str


@dataclass(frozen=True)
class AppliedRule:
    rule_id: str
    version: int
    title: str


@dataclass(frozen=True)
class Trajectory:
    trajectory_id: str
    round_number: int
    kind: str
    event_id: str
    responses: tuple[AgentResponse, ...]
    items: tuple[CommunicationItem, ...]
    applied_rules: tuple[AppliedRule, ...]
    created_at: str


@dataclass(frozen=True)
class TrajectoryDelta:
    before_id: str
    after_id: str
    open_before: int
    open_after: int
    aligned_before: int
    aligned_after: int
    remaining_open_topics: tuple[str, ...]
    newly_aligned_topics: tuple[str, ...]


@dataclass(frozen=True)
class ExitRecord:
    actor: str
    reason: str
    at: str


@dataclass(frozen=True)
class AuditEvent:
    sequence: int
    event_type: str
    actor: str
    detail: str
    at: str
