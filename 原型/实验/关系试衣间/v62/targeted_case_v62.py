"""One sealed mixed-scene regression case for v62 expression semantics.

v61 already recorded a real proposal and acceptance in V34B01. v62 keeps that
reviewed event unchanged so the revised projection can be exercised through
the full four-port path without inventing a new scene or changing the facts.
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


TARGET_CASE_ID = "V62MIX"
TARGET_EVENT_ORDER = ("V34B01",)


def build_targeted_cases() -> tuple[SimulationCase, ...]:
    source = {case.case_id: case for case in build_life_cases()}
    mixed = replace(source["V34LIFE-B"].events[0], day=1)
    if (mixed.event_id,) != TARGET_EVENT_ORDER:
        raise RuntimeError("v62 混合提醒案例事件漂移")
    return (
        SimulationCase(
            case_id=TARGET_CASE_ID,
            title="表达语义回归：共享提醒板与公开前提",
            planned_days=1,
            participant_order=PARTICIPANTS,
            events=(mixed,),
        ),
    )


__all__ = ["TARGET_CASE_ID", "TARGET_EVENT_ORDER", "build_targeted_cases"]
