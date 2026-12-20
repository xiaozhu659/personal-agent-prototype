"""Run the isolated offline v4 structured multi-agent negotiation demonstration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from development_cases import (
    AIRCON_EVENT,
    GU,
    LAUNDRY_EVENT,
    NIGHT_TOPIC,
    build_development_fixtures,
)
from models import ClarificationStatus, InitiativeDecision
from protocol import report_to_dict, session_to_dict
from structured_room import StructuredNegotiationRoom


def build_room() -> tuple[StructuredNegotiationRoom, object, tuple[str, str]]:
    profiles, events, agents, coordinator = build_development_fixtures()
    room = StructuredNegotiationRoom(profiles, agents)
    for event in events:
        room.register_event(event)
    return room, coordinator, tuple(event.event_id for event in events)


def _accept_demo_initiative(room: StructuredNegotiationRoom) -> None:
    proposal = getattr(room.agents["synthetic-tang"], "initiative", None)
    if proposal is None:
        raise ValueError("演示 Agent 没有主动提议")
    initiative = room.propose_initiative(proposal)
    for owner in room.participants:
        room.decide_initiative(
            room.human_control(owner),
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
            "仅同意在离线合成环境中演练",
        )


def _authorize_laundry_supplement(room: StructuredNegotiationRoom) -> None:
    request = next(
        item
        for item in room.clarifications
        if item.event_id == LAUNDRY_EVENT
        and item.owner_id == GU
        and item.topic == NIGHT_TOPIC
        and item.status is ClarificationStatus.OPEN
    )
    room.answer_clarification(
        room.human_control(GU),
        request.request_id,
        (
            "有早课的工作日应在22:30前结束洗涤；确有急件时先询问对方，"
            "只用快洗并在22:45前结束。"
        ),
        use_in_simulation=True,
        propose_profile_update=False,
    )


def run_scripted_demo() -> StructuredNegotiationRoom:
    room, coordinator, event_ids = build_room()
    laundry_id, aircon_id = event_ids
    _accept_demo_initiative(room)

    room.run_event(laundry_id)
    _authorize_laundry_supplement(room)
    laundry_session = room.run_negotiation(laundry_id, max_turns=8)
    if laundry_session[-1].event_id != laundry_id:
        raise AssertionError("洗衣事件没有产生预期表达")
    rules = room.propose_structured_rules(laundry_id, coordinator)
    if len(rules) != 1:
        raise AssertionError("洗衣事件应依据收敛的公开表达生成一条规则草案")
    for owner in room.participants:
        room.approve_rule(
            room.human_control(owner),
            rules[0].rule_id,
            "仅确认这个经过双方表达的模拟安排",
        )
    room.re_enact(laundry_id)

    room.run_event(aircon_id)
    room.run_negotiation(aircon_id, max_turns=4)
    aircon_rules = room.propose_structured_rules(aircon_id, coordinator)
    if aircon_rules:
        raise AssertionError("未收敛的空调事件不应被强制写成规则")
    return room


def save_outputs(
    room: StructuredNegotiationRoom,
    output_dir: Path,
) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "demo-v4-state.json"
    trace_path = output_dir / "negotiation-trace-v4.json"
    report_path = output_dir / "coordinator-report-v4.json"
    state = room.snapshot()
    trace = {
        "trace_schema": "relationship-fitting-room-v4-public-negotiation-trace",
        "synthetic_only": True,
        "external_model_calls": 0,
        "sessions": [
            session_to_dict(item) for item in room.negotiation_sessions.values()
        ],
    }
    reports = {
        "report_schema": "relationship-fitting-room-v4-coordinator-reports",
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
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return state_path, trace_path, report_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="离线关系试衣间 v4 结构化多轮协商"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
    )
    args = parser.parse_args()
    room = run_scripted_demo()
    state_path, trace_path, report_path = save_outputs(room, args.output_dir)
    laundry = room.negotiation_sessions[LAUNDRY_EVENT]
    aircon = room.negotiation_sessions[AIRCON_EVENT]
    open_count = sum(
        len(item.open_items) for item in room.coordinator_reports.values()
    )
    print(f"已保存状态：{state_path}")
    print(f"公开协商轨迹：{trace_path}")
    print(f"协调器报告：{report_path}")
    print(
        "汇总："
        f"洗衣事件 {len(laundry.expressions)} 回合/{laundry.status}；"
        f"空调事件 {len(aircon.expressions)} 回合/{aircon.status}；"
        f"{len(room.rules)} 条规则已确认，{open_count} 项继续开放，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
