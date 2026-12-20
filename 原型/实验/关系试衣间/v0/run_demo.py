"""Run the synthetic v0 negotiation, or drive it interactively from a terminal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

from engine import RelationshipRoom, RuleStatus
from report import RULE_LABELS, render_report
from synthetic import build_demo_fixtures


def build_room() -> tuple[RelationshipRoom, object]:
    profiles, event, agents, coordinator = build_demo_fixtures()
    return RelationshipRoom(profiles, event, agents), coordinator


def run_scripted_demo() -> RelationshipRoom:
    room, coordinator = build_room()
    room.run_initial()
    room.propose_from(coordinator)

    first, second = tuple(room.rules)
    lin, zhou = room.participants
    controls = {owner: room.human_control(owner) for owner in room.participants}

    # A human-side edit changes the version and invalidates an earlier approval.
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

    room.re_enact()
    return room


def _print_round(room: RelationshipRoom) -> None:
    trajectory = room.latest_trajectory
    print(f"\n第 {trajectory.round_number} 轮 · {trajectory.kind}")
    for response in trajectory.responses:
        print(f"\n[{room.profiles[response.owner_id].display_name}]")
        for position in response.positions:
            print(f"- {position.label} [{position.state.value}]：{position.statement}")
            if position.follow_up:
                print(f"  追问：{position.follow_up}")
    print("\n待沟通整理：")
    for item in trajectory.items:
        marker = "需要沟通" if item.needs_conversation else "公开一致"
        print(f"- {item.label}（{marker}）：{item.prompt_to_owners}")


def _show_rule(room: RelationshipRoom, rule_id: str) -> None:
    rule = room.rules[rule_id]
    current = rule.current
    print(f"\n{rule_id} v{current.version} · {RULE_LABELS[room.rule_status(rule).value]}")
    print(current.title)
    print(current.text)
    for approval in room.current_approvals(rule_id):
        print(
            f"  当前版本 {room.profiles[approval.actor].display_name}："
            f"{'批准' if approval.decision.value == 'approve' else '驳回'}"
            f"{('（' + approval.note + '）') if approval.note else ''}"
        )


def _interactive_rule_loop(
    room: RelationshipRoom,
    rule_id: str,
    input_fn: Callable[[str], str],
) -> None:
    while room.rule_status(rule_id) not in (RuleStatus.CONFIRMED, RuleStatus.REJECTED):
        _show_rule(room, rule_id)
        changed = False
        for owner in room.participants:
            control = room.human_control(owner)
            current = room.current_approvals(rule_id)
            if any(item.actor == owner for item in current):
                continue
            name = room.profiles[owner].display_name
            choice = input_fn(
                f"{name}：a 批准 / e 修改 / r 驳回 / s 暂不处理，请选择 [s]："
            ).strip().lower()
            if choice == "a":
                note = input_fn("给这条批准留一句备注（可留空）：").strip()
                room.approve_rule(control, rule_id, note)
                changed = True
            elif choice == "e":
                rule = room.rules[rule_id]
                title = input_fn(f"新标题 [{rule.current.title}]：").strip() or rule.current.title
                text = input_fn("请输入修改后的完整规则正文：").strip()
                if not text:
                    print("正文不能为空，本次未修改。")
                    continue
                note = input_fn("修改原因（可留空）：").strip()
                room.edit_rule(control, rule_id, title, text, note)
                changed = True
                break
            elif choice == "r":
                note = input_fn("驳回原因（可留空）：").strip()
                room.reject_rule(control, rule_id, note)
                changed = True
                break
        if not changed:
            print("这条草案仍待确认；已跳过。")
            return


def run_interactive() -> RelationshipRoom:
    room, coordinator = build_room()
    room.run_initial()
    _print_round(room)
    room.propose_from(coordinator)
    print("\n以下草案由合成协调器提供，所有批准都必须由本人明确作出。")
    for rule_id in tuple(room.rules):
        _interactive_rule_loop(room, rule_id, input)

    if room.confirmed_rules():
        answer = input("\n是否使用已确认规则重新演练？[y/N]：").strip().lower()
        if answer == "y":
            room.re_enact()
            _print_round(room)
    answer = input("\n是否结束并退出本次演练？退出的历史仍会保留。[y/N]：").strip().lower()
    if answer == "y":
        owner = input(
            "由谁退出？输入 1 或 2（"
            + " / ".join(
                f"{index}:{room.profiles[item].display_name}"
                for index, item in enumerate(room.participants, start=1)
            )
            + "）："
        ).strip()
        try:
            actor = room.participants[int(owner) - 1]
        except (ValueError, IndexError):
            actor = room.participants[0]
        reason = input("退出原因：").strip() or "本人结束本次演练"
        room.request_exit(room.human_control(actor), reason)
    return room


def save_outputs(room: RelationshipRoom, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "demo-v0-state.json"
    html_path = output_dir / "demo-v0.html"
    json_path.write_text(
        json.dumps(room.snapshot(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    html_path.write_text(render_report(room), encoding="utf-8")
    return json_path, html_path


def main() -> None:
    parser = argparse.ArgumentParser(description="离线关系试衣间 v0 合成演练")
    parser.add_argument("--interactive", action="store_true", help="由本人逐步批准、修改和决定是否重演")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
        help="JSON 与 HTML 输出目录",
    )
    args = parser.parse_args()
    room = run_interactive() if args.interactive else run_scripted_demo()
    json_path, html_path = save_outputs(room, args.output_dir)
    print(f"已保存状态：{json_path}")
    print(f"可打开报告：{html_path}")
    print(
        "汇总："
        f"{len(room.trajectories)} 轮，"
        f"{len(room.confirmed_rules())}/{len(room.rules)} 条规则已由双方确认，"
        f"外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
