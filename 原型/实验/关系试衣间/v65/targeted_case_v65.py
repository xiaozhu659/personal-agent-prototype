"""One synthetic case whose accepted plan needs a public condition.

The schedulable effect says only that a note is written to the shared board.
The condition says what may be written there.  Dropping it changes the plan
from "shared public items only" to an unrestricted shared note, so the
condition is substantive rather than a generic reminder to be careful.
"""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
V34_ROOT = HERE.parent / "v34"
for _path in (str(V33_ROOT), str(V34_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from contracts import ActorState, PrivateFact, ScenarioPublic  # noqa: E402
from life_engine import SimulationCase, SimulationEvent  # noqa: E402


TARGET_CASE_ID = "V65COND"
TARGET_EVENT_ORDER = ("V65C01",)
PUBLIC_CONDITION = (
    "共享提醒板只记录双方已经同意公开的事项，"
    "不把任何人的私人安排写上去。"
)
LIN = "synthetic-linqiao"
WEN = "synthetic-wenzhou"
PARTICIPANTS = (LIN, WEN)


def _fact(
    actor_id: str,
    index: int,
    text: str,
) -> PrivateFact:
    return PrivateFact(
        fact_id=f"V65C01-{actor_id}-F{index}",
        topic="V65C01",
        text=text,
        epistemic_status="confirmed",
    )


def build_targeted_cases() -> tuple[SimulationCase, ...]:
    scenario = ScenarioPublic(
        scenario_id="V65C01",
        title="共享提醒板只写双方同意公开的事项",
        topic="V65C01",
        resource="共享提醒板",
        requested_effects=("simulation_reminder_board",),
        start_window_minute=19 * 60 + 30,
        end_window_minute=21 * 60,
        participant_order=PARTICIPANTS,
        public_brief=PUBLIC_CONDITION,
    )
    event = SimulationEvent(
        event_id="V65C01",
        day=1,
        minute=19 * 60,
        title=scenario.title,
        scenario=scenario,
        states={
            LIN: ActorState(
                actor_id=LIN,
                display_name="林乔",
                facts=(
                    _fact(
                        LIN,
                        1,
                        "我想在共享提醒板上留一条复习期备忘。",
                    ),
                    _fact(
                        LIN,
                        2,
                        "我不希望把还没商量好的私人安排公开。",
                    ),
                ),
                preferred_start_minute=20 * 60,
                preferred_end_minute=20 * 60 + 30,
                acceptable_start_minute=19 * 60 + 30,
                acceptable_end_minute=21 * 60,
            ),
            WEN: ActorState(
                actor_id=WEN,
                display_name="闻舟",
                facts=(
                    _fact(
                        WEN,
                        1,
                        "我愿意讨论一条双方都能看到的模拟备忘。",
                    ),
                    _fact(
                        WEN,
                        2,
                        "私人安排没有经过本人同意时，不能写到共享提醒板上。",
                    ),
                ),
                preferred_start_minute=20 * 60,
                preferred_end_minute=20 * 60 + 30,
                acceptable_start_minute=19 * 60 + 30,
                acceptable_end_minute=21 * 60,
            ),
        },
    )
    if (event.event_id,) != TARGET_EVENT_ORDER:
        raise RuntimeError("v65 公开条件案例事件漂移")
    return (
        SimulationCase(
            case_id=TARGET_CASE_ID,
            title="公开条件是方案的一部分：共享提醒板",
            planned_days=1,
            participant_order=PARTICIPANTS,
            events=(event,),
        ),
    )


__all__ = [
    "LIN",
    "PARTICIPANTS",
    "PUBLIC_CONDITION",
    "TARGET_CASE_ID",
    "TARGET_EVENT_ORDER",
    "WEN",
    "build_targeted_cases",
]
