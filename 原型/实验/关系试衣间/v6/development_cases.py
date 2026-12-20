"""New synthetic power-strip case for the unified v6 turn contract."""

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
from protocol import DeliberationContext  # noqa: E402
from structured_agents import EvidenceCoordinator  # noqa: E402
from structured_room import StructuredNegotiationRoom  # noqa: E402
from typed_turn_agent import OwnerEvidence, UnifiedTurnAgent  # noqa: E402


XU = "synthetic-xu"
LU = "synthetic-lu"
EVENT_ID = "v6-common-power-strip"
TOPIC = "power_strip_use"

XU_CONTENT = "我担心公共插线板同时接入多个大功率充电器会过热。"
XU_CONDITION = (
    "若只剩一台笔记本电脑需要充电，我愿意让它使用到23:00，"
    "23:00后由最后使用者拔掉。"
)
LU_CONTENT = "我常在公共桌给笔记本电脑充电到23:00。"


def _row(context: dict[str, object], evidence_id: str) -> dict[str, object]:
    return next(
        item for item in context["evidence"] if item["id"] == evidence_id
    )


def _xu_turn(
    context: DeliberationContext,
    typed_context: dict[str, object],
) -> dict[str, object]:
    proposal = next(
        (
            item
            for item in reversed(context.transcript)
            if item.kind.value == "proposal"
        ),
        None,
    )
    row = _row(typed_context, "xu-power-1")
    if proposal is None:
        return {
            "claims": [
                {
                    "type": "quote",
                    "evidence_id": "xu-power-1",
                    "field": "content",
                    "quote": row["content"],
                }
            ],
            "follow_up": None,
            "turn": {
                "topic": TOPIC,
                "kind": "preference",
                "stance": "concern",
                "reply_to": "",
                "ready_for_rules": False,
                "terms": None,
            },
        }
    return {
        "claims": [
            {
                "type": "quote",
                "evidence_id": "xu-power-1",
                "field": "condition",
                "quote": row["condition"],
            }
        ],
        "follow_up": None,
        "turn": {
            "topic": TOPIC,
            "kind": "response",
            "stance": "support",
            "reply_to": proposal.expression_id,
            "ready_for_rules": True,
            "terms": None,
        },
    }


def _lu_turn(
    context: DeliberationContext,
    typed_context: dict[str, object],
) -> dict[str, object]:
    previous = next(
        item
        for item in reversed(context.transcript)
        if item.speaker_id != context.owner_id
    )
    row = _row(typed_context, "lu-power-1")
    return {
        "claims": [
            {
                "type": "quote",
                "evidence_id": "lu-power-1",
                "field": "content",
                "quote": row["content"],
            },
            {
                "type": "proposal",
                "action": "给公共插线板设定学习充电时段",
                "principle_ids": ["G06"],
            },
        ],
        "follow_up": None,
        "turn": {
            "topic": TOPIC,
            "kind": "proposal",
            "stance": "support",
            "reply_to": previous.expression_id,
            "ready_for_rules": True,
            "terms": {
                "title": "公共插线板学习时段与收线安排",
                "trigger": "工作日晚间公共桌只剩笔记本电脑充电时。",
                "action": (
                    "允许使用到23:00；23:00由最后使用者拔掉笔记本电源，"
                    "之后如需继续充电先询问对方。"
                ),
                "exception": (
                    "手机、移动电源等多个设备同时充电须先询问；"
                    "本次同意不自动延续到其他晚上。"
                ),
                "scope": "仅用于本轮宿舍模拟，不自动成为现实承诺。",
            },
        },
    }


def build_fixtures():
    profiles = (
        SyntheticProfile(
            owner_id=XU,
            display_name="许（合成）",
            records=(
                ProfileRecord("xu-power-1", f"{XU_CONTENT}{XU_CONDITION}"),
            ),
        ),
        SyntheticProfile(
            owner_id=LU,
            display_name="陆（合成）",
            records=(
                ProfileRecord("lu-power-1", LU_CONTENT),
            ),
        ),
    )
    event = SharedEvent(
        event_id=EVENT_ID,
        title="工作日晚间公共插线板",
        description=(
            "工作日晚间，两位合成室友在公共桌使用电子设备。"
            "许担心多个大功率设备同时接入，陆需要用笔记本电脑到23:00；"
            "两人尚未形成已经批准的插线板使用规则。"
        ),
        participants=(XU, LU),
    )
    xu_positions = {
        EVENT_ID: (
            Position(
                TOPIC,
                "公共插线板使用",
                Stance.CONCERN,
                XU_CONTENT,
                PositionState.CONFIRMED,
                ("xu-power-1",),
            ),
        )
    }
    lu_positions = {
        EVENT_ID: (
            Position(
                TOPIC,
                "公共插线板使用",
                Stance.CONCERN,
                LU_CONTENT,
                PositionState.CONFIRMED,
                ("lu-power-1",),
            ),
        )
    }
    xu_agent = UnifiedTurnAgent(
        owner_id=XU,
        positions_by_event=xu_positions,
        provider=_xu_turn,
        evidence=(OwnerEvidence("xu-power-1", XU_CONTENT, XU_CONDITION),),
    )
    lu_agent = UnifiedTurnAgent(
        owner_id=LU,
        positions_by_event=lu_positions,
        provider=_lu_turn,
        evidence=(OwnerEvidence("lu-power-1", LU_CONTENT),),
        initiative=InitiativeProposal(
            owner_id=LU,
            title="先验证统一回合合同能否进入协商",
            reason=(
                "许的担忧有明确条件，陆有充电时段资料，"
                "适合检验同一份类型化候选能否同时驱动公开表达和规则条款。"
            ),
            event_ids=(EVENT_ID,),
        ),
    )
    return (
        profiles,
        (event,),
        {XU: xu_agent, LU: lu_agent},
        EvidenceCoordinator(),
    )


def build_room() -> tuple[StructuredNegotiationRoom, object]:
    profiles, events, agents, coordinator = build_fixtures()
    room = StructuredNegotiationRoom(profiles, agents)
    for event in events:
        room.register_event(event)
    return room, coordinator
