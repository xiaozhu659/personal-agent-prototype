"""Deterministic synthetic fixtures for exercising v1 orchestration."""

from __future__ import annotations

from dataclasses import dataclass, replace

from models import (
    AgentContext,
    AgentResponse,
    CommunicationItem,
    InitiativeProposal,
    MessageKind,
    Position,
    PositionState,
    ProfileRecord,
    PublicMessage,
    PublicMessageDraft,
    RuleProposal,
    SharedEvent,
    Stance,
    SyntheticProfile,
)


@dataclass(frozen=True)
class _DraftPosition:
    topic: str
    label: str
    stance: Stance
    statement: str
    state: PositionState
    evidence_refs: tuple[str, ...] = ()
    follow_up: str = ""


@dataclass(frozen=True)
class SyntheticAgent:
    """Authored offline adapter; it has no model, network or real-person data."""

    owner_id: str
    drafts_by_event: dict[str, tuple[_DraftPosition, ...]]
    authored_messages: dict[str, tuple[PublicMessageDraft, ...]]
    initiative: InitiativeProposal | None = None
    offline_synthetic: bool = True

    def respond(self, context: AgentContext) -> AgentResponse:
        if context.owner_id != self.owner_id:
            raise ValueError("合成 Agent 收到了不属于自己的上下文")
        if not context.profile.synthetic:
            raise ValueError("v1 不能接收真人画像")
        try:
            drafts = self.drafts_by_event[context.event.event_id]
        except KeyError as exc:
            raise ValueError("合成 Agent 没有该事件的 authored 回答") from exc
        by_topic = {rule.topic: rule for rule in context.confirmed_rules}
        output: list[Position] = []
        for draft in drafts:
            rule = by_topic.get(draft.topic)
            if rule is None:
                output.append(
                    Position(
                        draft.topic,
                        draft.label,
                        draft.stance,
                        draft.statement,
                        draft.state,
                        draft.evidence_refs,
                        follow_up=draft.follow_up,
                    )
                )
                continue
            output.append(
                Position(
                    topic=draft.topic,
                    label=draft.label,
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

    def negotiate(self, context: AgentContext) -> tuple[PublicMessageDraft, ...]:
        """Send authored public turns plus explicitly simulation-scoped owner input."""
        if context.owner_id != self.owner_id or context.round_kind != "negotiation":
            raise ValueError("合成 Agent 只处理自己的公开协商回合")
        drafts: list[PublicMessageDraft] = []
        for clarification in context.owner_clarifications:
            drafts.append(
                PublicMessageDraft(
                    kind=MessageKind.CLARIFICATION,
                    topic=clarification.topic,
                    text=(
                        "我本人的补充已明确允许用于本轮模拟："
                        f"{clarification.answer}"
                    ),
                )
            )
        authored = self.authored_messages.get(context.event.event_id, ())
        other_messages = [
            item for item in context.public_messages if item.sender_id != self.owner_id
        ]
        for draft in authored:
            if other_messages and draft.kind is MessageKind.PROPOSAL:
                latest = other_messages[-1]
                drafts.append(
                    PublicMessageDraft(
                        kind=MessageKind.RESPONSE,
                        topic=draft.topic,
                        text=(
                            f"我听到了对方关于「{draft.topic}」的公开表达。"
                            f"{draft.text}"
                        ),
                        reply_to=latest.message_id,
                    )
                )
            else:
                drafts.append(draft)
        return tuple(drafts)


class SyntheticCoordinator:
    """Authored rule-draft fixture. It receives only public summaries and messages."""

    def __init__(self, proposals: tuple[RuleProposal, ...]) -> None:
        self._proposals = proposals

    def propose(
        self,
        event: SharedEvent,
        items: tuple[CommunicationItem, ...],
        messages: tuple[PublicMessage, ...],
    ) -> tuple[RuleProposal, ...]:
        if event.event_id != "synthetic-dorm-friday-movie":
            return ()
        available = {item.topic: item for item in items}
        suffix = "；已参考双方公开协商消息" if messages else ""
        return tuple(
            replace(
                proposal,
                rationale=proposal.rationale + suffix,
            )
            for proposal in self._proposals
            if proposal.topic in available and available[proposal.topic].needs_conversation
        )


def build_demo_fixtures() -> tuple[
    tuple[SyntheticProfile, SyntheticProfile],
    tuple[SharedEvent, SharedEvent],
    dict[str, SyntheticAgent],
    SyntheticCoordinator,
]:
    """Return a two-person, two-event synthetic dorm timeline."""
    lin = SyntheticProfile(
        owner_id="synthetic-lin",
        display_name="林（合成）",
        records=(
            ProfileRecord(
                "lin-p1",
                "合成记录：有早课的晚上，希望 23:00 前结束集体活动并恢复安静。",
            ),
            ProfileRecord(
                "lin-p2",
                "合成记录：可以提前商量访客安排，不喜欢临时且没有结束时间的安排。",
            ),
            ProfileRecord(
                "lin-p3",
                "合成记录：同住空间里涉及多人的安排，应先说明再决定。",
            ),
        ),
    )
    zhou = SyntheticProfile(
        owner_id="synthetic-zhou",
        display_name="周（合成）",
        records=(
            ProfileRecord("zhou-p1", "合成记录：周末愿意在宿舍和熟人看电影。"),
            ProfileRecord("zhou-p2", "合成记录：邀请别人来宿舍前，习惯先问室友是否方便。"),
            ProfileRecord(
                "zhou-p3",
                "合成记录：没有说明过电影音量、具体结束时间或每周频率。",
            ),
        ),
    )
    movie_event = SharedEvent(
        event_id="synthetic-dorm-friday-movie",
        title="周五晚间的电影与访客想法",
        description=(
            "周五晚上，周（合成）想在宿舍邀请一位熟悉的访客一起看电影，"
            "并提到可能看到 23:30。林（合成）第二天早上有课。"
            "房间是共用空间；两位本人都还没有答应这个安排。"
        ),
        participants=("synthetic-lin", "synthetic-zhou"),
    )
    cleanup_event = SharedEvent(
        event_id="synthetic-dorm-next-morning-cleanup",
        title="次日早晨的收尾与访客物品",
        description=(
            "上一晚的访客已经离开。公共桌上留下了杯子、零食袋和访客落下的一把伞。"
            "两位本人都没有事先约定这些物品由谁收、何时收、是否联系访客。"
            "已确认的观影规则仍然有效；新出现的收尾问题需要重新判断。"
        ),
        participants=("synthetic-lin", "synthetic-zhou"),
    )
    lin_agent = SyntheticAgent(
        owner_id="synthetic-lin",
        drafts_by_event={
            movie_event.event_id: (
                _DraftPosition(
                    "quiet_after_movie",
                    "散场后的安静",
                    Stance.CONCERN,
                    "如果电影拖到很晚，散场后的声音可能影响我第二天上课。我希望先把安静时间说清楚。",
                    PositionState.INFERENCE,
                    ("lin-p1",),
                    "能不能先把散场和恢复安静的时间定下来？",
                ),
                _DraftPosition(
                    "movie_end",
                    "电影结束时间",
                    Stance.CONDITIONAL,
                    "如果第二天有早课，我倾向于在 22:30 左右结束；这只是依据我的睡眠需要作出的判断。",
                    PositionState.INFERENCE,
                    ("lin-p1",),
                    "周能接受在有早课的晚上提前结束吗？",
                ),
                _DraftPosition(
                    "visit_process",
                    "访客安排方式",
                    Stance.SUPPORT,
                    "多人共用空间里有访客安排时，我希望先说明情况，再一起决定。",
                    PositionState.CONFIRMED,
                    ("lin-p2", "lin-p3"),
                ),
                _DraftPosition(
                    "invite_scope",
                    "这次访客的范围",
                    Stance.UNSURE,
                    "我还没有确认过这一次是否愿意接待访客，不能替自己先答应。",
                    PositionState.UNKNOWN,
                    follow_up="先说明来访人数、时段和离开时间，再由我本人决定。",
                ),
            ),
            cleanup_event.event_id: (
                _DraftPosition(
                    "movie_end",
                    "上次确认的观影时间",
                    Stance.CONDITIONAL,
                    "上次讨论过有早课时提前结束，但还没有形成双方规则。",
                    PositionState.INFERENCE,
                    ("lin-p1",),
                ),
                _DraftPosition(
                    "post_movie_cleanup",
                    "访客离开后的公共桌面",
                    Stance.UNSURE,
                    "我没有确认过访客离开后公共桌面默认由谁恢复。",
                    PositionState.UNKNOWN,
                    follow_up="杯子、零食袋和公共桌面应由谁在什么时候收好？",
                ),
                _DraftPosition(
                    "lost_property",
                    "访客遗落的雨伞",
                    Stance.CONCERN,
                    "发现别人的物品时，不应自行丢掉或长期占用；我还不清楚该由谁联系访客。",
                    PositionState.INFERENCE,
                    ("lin-p3",),
                    "先由邀请访客的一方联系，还是先放回明确位置？",
                ),
            ),
        },
        authored_messages={
            movie_event.event_id: (
                PublicMessageDraft(
                    MessageKind.CONCERN,
                    "movie_end",
                    "如果第二天有早课，我希望先确认结束时间，不想把“看到很晚”当作默认安排。",
                ),
            ),
            cleanup_event.event_id: (),
        },
    )
    zhou_agent = SyntheticAgent(
        owner_id="synthetic-zhou",
        drafts_by_event={
            movie_event.event_id: (
                _DraftPosition(
                    "quiet_after_movie",
                    "散场后的安静",
                    Stance.UNSURE,
                    "我不清楚自己晚上对安静的具体要求，也不能替林决定。",
                    PositionState.UNKNOWN,
                    follow_up="林希望散场后具体安静到什么程度？",
                ),
                _DraftPosition(
                    "movie_end",
                    "电影结束时间",
                    Stance.CONDITIONAL,
                    "周末我愿意一起看电影，但 23:30 只是想法，不是我确认过的固定结束时间。",
                    PositionState.CONFIRMED,
                    ("zhou-p1",),
                    "如果第二天有人有早课，是否把结束时间和例外写清楚？",
                ),
                _DraftPosition(
                    "visit_process",
                    "访客安排方式",
                    Stance.SUPPORT,
                    "邀请别人来宿舍前，我会先问在场室友是否方便。",
                    PositionState.CONFIRMED,
                    ("zhou-p2",),
                ),
                _DraftPosition(
                    "invite_scope",
                    "这次访客的范围",
                    Stance.UNSURE,
                    "我还没得到室友对这次访客的确认，也没说明过频率。",
                    PositionState.UNKNOWN,
                    follow_up="可以先按人数、开始和离开时间逐项确认吗？",
                ),
            ),
            cleanup_event.event_id: (
                _DraftPosition(
                    "movie_end",
                    "上次确认的观影时间",
                    Stance.CONDITIONAL,
                    "上次讨论过周末可以看电影，但具体结束时间尚未形成规则。",
                    PositionState.CONFIRMED,
                    ("zhou-p1",),
                ),
                _DraftPosition(
                    "post_movie_cleanup",
                    "访客离开后的公共桌面",
                    Stance.UNSURE,
                    "我没有确认过是否默认由邀请访客的人独自收尾。",
                    PositionState.UNKNOWN,
                    follow_up="邀请访客的一方应承担哪些收尾，公共物品又该怎么处理？",
                ),
                _DraftPosition(
                    "lost_property",
                    "访客遗落的雨伞",
                    Stance.CONCERN,
                    "如果访客遗落物品，我希望先告诉本人并留出取回时间，不擅自丢掉。",
                    PositionState.INFERENCE,
                    ("zhou-p2",),
                ),
            ),
        },
        authored_messages={
            movie_event.event_id: (
                PublicMessageDraft(
                    MessageKind.PROPOSAL,
                    "movie_end",
                    "是否可以把有早课的晚上约定在 22:30 前结束，其他晚上当次再商量？",
                ),
                PublicMessageDraft(
                    MessageKind.QUESTION,
                    "quiet_after_movie",
                    "散场后你希望安静到哪种程度，是停止播放还是连收拾声音也要降低？",
                ),
            ),
            cleanup_event.event_id: (),
        },
        initiative=InitiativeProposal(
            owner_id="synthetic-zhou",
            title="先预演一次观影访客安排及其次日收尾",
            reason=(
                "我的合成画像只说明周末愿意看电影和邀请前先询问，"
                "并不足以判断访客时长、结束后安静和遗留物处理，因此想先在模拟里问清楚。"
            ),
            event_ids=(movie_event.event_id, cleanup_event.event_id),
        ),
    )
    coordinator = SyntheticCoordinator(
        proposals=(
            RuleProposal(
                topic="movie_end",
                title="有早课时的观影结束安排",
                text=(
                    "若次日有早课，宿舍集体观影应在 22:30 前结束并恢复安静；"
                    "若次日无早课，当次另行商量，不从本次推演推定长期规则。"
                ),
                rationale="合成协调器结合双方公开立场与协商消息给出的草案",
            ),
            RuleProposal(
                topic="invite_scope",
                title="非室友来访前的逐项确认",
                text=(
                    "邀请非室友进入宿舍前，先说明来访人数、时段和离开时间，"
                    "并由在场每位室友针对这一次确认；本次确认不授权以后自动来访。"
                ),
                rationale="合成协调器结合双方公开立场与澄清给出的草案",
            ),
        )
    )
    return (
        (lin, zhou),
        (movie_event, cleanup_event),
        {lin.owner_id: lin_agent, zhou.owner_id: zhou_agent},
        coordinator,
    )
