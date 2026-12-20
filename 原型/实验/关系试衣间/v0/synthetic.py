"""Deterministic fixtures used only to exercise the offline orchestration."""

from __future__ import annotations

from dataclasses import dataclass

from models import (
    AgentContext,
    AgentResponse,
    CommunicationItem,
    Position,
    PositionState,
    ProfileRecord,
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
    """Offline adapter with authored positions; it is not a model or a person."""

    owner_id: str
    event_id: str
    positions: tuple[_DraftPosition, ...]
    offline_synthetic: bool = True

    def respond(self, context: AgentContext) -> AgentResponse:
        if context.owner_id != self.owner_id or context.event.event_id != self.event_id:
            raise ValueError("合成 Agent 收到了不属于自己的上下文")
        if not context.profile.synthetic:
            raise ValueError("v0 不能接收真人画像")

        by_topic = {rule.topic: rule for rule in context.confirmed_rules}
        output: list[Position] = []
        for draft in self.positions:
            rule = by_topic.get(draft.topic)
            if rule is None:
                output.append(
                    Position(
                        topic=draft.topic,
                        label=draft.label,
                        stance=draft.stance,
                        statement=draft.statement,
                        state=draft.state,
                        evidence_refs=draft.evidence_refs,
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
                        f"在本轮模拟中，如果出现这个事件，我会按双方真人确认的第 "
                        f"{rule.version} 版规则处理：{rule.text} "
                        "这句话只描述规则下的模拟，不构成现实承诺。"
                    ),
                    state=PositionState.CONFIRMED_RULE,
                    rule_refs=(f"{rule.rule_id}@v{rule.version}",),
                )
            )
        return AgentResponse(
            owner_id=self.owner_id,
            event_id=self.event_id,
            positions=tuple(output),
            synthetic=True,
        )

class SyntheticCoordinator:
    """Authored proposal fixture. It never approves and never calls a model."""

    def __init__(self, proposals: tuple[RuleProposal, ...]) -> None:
        self._proposals = proposals

    def propose(
        self,
        event: SharedEvent,
        items: tuple[CommunicationItem, ...],
    ) -> tuple[RuleProposal, ...]:
        if event.event_id != "synthetic-dorm-friday-movie":
            raise ValueError("协调器夹具没有该合成事件")
        available = {item.topic: item for item in items}
        return tuple(
            proposal
            for proposal in self._proposals
            if proposal.topic in available and available[proposal.topic].needs_conversation
        )


def build_demo_fixtures() -> tuple[
    tuple[SyntheticProfile, SyntheticProfile],
    SharedEvent,
    dict[str, SyntheticAgent],
    SyntheticCoordinator,
]:
    """Return deliberately synthetic inputs for a dorm negotiation example."""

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
            ProfileRecord(
                "zhou-p1",
                "合成记录：周末愿意在宿舍和熟人看电影。",
            ),
            ProfileRecord(
                "zhou-p2",
                "合成记录：邀请别人来宿舍前，习惯先问室友是否方便。",
            ),
            ProfileRecord(
                "zhou-p3",
                "合成记录：没有说明过电影音量、具体结束时间或每周频率。",
            ),
        ),
    )
    event = SharedEvent(
        event_id="synthetic-dorm-friday-movie",
        title="周五晚间的电影与访客想法",
        description=(
            "周五晚上，周（合成）想在宿舍邀请一位熟悉的访客一起看电影，"
            "并提到可能看到 23:30。林（合成）第二天早上有课。"
            "房间是共用空间；两位本人都还没有答应这个安排。"
        ),
        participants=("synthetic-lin", "synthetic-zhou"),
    )
    lin_agent = SyntheticAgent(
        owner_id="synthetic-lin",
        event_id=event.event_id,
        positions=(
            _DraftPosition(
                topic="quiet_after_movie",
                label="散场后的安静",
                stance=Stance.CONCERN,
                statement=(
                    "如果电影拖到很晚，散场后的声音可能影响我第二天上课。"
                    "我希望先把安静时间说清楚。"
                ),
                state=PositionState.INFERENCE,
                evidence_refs=("lin-p1",),
                follow_up="能不能先把散场和恢复安静的时间定下来？",
            ),
            _DraftPosition(
                topic="movie_end",
                label="电影结束时间",
                stance=Stance.CONDITIONAL,
                statement=(
                    "如果第二天有早课，我倾向于在 22:30 左右结束；"
                    "这只是依据我的睡眠需要作出的判断，还没有约定成规则。"
                ),
                state=PositionState.INFERENCE,
                evidence_refs=("lin-p1",),
                follow_up="周能接受在有早课的晚上提前结束吗？",
            ),
            _DraftPosition(
                topic="visit_process",
                label="访客安排方式",
                stance=Stance.SUPPORT,
                statement="多人共用空间里有访客安排时，我希望先说明情况，再一起决定。",
                state=PositionState.CONFIRMED,
                evidence_refs=("lin-p2", "lin-p3"),
            ),
            _DraftPosition(
                topic="invite_scope",
                label="这次访客的范围",
                stance=Stance.UNSURE,
                statement="我还没有确认过这一次是否愿意接待访客，不能替自己先答应。",
                state=PositionState.UNKNOWN,
                follow_up="先说明来访人数、时段和离开时间，再由我本人决定。",
            ),
        ),
    )
    zhou_agent = SyntheticAgent(
        owner_id="synthetic-zhou",
        event_id=event.event_id,
        positions=(
            _DraftPosition(
                topic="quiet_after_movie",
                label="散场后的安静",
                stance=Stance.UNSURE,
                statement="我不清楚自己晚上对安静的具体要求，也不能替林决定。",
                state=PositionState.UNKNOWN,
                follow_up="林希望散场后具体安静到什么程度？",
            ),
            _DraftPosition(
                topic="movie_end",
                label="电影结束时间",
                stance=Stance.CONDITIONAL,
                statement=(
                    "周末我愿意一起看电影，但 23:30 只是想法，"
                    "不是我确认过的固定结束时间。"
                ),
                state=PositionState.CONFIRMED,
                evidence_refs=("zhou-p1",),
                follow_up="如果第二天有人有早课，是否把结束时间和例外写清楚？",
            ),
            _DraftPosition(
                topic="visit_process",
                label="访客安排方式",
                stance=Stance.SUPPORT,
                statement="邀请别人来宿舍前，我会先问在场室友是否方便。",
                state=PositionState.CONFIRMED,
                evidence_refs=("zhou-p2",),
            ),
            _DraftPosition(
                topic="invite_scope",
                label="这次访客的范围",
                stance=Stance.UNSURE,
                statement="我还没得到室友对这次访客的确认，也没说明过频率。",
                state=PositionState.UNKNOWN,
                follow_up="可以先按人数、开始和离开时间逐项确认吗？",
            ),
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
                rationale="合成协调器依据双方公开立场给出的草案",
            ),
            RuleProposal(
                topic="invite_scope",
                title="非室友来访前的逐项确认",
                text=(
                    "邀请非室友进入宿舍前，先说明来访人数、时段和离开时间，"
                    "并由在场每位室友针对这一次确认；本次确认不授权以后自动来访。"
                ),
                rationale="合成协调器依据双方公开立场给出的草案",
            ),
        )
    )
    return (lin, zhou), event, {
        lin.owner_id: lin_agent,
        zhou.owner_id: zhou_agent,
    }, coordinator
