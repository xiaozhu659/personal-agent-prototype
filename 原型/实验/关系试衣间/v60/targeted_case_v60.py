"""One synthetic acceptance case assembled from reviewed v34 life events.

The event contents remain synthetic. v60 changes only their order and days so
one bounded run covers privacy permission, ordinary multi-turn scheduling,
and a mixed simulation/reality scene before the decision cap is reached.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
V34_ROOT = HERE.parent / "v34"
for _path in (str(V33_ROOT), str(V34_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from life_cases import PARTICIPANTS, build_life_cases
from life_engine import SimulationCase


TARGET_CASE_ID = "V60TARGET"
TARGET_EVENT_ORDER = ("V34C02", "V34C01", "V34B01")


def build_targeted_cases() -> tuple[SimulationCase, ...]:
    source = {case.case_id: case for case in build_life_cases()}
    privacy = replace(source["V34LIFE-C"].events[1], day=1)
    lamp = replace(source["V34LIFE-C"].events[0], day=2)
    mixed = replace(source["V34LIFE-B"].events[0], day=3)
    if (
        privacy.event_id,
        lamp.event_id,
        mixed.event_id,
    ) != TARGET_EVENT_ORDER:
        raise RuntimeError("v60 定向案例事件顺序漂移")
    return (
        SimulationCase(
            case_id=TARGET_CASE_ID,
            title="三日定向验收：隐私许可、阅读灯协商与现实提醒边界",
            planned_days=3,
            participant_order=PARTICIPANTS,
            events=(privacy, lamp, mixed),
        ),
    )


__all__ = ["TARGET_CASE_ID", "TARGET_EVENT_ORDER", "build_targeted_cases"]
