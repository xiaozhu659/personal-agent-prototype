"""Deterministic offline fixture registered with the durable v7 backend."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V6_ROOT = HERE.parent / "v6"
if str(V6_ROOT) not in sys.path:
    sys.path.insert(0, str(V6_ROOT))

from development_cases import (  # noqa: E402
    EVENT_ID,
    LU,
    XU,
    build_room,
)


FIXTURE_KEY = "v6-common-power-strip-offline"
ROOM_ID = "demo-relationship-v7"


def build_durable_room():
    room, coordinator = build_room()
    initiative = room.agents[LU].initiative
    if initiative is None:
        raise ValueError("v7 离线夹具缺少主动提议")
    room.propose_initiative(initiative)
    return room, coordinator


__all__ = [
    "EVENT_ID",
    "FIXTURE_KEY",
    "LU",
    "ROOM_ID",
    "XU",
    "build_durable_room",
]
