"""Run and save the offline v5 typed-core negotiation bridge demonstration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from development_fixtures import (
    CHEN,
    EVENT_ID,
    build_room,
)
from models import InitiativeDecision
from protocol import report_to_dict, session_to_dict
from typed_core_bridge import TypedCoreAgent


def _accept_initiative(room) -> None:
    proposal = getattr(room.agents[CHEN], "initiative", None)
    if proposal is None:
        raise ValueError("类型化演示没有主动提议")
    initiative = room.propose_initiative(proposal)
    for owner in room.participants:
        room.decide_initiative(
            room.human_control(owner),
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
            "仅同意在离线合成环境中验证类型化核心接线",
        )


def run_scripted_demo():
    room, coordinator = build_room()
    _accept_initiative(room)
    room.run_event(EVENT_ID)
    expressions = room.run_negotiation(EVENT_ID, max_turns=8)
    session = room.negotiation_sessions[EVENT_ID]
    if session.status != "converged" or len(expressions) != 3:
        raise AssertionError("类型化核心开发题应在三轮公开表达后收敛")
    rules = room.propose_structured_rules(EVENT_ID, coordinator)
    if len(rules) != 1:
        raise AssertionError("应依据公开提案生成一条规则草案")
    for owner in room.participants:
        room.approve_rule(
            room.human_control(owner),
            rules[0].rule_id,
            "仅确认本轮离线合成演练中的模拟安排",
        )
    room.re_enact(EVENT_ID)
    return room


def _typed_trace(room) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for agent in room.agents.values():
        if isinstance(agent, TypedCoreAgent):
            entries.extend(agent.trace)
    return sorted(
        entries,
        key=lambda item: (str(item["event_id"]), int(item["turn_index"])),
    )


def save_outputs(room, output_dir: Path) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "demo-v5-state.json"
    trace_path = output_dir / "typed-core-bridge-trace-v5.json"
    report_path = output_dir / "coordinator-report-v5.json"
    state = {
        "schema": "relationship-fitting-room-v5-typed-core-bridge",
        "synthetic_only": True,
        "external_model_calls": 0,
        "typed_validator": "v38_protocol.review_candidate",
        "room": room.snapshot(),
    }
    trace = {
        "trace_schema": "relationship-fitting-room-v5-typed-core-trace",
        "synthetic_only": True,
        "external_model_calls": 0,
        "typed_validator": "v38_protocol.review_candidate",
        "entries": _typed_trace(room),
        "sessions": [
            session_to_dict(item) for item in room.negotiation_sessions.values()
        ],
    }
    report = {
        "report_schema": "relationship-fitting-room-v5-coordinator-reports",
        "synthetic_only": True,
        "external_model_calls": 0,
        "reports": [
            report_to_dict(item) for item in room.coordinator_reports.values()
        ],
    }
    state_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    trace_path.write_text(
        json.dumps(trace, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return state_path, trace_path, report_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="离线关系试衣间 v5 类型化核心协商桥"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
    )
    args = parser.parse_args()
    room = run_scripted_demo()
    state_path, trace_path, report_path = save_outputs(room, args.output_dir)
    session = room.negotiation_sessions[EVENT_ID]
    print(f"已保存状态：{state_path}")
    print(f"类型化校验轨迹：{trace_path}")
    print(f"协调器报告：{report_path}")
    print(
        f"汇总：{len(session.expressions)} 个类型化公开回合，"
        f"状态 {session.status}，{len(room.rules)} 条规则已确认，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
