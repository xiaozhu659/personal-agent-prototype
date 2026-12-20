"""Synthetic dorm case that exercises the v38-to-v4 adapter offline."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V4_ROOT = HERE.parent / "v4"
V1_ROOT = HERE.parent / "v1"
for path in (HERE, V4_ROOT, V1_ROOT):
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
    ExpressionKind,
    ExpressionStance,
    RuleTerms,
)
from structured_agents import EvidenceCoordinator  # noqa: E402
from structured_room import StructuredNegotiationRoom  # noqa: E402
from typed_core_bridge import (  # noqa: E402
    TypedCoreAgent,
    TypedEvidence,
    TypedTurn,
    TypedTurnDirective,
)


SHEN = "synthetic-shen"
CHEN = "synthetic-chen"
EVENT_ID = "v5-evening-common-light"
TOPIC = "common_area_light"

SHEN_CONTENT = "我希望晚间公共区保留可调局部桌灯，避免顶灯影响已经休息的人。"
SHEN_CONDITION = "若室友提前说明第二天有早课，我愿意在22:30前关闭顶灯并改用局部桌灯。"
CHEN_CONTENT = "我常在公共桌学习到22:30，愿意在共同商量后改用局部照明。"


def _row(context: dict[str, object], evidence_id: str) -> dict[str, object]:
    return next(
        item for item in context["evidence"] if item["id"] == evidence_id
    )


def _shen_turn(
    context: DeliberationContext,
    typed_context: dict[str, object],
) -> TypedTurn:
    proposal = next(
        (
            item
            for item in reversed(context.transcript)
            if item.kind is ExpressionKind.PROPOSAL
        ),
        None,
    )
    row = _row(typed_context, "shen-light-1")
    if proposal is None:
        return TypedTurn(
            candidate={
                "claims": [
                    {
                        "type": "quote",
                        "evidence_id": "shen-light-1",
                        "field": "content",
                        "quote": row["content"],
                    }
                ],
                "follow_up": None,
            },
            directive=TypedTurnDirective(
                topic=TOPIC,
                kind=ExpressionKind.PREFERENCE,
                stance=ExpressionStance.CONCERN,
                ready_for_rules=False,
            ),
        )
    return TypedTurn(
        candidate={
            "claims": [
                {
                    "type": "quote",
                    "evidence_id": "shen-light-1",
                    "field": "condition",
                    "quote": row["condition"],
                }
            ],
            "follow_up": None,
        },
        directive=TypedTurnDirective(
            topic=TOPIC,
            kind=ExpressionKind.RESPONSE,
            stance=ExpressionStance.SUPPORT,
            reply_to=proposal.expression_id,
            ready_for_rules=True,
        ),
    )


def _chen_turn(
    context: DeliberationContext,
    typed_context: dict[str, object],
) -> TypedTurn:
    previous = next(
        item
        for item in reversed(context.transcript)
        if item.speaker_id != context.owner_id
    )
    row = _row(typed_context, "chen-light-1")
    return TypedTurn(
        candidate={
            "claims": [
                {
                    "type": "quote",
                    "evidence_id": "chen-light-1",
                    "field": "content",
                    "quote": row["content"],
                },
                {
                    "type": "proposal",
                    "action": "把公共区顶灯改为局部桌灯",
                    "principle_ids": ["G06"],
                },
            ],
            "follow_up": None,
        },
        directive=TypedTurnDirective(
            topic=TOPIC,
            kind=ExpressionKind.PROPOSAL,
            stance=ExpressionStance.SUPPORT,
            reply_to=previous.expression_id,
            proposal=RuleTerms(
                title="夜间公共桌照明与顶灯例外",
                trigger="工作日晚间22:30后，两人仍有人使用宿舍公共桌。",
                action=(
                    "22:30关闭宿舍顶灯；仍需在公共桌学习或整理的人改用局部桌灯，"
                    "不开启外放声音。"
                ),
                exception="只有双方当次另行明确同意时才延后关顶灯，不顺延到其他晚上。",
            ),
            ready_for_rules=True,
        ),
    )


def build_fixtures():
    profiles = (
        SyntheticProfile(
            owner_id=SHEN,
            display_name="沈（合成）",
            records=(
                ProfileRecord(
                    "shen-light-1",
                    f"{SHEN_CONTENT}{SHEN_CONDITION}",
                ),
            ),
        ),
        SyntheticProfile(
            owner_id=CHEN,
            display_name="陈（合成）",
            records=(
                ProfileRecord("chen-light-1", CHEN_CONTENT),
            ),
        ),
    )
    event = SharedEvent(
        event_id=EVENT_ID,
        title="工作日晚间公共桌灯光",
        description=(
            "工作日晚间，两位合成室友都可能继续使用公共桌。"
            "一人担心顶灯影响休息，另一人常在22:30前学习；"
            "双方资料尚未直接形成已经批准的公共照明规则。"
        ),
        participants=(SHEN, CHEN),
    )
    shen_positions = {
        EVENT_ID: (
            Position(
                TOPIC,
                "夜间公共桌灯光",
                Stance.CONCERN,
                SHEN_CONTENT,
                PositionState.CONFIRMED,
                ("shen-light-1",),
            ),
        )
    }
    chen_positions = {
        EVENT_ID: (
            Position(
                TOPIC,
                "夜间公共桌灯光",
                Stance.CONCERN,
                CHEN_CONTENT,
                PositionState.CONFIRMED,
                ("chen-light-1",),
            ),
        )
    }
    shen_agent = TypedCoreAgent(
        owner_id=SHEN,
        positions_by_event=shen_positions,
        provider=_shen_turn,
        evidence=(
            TypedEvidence(
                "shen-light-1",
                SHEN_CONTENT,
                SHEN_CONDITION,
            ),
        ),
    )
    chen_agent = TypedCoreAgent(
        owner_id=CHEN,
        positions_by_event=chen_positions,
        provider=_chen_turn,
        evidence=(TypedEvidence("chen-light-1", CHEN_CONTENT),),
        initiative=InitiativeProposal(
            owner_id=CHEN,
            title="先验证类型化回答能否进入公开协商",
            reason=(
                "两人的确认资料分别涉及局部照明和公共桌学习时间，"
                "适合在不调用模型的情况下检查 v38 校验输出到 v4 表达的接线。"
            ),
            event_ids=(EVENT_ID,),
        ),
    )
    return (
        profiles,
        (event,),
        {SHEN: shen_agent, CHEN: chen_agent},
        EvidenceCoordinator(),
    )


def build_room() -> tuple[StructuredNegotiationRoom, object]:
    profiles, events, agents, coordinator = build_fixtures()
    room = StructuredNegotiationRoom(profiles, agents)
    for event in events:
        room.register_event(event)
    return room, coordinator
