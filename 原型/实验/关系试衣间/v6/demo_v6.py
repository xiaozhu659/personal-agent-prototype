"""Run the offline unified-turn-contract negotiation demonstration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from development_cases import EVENT_ID, LU, build_room
from models import InitiativeDecision
from protocol import report_to_dict, session_to_dict
from turn_contract import SCHEMA_ID
from typed_turn_agent import UnifiedTurnAgent


def _accept_initiative(room) -> None:
    proposal = getattr(room.agents[LU], "initiative", None)
    if proposal is None:
        raise ValueError("v6 演示没有主动提议")
    initiative = room.propose_initiative(proposal)
    for owner in room.participants:
        room.decide_initiative(
            room.human_control(owner),
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
            "仅同意在离线合成环境中验统一回合合同",
        )


def run_scripted_demo():
    room, coordinator = build_room()
    _accept_initiative(room)
    room.run_event(EVENT_ID)
    expressions = room.run_negotiation(EVENT_ID, max_turns=8)
    session = room.negotiation_sessions[EVENT_ID]
    if session.status != "converged" or len(expressions) != 3:
        raise AssertionError("统一回合合同开发题应在三轮后收敛")
    rules = room.propose_structured_rules(EVENT_ID, coordinator)
    if len(rules) != 1:
        raise AssertionError("应依据统一回合中的公开条款生成一条草案")
    for owner in room.participants:
        room.approve_rule(
            room.human_control(owner),
            rules[0].rule_id,
            "仅确认离线合成演练中的模拟安排",
        )
    room.re_enact(EVENT_ID)
    return room


def _trace(room) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for agent in room.agents.values():
        if isinstance(agent, UnifiedTurnAgent):
            entries.extend(agent.trace)
    return sorted(
        entries,
        key=lambda item: (str(item["event_id"]), int(item["turn_index"])),
    )


def save_outputs(room, output_dir: Path) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "demo-v6-state.json"
    trace_path = output_dir / "unified-turn-trace-v6.json"
    report_path = output_dir / "coordinator-report-v6.json"
    state = {
        "schema": "relationship-fitting-room-v6-unified-turn-contract",
        "turn_contract": SCHEMA_ID,
        "synthetic_only": True,
        "external_model_calls": 0,
        "typed_validator": "v38_protocol.review_candidate",
        "room": room.snapshot(),
    }
    trace = {
        "trace_schema": "relationship-fitting-room-v6-unified-turn-trace",
        "turn_contract": SCHEMA_ID,
        "synthetic_only": True,
        "external_model_calls": 0,
        "typed_validator": "v38_protocol.review_candidate",
        "entries": _trace(room),
        "sessions": [
            session_to_dict(item) for item in room.negotiation_sessions.values()
        ],
    }
    report = {
        "report_schema": "relationship-fitting-room-v6-coordinator-reports",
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
        description="离线关系试衣间 v6 统一协商回合合同"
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
    print(f"统一回合轨迹：{trace_path}")
    print(f"协调器报告：{report_path}")
    print(
        f"汇总：{len(session.expressions)} 份统一候选，"
        f"状态 {session.status}，{len(room.rules)} 条规则已确认，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
