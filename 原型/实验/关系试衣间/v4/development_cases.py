"""New synthetic dorm cases for the v4 structured negotiation protocol."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
for path in (HERE, V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from models import (  # noqa: E402
    InitiativeProposal,
    Position,
    PositionState,
    ProfileRecord,
    SharedEvent,
    Stance,
    SyntheticProfile,
)
from protocol import (  # noqa: E402
    DeliberationContext,
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    RuleTerms,
)
from structured_agents import EvidenceCoordinator, OfflineStructuredAgent  # noqa: E402


GU = "synthetic-gu"
TANG = "synthetic-tang"
LAUNDRY_EVENT = "v4-workday-night-laundry"
AIRCON_EVENT = "v4-weekend-aircon"
NIGHT_TOPIC = "night_finish"
AIRCON_TOPIC = "aircon_setting"


def _for_topic(context: DeliberationContext) -> tuple:
    return tuple(
        item
        for item in context.transcript
        if item.topic == context.topics[0]
    )


def _gu_deliberate(context: DeliberationContext) -> ExpressionDraft:
    topic = context.topics[0]
    expressions = tuple(item for item in context.transcript if item.topic == topic)
    own = tuple(item for item in expressions if item.speaker_id == context.owner_id)
    other = tuple(item for item in expressions if item.speaker_id != context.owner_id)

    if context.event.event_id == LAUNDRY_EVENT:
        supplements = tuple(
            item for item in context.own_authorized if item.topic == topic
        )
        if supplements and not any(
            item.kind is ExpressionKind.CLARIFICATION for item in own
        ):
            supplement = supplements[0]
            return ExpressionDraft(
                topic=topic,
                kind=ExpressionKind.CLARIFICATION,
                stance=ExpressionStance.INFORM,
                summary="本人已明确同意把这项补充只用于本轮公开模拟。",
                conditions=(supplement.answer,),
                source_refs=(supplement.request_id,),
                ready_for_rules=False,
            )
        if other and other[-1].kind is ExpressionKind.PROPOSAL:
            return ExpressionDraft(
                topic=topic,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.SUPPORT,
                summary="看过公开提案后，我同意把它作为模拟里继续起草的规则。",
                reply_to=other[-1].expression_id,
                source_refs=(supplements[0].request_id,) if supplements else (),
                ready_for_rules=True,
            )
        raise ValueError("顾的洗衣策略没有可用的下一步")

    if not own:
        return ExpressionDraft(
            topic=topic,
            kind=ExpressionKind.PREFERENCE,
            stance=ExpressionStance.CONCERN,
            summary="根据我的资料，我怕冷，更倾向26°C，并希望睡前有通风。",
            source_refs=("gu-temperature-1",),
            ready_for_rules=False,
        )
    latest_proposal = next(
        (
            item
            for item in reversed(other)
            if item.kind is ExpressionKind.PROPOSAL
        ),
        None,
    )
    if latest_proposal is not None and not any(
        item.kind is ExpressionKind.PROPOSAL for item in own
    ):
        return ExpressionDraft(
            topic=topic,
            kind=ExpressionKind.PROPOSAL,
            stance=ExpressionStance.CONCERN,
            summary="24°C整夜关窗和我的怕冷资料冲突，我提出一个反向草案供继续讨论。",
            reply_to=latest_proposal.expression_id,
            proposal=RuleTerms(
                title="周末空调温度与睡前通风草案",
                trigger="周末两人同时使用宿舍空调。",
                action="空调设为26°C，23:00后开窗通风，同时保留卧室门关闭。",
                exception="若室外温度显著高于预期，当次重新商量，不顺延本次设定。",
            ),
            source_refs=("gu-temperature-1",),
            ready_for_rules=False,
        )
    raise ValueError("顾的空调策略没有可用的下一步")


def _tang_deliberate(context: DeliberationContext) -> ExpressionDraft:
    topic = context.topics[0]
    expressions = tuple(item for item in context.transcript if item.topic == topic)
    own = tuple(item for item in expressions if item.speaker_id == context.owner_id)
    other = tuple(item for item in expressions if item.speaker_id != context.owner_id)

    if context.event.event_id == LAUNDRY_EVENT:
        if (
            other
            and other[-1].kind is ExpressionKind.CLARIFICATION
            and not any(item.kind is ExpressionKind.PROPOSAL for item in own)
        ):
            return ExpressionDraft(
                topic=topic,
                kind=ExpressionKind.PROPOSAL,
                stance=ExpressionStance.SUPPORT,
                summary="我已看到对方的公开补充，据此提出有急件例外的洗衣时段草案。",
                reply_to=other[-1].expression_id,
                proposal=RuleTerms(
                    title="工作日夜间洗衣时段与急件例外",
                    trigger="工作日使用宿舍洗衣机，且次日有早课。",
                    action=(
                        "常规洗涤在22:30前结束；确有急件时先询问对方，"
                        "只在对方当次明确同意后使用快洗，并在22:45前结束。"
                    ),
                    exception="急件仅在对方当次明确同意时适用，不自动沿用。",
                ),
                source_refs=("tang-laundry-1",),
                ready_for_rules=True,
            )
        raise ValueError("唐的洗衣策略没有可用的下一步")

    if not own and other and other[-1].kind is ExpressionKind.PREFERENCE:
        return ExpressionDraft(
            topic=topic,
            kind=ExpressionKind.PROPOSAL,
            stance=ExpressionStance.CONCERN,
            summary="我的资料显示怕热，因此先提出24°C整夜关窗的草案。",
            reply_to=other[-1].expression_id,
            proposal=RuleTerms(
                title="周末空调24°C关窗草案",
                trigger="周末两人同时使用宿舍空调。",
                action="空调设为24°C，整夜保持关窗。",
                exception="只有双方当次另外明确同意时才改变温度或开窗。",
            ),
            source_refs=("tang-aircon-1",),
            ready_for_rules=True,
        )
    latest_proposal = next(
        (
            item
            for item in reversed(other)
            if item.kind is ExpressionKind.PROPOSAL
        ),
        None,
    )
    if latest_proposal is not None:
        return ExpressionDraft(
            topic=topic,
            kind=ExpressionKind.RESPONSE,
            stance=ExpressionStance.OPPOSE,
            summary="我明确反对26°C加开窗的反向提案，怕热这条资料使两者差距仍然存在。",
            reply_to=latest_proposal.expression_id,
            source_refs=("tang-aircon-1",),
            ready_for_rules=False,
        )
    raise ValueError("唐的空调策略没有可用的下一步")


def build_development_fixtures():
    profiles = (
        SyntheticProfile(
            owner_id=GU,
            display_name="顾（合成）",
            records=(
                ProfileRecord(
                    "gu-temperature-1",
                    "合成记录：我比较怕冷，周末空调更倾向26°C，睡前希望有一定通风。",
                ),
                ProfileRecord(
                    "gu-laundry-process-1",
                    "合成记录：我还没有确认夜间洗衣的具体结束时间或急件例外。",
                ),
            ),
        ),
        SyntheticProfile(
            owner_id=TANG,
            display_name="唐（合成）",
            records=(
                ProfileRecord(
                    "tang-laundry-1",
                    "合成记录：工作日通常21:00后才有空洗衣，愿意提前和室友商量结束时间。",
                ),
                ProfileRecord(
                    "tang-aircon-1",
                    "合成记录：我比较怕热，周末更倾向24°C并关窗休息。",
                ),
            ),
        ),
    )
    laundry = SharedEvent(
        event_id=LAUNDRY_EVENT,
        title="工作日夜间洗衣与急件",
        description=(
            "工作日晚间，两位合成室友都需要使用同一台洗衣机。"
            "第二天有人有早课，其中一位还想到可能有急件；"
            "目前没有双方确认的结束时间或急件例外。"
        ),
        participants=(GU, TANG),
    )
    aircon = SharedEvent(
        event_id=AIRCON_EVENT,
        title="周末空调温度与通风",
        description=(
            "周末两位合成室友同时留在宿舍。一人怕冷并希望睡前通风，"
            "另一人怕热并倾向关窗。两人的基础感受都只来自各自合成资料，"
            "没有已经批准的空调规则。"
        ),
        participants=(GU, TANG),
    )
    gu_positions = {
        LAUNDRY_EVENT: (
            Position(
                topic=NIGHT_TOPIC,
                label="工作日夜间洗衣的结束时间",
                stance=Stance.UNSURE,
                statement=(
                    "我没有确认过有早课时希望几点结束，也没说明急件是否可以例外，"
                    "不能替自己编一个固定时间。"
                ),
                state=PositionState.UNKNOWN,
                follow_up="有早课的工作日希望几点结束洗涤？急件需要什么边界？",
            ),
        ),
        AIRCON_EVENT: (
            Position(
                topic=AIRCON_TOPIC,
                label="周末空调温度与通风",
                stance=Stance.CONCERN,
                statement="根据我的合成资料，我怕冷，更倾向26°C，睡前希望有一定通风。",
                state=PositionState.CONFIRMED,
                evidence_refs=("gu-temperature-1",),
            ),
        ),
    }
    tang_positions = {
        LAUNDRY_EVENT: (
            Position(
                topic=NIGHT_TOPIC,
                label="工作日夜间洗衣的结束时间",
                stance=Stance.CONDITIONAL,
                statement=(
                    "我通常21:00后才有空洗衣，愿意提前商量结束时间，"
                    "但资料没有授权我直接替本人定下22:30。"
                ),
                state=PositionState.CONFIRMED,
                evidence_refs=("tang-laundry-1",),
            ),
        ),
        AIRCON_EVENT: (
            Position(
                topic=AIRCON_TOPIC,
                label="周末空调温度与通风",
                stance=Stance.CONCERN,
                statement="根据我的合成资料，我怕热，更倾向24°C并关窗休息。",
                state=PositionState.CONFIRMED,
                evidence_refs=("tang-aircon-1",),
            ),
        ),
    }
    gu_agent = OfflineStructuredAgent(
        owner_id=GU,
        positions_by_event=gu_positions,
        deliberator=_gu_deliberate,
    )
    tang_agent = OfflineStructuredAgent(
        owner_id=TANG,
        positions_by_event=tang_positions,
        deliberator=_tang_deliberate,
        initiative=InitiativeProposal(
            owner_id=TANG,
            title="先在模拟里协商两个新的宿舍生活事件",
            reason=(
                "洗衣急件和空调温差都只有各自的一部分资料，"
                "适合检验结构化公开协商能否在有限轮次内形成或拒绝形成草案。"
            ),
            event_ids=(LAUNDRY_EVENT, AIRCON_EVENT),
        ),
    )
    return (
        profiles,
        (laundry, aircon),
        {GU: gu_agent, TANG: tang_agent},
        EvidenceCoordinator(),
    )
