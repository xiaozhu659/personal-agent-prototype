"""Run the v2 personal-core-backed synthetic relationship rehearsal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from core_adapter import CoreAgentAdapter
from core_report import adapter_summary, render_report
from core_synthetic import CoreDemoFixture, build_core_fixtures
from engine import RelationshipRoom
from models import (
    CandidateStatus,
    ClarificationStatus,
    InitiativeDecision,
    InitiativeProposal,
)


def build_room() -> tuple[RelationshipRoom, CoreDemoFixture]:
    fixture = build_core_fixtures()
    room = RelationshipRoom(fixture.profiles, fixture.agents)
    for event in fixture.events:
        room.register_event(event)
    return room, fixture


def _accept_initiative(room: RelationshipRoom, proposal: InitiativeProposal) -> None:
    initiative = room.propose_initiative(proposal)
    for owner_id in room.participants:
        room.decide_initiative(
            room.human_control(owner_id),
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
            "同意只在合成环境里演练",
        )


def _resolve_movie_gaps(room: RelationshipRoom, movie_id: str) -> None:
    answers = {
        "synthetic-lin": (
            "这次最多接受一位访客，22:30 前离开；不表示以后自动接受。",
            True,
        ),
        "synthetic-zhou": (
            "这次我本人可以参加，但请只按这一次理解，别写成每周习惯。",
            False,
        ),
    }
    for request in tuple(room.clarifications):
        if (
            request.event_id != movie_id
            or request.topic != "invite_scope"
            or request.status is not ClarificationStatus.OPEN
        ):
            continue
        text, allowed = answers[request.owner_id]
        room.answer_clarification(
            room.human_control(request.owner_id),
            request.request_id,
            text,
            use_in_simulation=allowed,
            propose_profile_update=True,
        )


def run_scripted_demo() -> RelationshipRoom:
    room, fixture = build_room()
    movie_id, cleanup_id = (event.event_id for event in fixture.events)
    _accept_initiative(room, fixture.initiative)

    room.run_event(movie_id)
    _resolve_movie_gaps(room, movie_id)
    room.run_negotiation(movie_id)
    drafts = room.propose_from(fixture.coordinator)
    rules = {room.rules[item.rule_id].topic: item.rule_id for item in drafts}

    lin, zhou = room.participants
    controls = {owner_id: room.human_control(owner_id) for owner_id in room.participants}
    movie_rule = rules["movie_plan"]
    room.approve_rule(controls[lin], movie_rule, "同意有早课时限制晚间活动")
    room.edit_rule(
        controls[zhou],
        movie_rule,
        "有早课时的晚间结束与例外",
        (
            "若次日有早课，宿舍观影和访客活动应在 23:00 前结束并恢复安静。"
            "若当晚无法就这个时间达成新的明确同意，就不把访客安排视为已答应；"
            "次日没有早课时由当次另行商量，不自动沿用。"
        ),
        "周补充未达成一致时的处理，并明确不自动沿用。",
    )
    room.approve_rule(controls[lin], movie_rule, "已核对修改后的 v2")
    room.approve_rule(controls[zhou], movie_rule, "同意修改后的 v2")
    invite_rule = rules["invite_scope"]
    room.approve_rule(controls[lin], invite_rule, "同意每次来访逐项确认")
    room.approve_rule(controls[zhou], invite_rule, "不把这一次视为以后自动同意")

    room.re_enact(movie_id)
    room.run_event(cleanup_id)
    for request in tuple(room.clarifications):
        if (
            request.event_id == cleanup_id
            and request.status is ClarificationStatus.OPEN
        ):
            room.keep_unknown(
                controls[request.owner_id],
                request.request_id,
                "保留为现实沟通问题，不替本人补写默认责任。",
            )

    lin_candidate = room.list_profile_candidates(controls[lin])[0]
    room.review_profile_candidate(
        controls[lin],
        lin_candidate.candidate_id,
        CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW,
    )
    return room


def _state_document(room: RelationshipRoom) -> dict[str, object]:
    state = room.snapshot()
    state["schema"] = "relationship-fitting-room-v2-core-adapter"
    state["personal_core_adapter"] = adapter_summary(room)
    return state


def save_outputs(room: RelationshipRoom, output_dir: Path) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "demo-v2-state.json"
    manual_path = output_dir / "relationship-manual-v2.json"
    html_path = output_dir / "demo-v2.html"
    state_path.write_text(
        json.dumps(_state_document(room), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manual_path.write_text(
        json.dumps(room.relationship_manual(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    html_path.write_text(render_report(room), encoding="utf-8")
    return state_path, manual_path, html_path


def main() -> None:
    parser = argparse.ArgumentParser(description="个人核心适配关系试衣间 v2 合成演练")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
    )
    args = parser.parse_args()
    room = run_scripted_demo()
    state_path, manual_path, html_path = save_outputs(room, args.output_dir)
    summary = adapter_summary(room)
    print(f"已保存状态：{state_path}")
    print(f"关系协议手册：{manual_path}")
    print(f"可打开报告：{html_path}")
    print(
        f"汇总：{len(room.events)} 个事件，{len(room.trajectories)} 轮，"
        f"{len(room.messages)} 条公开协商，"
        f"{len(room.confirmed_rules())}/{len(room.rules)} 条规则已确认，"
        f"核心回答 {summary['totals']['respond_questions']} 次，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
