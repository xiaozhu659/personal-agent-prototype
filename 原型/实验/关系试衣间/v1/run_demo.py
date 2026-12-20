"""Run the richer synthetic relationship rehearsal and save audit artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine import RelationshipRoom, RuleStatus
from models import CandidateStatus, ClarificationStatus, InitiativeDecision
from report import RULE_LABELS, render_report
from synthetic import build_demo_fixtures


def build_room() -> tuple[RelationshipRoom, object, tuple[str, str]]:
    profiles, events, agents, coordinator = build_demo_fixtures()
    room = RelationshipRoom(profiles, agents)
    for event in events:
        room.register_event(event)
    return room, coordinator, tuple(event.event_id for event in events)


def _accept_demo_initiative(room: RelationshipRoom) -> None:
    zhou_agent = room.agents["synthetic-zhou"]
    proposal = getattr(zhou_agent, "initiative", None)
    if proposal is None:
        raise ValueError("演示 Agent 没有主动提议")
    initiative = room.propose_initiative(proposal)
    for owner in room.participants:
        room.decide_initiative(
            room.human_control(owner),
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
            "仅同意在合成环境中演练",
        )


def _resolve_movie_gaps(room: RelationshipRoom) -> None:
    controls = {owner: room.human_control(owner) for owner in room.participants}
    answers = {
        ("synthetic-lin", "invite_scope"): (
            "这次最多接受一位访客，22:30 前离开；不表示以后自动接受。",
            True,
        ),
        ("synthetic-zhou", "invite_scope"): (
            "需要先知道来访人数、开始与结束时间，再由周本人确认这一次。",
            False,
        ),
        ("synthetic-zhou", "quiet_after_movie"): (
            "散场后先停止播放；23:00 后不在公共区域大声说话。",
            False,
        ),
    }
    for request in tuple(room.clarifications):
        if request.status is not ClarificationStatus.OPEN:
            continue
        answer, candidate = answers[(request.owner_id, request.topic)]
        room.answer_clarification(
            controls[request.owner_id],
            request.request_id,
            answer,
            use_in_simulation=True,
            propose_profile_update=candidate,
        )


def run_scripted_demo() -> RelationshipRoom:
    room, coordinator, event_ids = build_room()
    movie_id, cleanup_id = event_ids
    _accept_demo_initiative(room)

    room.run_event(movie_id)
    _resolve_movie_gaps(room)
    room.run_negotiation(movie_id)
    room.propose_from(coordinator)

    first, second = tuple(room.rules)
    lin, zhou = room.participants
    controls = {owner: room.human_control(owner) for owner in room.participants}

    room.approve_rule(controls[lin], first, "同意有早课时的结束安排")
    room.edit_rule(
        controls[zhou],
        first,
        "有早课时的观影结束与例外",
        (
            "若次日有早课，宿舍集体观影应在 22:30 前结束并恢复安静。"
            "若当晚无法就这个时间达成新的明确同意，就不把访客安排视为已答应；"
            "次日无早课时由当次另行商量，不自动顺延本次规则。"
        ),
        "周补充无法达成一致时的处理，并明确不自动顺延。",
    )
    room.approve_rule(controls[lin], first, "已核对修改后的 v2")
    room.approve_rule(controls[zhou], first, "同意修改后的 v2")
    room.approve_rule(controls[lin], second, "同意逐项询问，不视为以后自动同意")
    room.approve_rule(controls[zhou], second, "同意每次来访都重新确认")

    room.re_enact(movie_id)
    room.run_event(cleanup_id)
    for request in tuple(room.clarifications):
        if request.event_id == cleanup_id and request.status is ClarificationStatus.OPEN:
            room.keep_unknown(
                controls[request.owner_id],
                request.request_id,
                "这次只保留待讨论问题，不替本人补写默认责任。",
            )

    candidate = room.list_profile_candidates(controls[lin])[0]
    room.review_profile_candidate(
        controls[lin],
        candidate.candidate_id,
        CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW,
    )
    return room


def _print_round(room: RelationshipRoom, event_id: str) -> None:
    trajectory = next(
        item for item in reversed(room.trajectories) if item.event_id == event_id
    )
    print(f"\n第 {trajectory.round_number} 轮 · {trajectory.kind} · {event_id}")
    for response in trajectory.responses:
        print(f"\n[{room.profiles[response.owner_id].display_name}]")
        for position in response.positions:
            print(f"- {position.label} [{position.state.value}]：{position.statement}")
            if position.follow_up:
                print(f"  追问：{position.follow_up}")
    print("\n公开比较：")
    for item in trajectory.items:
        print(f"- {item.label}：{item.prompt_to_owners}")


def _show_rule(room: RelationshipRoom, rule_id: str) -> None:
    rule = room.rules[rule_id]
    print(
        f"\n{rule_id} v{rule.current.version} · "
        f"{RULE_LABELS[room.rule_status(rule).value]}"
    )
    print(rule.current.title)
    print(rule.current.text)


def run_interactive() -> RelationshipRoom:
    room, coordinator, event_ids = build_room()
    movie_id, cleanup_id = event_ids
    for owner in room.participants:
        decision = input(
            f"{room.profiles[owner].display_name} 是否参加 Agent 主动提议的合成演练？[y/N]："
        ).strip().lower()
        if decision != "y":
            print("有人未参加，本次不启动演练。")
            return room
    _accept_demo_initiative(room)
    room.run_event(movie_id)
    _print_round(room, movie_id)

    print("\n关键未知处已暂停。回答仅进入该本人 Agent 的本轮上下文；也可选择保留未知。")
    choices = {
        ("synthetic-lin", "invite_scope"): (
            "这次最多接受一位访客，22:30 前离开；不表示以后自动接受。",
            True,
        ),
        ("synthetic-zhou", "invite_scope"): (
            "需要先知道来访人数、开始与结束时间，再由本人确认这一次。",
            False,
        ),
        ("synthetic-zhou", "quiet_after_movie"): (
            "散场后先停止播放；23:00 后不在公共区域大声说话。",
            False,
        ),
    }
    for request in tuple(room.clarifications):
        if request.status is not ClarificationStatus.OPEN:
            continue
        answer, candidate = choices[(request.owner_id, request.topic)]
        action = input(
            f"{request.label}：a 使用示例回答 / k 保留未知 / s 跳过 [k]："
        ).strip().lower()
        control = room.human_control(request.owner_id)
        if action == "a":
            room.answer_clarification(
                control,
                request.request_id,
                answer,
                use_in_simulation=True,
                propose_profile_update=candidate,
            )
        elif action != "s":
            room.keep_unknown(control, request.request_id)

    try:
        created = room.run_negotiation(movie_id)
    except PermissionError:
        print("仍有未知项待处理；本次不继续协商。")
        return room
    print(f"\n双方公开协商新增 {len(created)} 条消息：")
    for message in created:
        print(
            f"- {room.profiles[message.sender_id].display_name} "
            f"[{message.kind.value}] {message.text}"
        )

    room.propose_from(coordinator)
    for rule_id in tuple(room.rules):
        _show_rule(room, rule_id)
        for owner in room.participants:
            control = room.human_control(owner)
            decision = input(
                f"{room.profiles[owner].display_name}：a 批准 / r 驳回 / s 暂缓 [s]："
            ).strip().lower()
            if decision == "a":
                room.approve_rule(control, rule_id)
            elif decision == "r":
                room.reject_rule(control, rule_id)
    if room.confirmed_rules() and input("\n按已确认规则重演第一个事件？[y/N]：").strip().lower() == "y":
        room.re_enact(movie_id)
        _print_round(room, movie_id)

    if input("\n继续第二个生活事件？[y/N]：").strip().lower() == "y":
        room.run_event(cleanup_id)
        _print_round(room, cleanup_id)
        print("第二个事件出现了新的未知；本次演示到此保留为待讨论事项。")

    if input("\n退出本次演练？历史仍会保留。[y/N]：").strip().lower() == "y":
        actor = room.participants[0]
        room.request_exit(
            room.human_control(actor),
            input("退出原因：").strip() or "本人结束本次合成演练",
        )
    return room


def save_outputs(room: RelationshipRoom, output_dir: Path) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "demo-v1-state.json"
    manual_path = output_dir / "relationship-manual-v1.json"
    html_path = output_dir / "demo-v1.html"
    json_path.write_text(
        json.dumps(room.snapshot(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manual_path.write_text(
        json.dumps(room.relationship_manual(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    html_path.write_text(render_report(room), encoding="utf-8")
    return json_path, manual_path, html_path


def main() -> None:
    parser = argparse.ArgumentParser(description="离线关系试衣间 v1 合成演练")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
    )
    args = parser.parse_args()
    room = run_interactive() if args.interactive else run_scripted_demo()
    json_path, manual_path, html_path = save_outputs(room, args.output_dir)
    print(f"已保存状态：{json_path}")
    print(f"关系协议手册：{manual_path}")
    print(f"可打开报告：{html_path}")
    print(
        f"汇总：{len(room.events)} 个事件，{len(room.trajectories)} 轮，"
        f"{len(room.messages)} 条公开协商，{len(room.confirmed_rules())}/{len(room.rules)} 条规则已确认，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
