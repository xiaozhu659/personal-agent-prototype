"""Offline contract tests for the synthetic multi-agent sandbox."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import RelationshipRoom
from models import (
    AgentResponse,
    ApprovalDecision,
    Position,
    PositionState,
    RuleStatus,
    SharedEvent,
    Stance,
    SyntheticProfile,
)
from report import render_report
from run_demo import build_room, run_scripted_demo, save_outputs
from synthetic import build_demo_fixtures


class SpyAgent:
    offline_synthetic = True

    def __init__(self, delegate):
        self.delegate = delegate
        self.owner_id = delegate.owner_id
        self.contexts = []

    def respond(self, context):
        self.contexts.append(context)
        return self.delegate.respond(context)


class ForeignEvidenceAgent:
    offline_synthetic = True
    owner_id = "synthetic-lin"

    def respond(self, context):
        return AgentResponse(
            owner_id=self.owner_id,
            event_id=context.event.event_id,
            positions=(
                Position(
                    topic="quiet_after_movie",
                    label="越界引用",
                    stance=Stance.CONCERN,
                    statement="这会引用另一个人的资料。",
                    state=PositionState.CONFIRMED,
                    evidence_refs=("zhou-p1",),
                ),
            ),
        )


class MultiAgentV0Tests(unittest.TestCase):
    def setUp(self):
        self.room, self.coordinator = build_room()
        self.lin, self.zhou = self.room.participants
        self.lin_control = self.room.human_control(self.lin)
        self.zhou_control = self.room.human_control(self.zhou)

    def initial_round(self):
        return self.room.run_initial()

    def one_rule(self):
        self.initial_round()
        proposal = self.coordinator.propose(
            self.room.event, self.room.communication_items
        )[0]
        return self.room.propose_rule(proposal)

    def test_agent_contexts_are_personal_and_do_not_include_past_answers(self):
        profiles, event, agents, _ = build_demo_fixtures()
        spies = {owner: SpyAgent(agent) for owner, agent in agents.items()}
        room = RelationshipRoom(profiles, event, spies)
        room.run_initial()
        self.assertEqual(len(spies["synthetic-lin"].contexts), 1)
        self.assertEqual(len(spies["synthetic-zhou"].contexts), 1)
        lin_context = spies["synthetic-lin"].contexts[0]
        zhou_context = spies["synthetic-zhou"].contexts[0]
        self.assertEqual(lin_context.profile.owner_id, "synthetic-lin")
        self.assertEqual(zhou_context.profile.owner_id, "synthetic-zhou")
        lin_profile = json.dumps(asdict(lin_context.profile), ensure_ascii=False)
        zhou_profile = json.dumps(asdict(zhou_context.profile), ensure_ascii=False)
        lin_payload = json.dumps(asdict(lin_context), ensure_ascii=False, default=str)
        zhou_payload = json.dumps(asdict(zhou_context), ensure_ascii=False, default=str)
        self.assertNotIn("zhou-p1", lin_payload)
        self.assertNotIn("周（合成）", lin_profile)
        self.assertNotIn("lin-p1", zhou_payload)
        self.assertNotIn("林（合成）", zhou_profile)
        self.assertEqual(lin_context.confirmed_rules, ())
        self.assertFalse(hasattr(lin_context, "responses"))

    def test_public_items_do_not_copy_private_profile_records(self):
        trajectory = self.initial_round()
        serialized = json.dumps(
            [asdict(item) for item in trajectory.items], ensure_ascii=False
        )
        self.assertTrue(trajectory.items)
        self.assertNotIn("lin-p1", serialized)
        self.assertNotIn("zhou-p1", serialized)
        self.assertNotIn("合成记录：", serialized)
        self.assertTrue(
            any(item.needs_conversation for item in trajectory.items),
            "首轮应保留真实差异或未知，而不是自动制造一致",
        )

    def test_agent_cannot_cite_another_owners_record(self):
        profiles, event, agents, _ = build_demo_fixtures()
        agents["synthetic-lin"] = ForeignEvidenceAgent()
        room = RelationshipRoom(profiles, event, agents)
        with self.assertRaisesRegex(ValueError, "不属于自己"):
            room.run_initial()

    def test_one_approval_never_activates_rule_and_agent_string_cannot_approve(self):
        rule = self.one_rule()
        with self.assertRaises(PermissionError):
            self.room.approve_rule(self.lin, rule.rule_id, "Agent 冒充本人")
        self.room.approve_rule(self.lin_control, rule.rule_id, "本人同意")
        self.assertEqual(
            self.room.rule_status(rule.rule_id), RuleStatus.PARTIALLY_APPROVED
        )
        self.assertEqual(self.room.confirmed_rules(), ())
        with self.assertRaisesRegex(PermissionError, "双方真人"):
            self.room.re_enact()

    def test_edit_creates_version_and_invalidates_prior_approval(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id, "先同意 v1")
        edited = self.room.edit_rule(
            self.zhou_control,
            rule.rule_id,
            "有早课时的结束安排",
            "若次日有早课，观影在 22:30 前结束；无法同意时不自动视为答应。",
            "周修改",
        )
        self.assertEqual(edited.current.version, 2)
        self.assertEqual(
            self.room.rule_status(rule.rule_id), RuleStatus.PENDING
        )
        self.assertEqual(self.room.current_approvals(rule.rule_id), ())
        self.assertEqual(edited.approvals[0].version, 1)
        self.assertIs(edited.approvals[0].decision, ApprovalDecision.APPROVE)
        self.assertEqual(self.room.confirmed_rules(), ())

    def test_capability_from_another_room_is_rejected(self):
        other_room, _ = build_room()
        foreign_control = other_room.human_control(self.lin)
        rule = self.one_rule()
        with self.assertRaisesRegex(PermissionError, "不匹配"):
            self.room.approve_rule(foreign_control, rule.rule_id)

    def test_both_humans_confirm_then_replay_uses_only_confirmed_snapshot(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id, "林同意")
        self.room.approve_rule(self.zhou_control, rule.rule_id, "周同意")
        self.assertEqual(
            self.room.rule_status(rule.rule_id), RuleStatus.CONFIRMED
        )
        replay = self.room.re_enact()
        self.assertEqual(replay.kind, "reenactment")
        self.assertEqual(
            [(item.rule_id, item.version) for item in replay.applied_rules],
            [(rule.rule_id, 1)],
        )
        for response in replay.responses:
            applied = [item for item in response.positions if item.topic == "movie_end"]
            self.assertEqual(len(applied), 1)
            self.assertIs(applied[0].state, PositionState.CONFIRMED_RULE)
            self.assertEqual(applied[0].rule_refs, (f"{rule.rule_id}@v1",))
            self.assertEqual(applied[0].evidence_refs, ())

    def test_confirmed_edit_removes_it_from_force_and_keeps_old_replay(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id)
        self.room.approve_rule(self.zhou_control, rule.rule_id)
        first_replay = self.room.re_enact()
        self.assertEqual(first_replay.applied_rules[0].version, 1)
        self.room.edit_rule(
            self.lin_control,
            rule.rule_id,
            "有早课时的结束安排（修订）",
            "若次日有早课，观影在 22:15 前结束，由真人当次再次确认。",
        )
        self.assertEqual(self.room.confirmed_rules(), ())
        with self.assertRaisesRegex(PermissionError, "双方真人"):
            self.room.re_enact()
        self.assertEqual(self.room.trajectories[-1].applied_rules[0].version, 1)
        self.room.approve_rule(self.lin_control, rule.rule_id)
        self.room.approve_rule(self.zhou_control, rule.rule_id)
        second_replay = self.room.re_enact()
        self.assertEqual(second_replay.applied_rules[0].version, 2)
        self.assertEqual(self.room.trajectories[-2].applied_rules[0].version, 1)

    def test_replay_context_only_carries_current_human_confirmed_rules(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id)
        self.room.approve_rule(self.zhou_control, rule.rule_id)
        spies = {
            owner: SpyAgent(agent) for owner, agent in self.room.agents.items()
        }
        self.room.agents = spies
        self.room.re_enact()
        for spy in spies.values():
            context = spy.contexts[-1]
            self.assertEqual(context.round_kind, "reenactment")
            self.assertEqual(len(context.confirmed_rules), 1)
            self.assertEqual(context.confirmed_rules[0].rule_id, rule.rule_id)
            self.assertEqual(context.confirmed_rules[0].version, 1)

    def test_exit_blocks_changes_but_preserves_rules_rounds_and_audit(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id)
        self.room.approve_rule(self.zhou_control, rule.rule_id)
        self.room.re_enact()
        before = self.room.snapshot()
        record = self.room.request_exit(self.lin_control, "先结束这次试演")
        self.assertEqual(record.actor, self.lin)
        self.assertTrue(self.room.exited)
        with self.assertRaisesRegex(PermissionError, "已退出"):
            self.room.re_enact()
        with self.assertRaisesRegex(PermissionError, "已退出"):
            self.room.edit_rule(
                self.zhou_control, rule.rule_id, "不应成功", "退出后不能修改"
            )
        with self.assertRaisesRegex(PermissionError, "已退出"):
            self.room.reject_rule(self.zhou_control, rule.rule_id, "不应成功")
        after = self.room.snapshot()
        self.assertEqual(after["status"], "exited")
        self.assertEqual(after["rules"], before["rules"])
        self.assertEqual(after["trajectories"], before["trajectories"])
        self.assertEqual(after["audit"][:-1], before["audit"])

    def test_report_and_snapshot_keep_private_profile_bodies_out_of_html(self):
        rule = self.one_rule()
        self.room.approve_rule(self.lin_control, rule.rule_id)
        self.room.approve_rule(self.zhou_control, rule.rule_id)
        self.room.re_enact()
        report = render_report(self.room)
        snapshot = self.room.snapshot()
        self.assertIn("关系试衣间", report)
        self.assertIn(rule.current.text, report)
        self.assertIn("演练进行中", report)
        self.assertNotIn("{_e(", report)
        self.assertNotIn("lin-p1", report)
        self.assertNotIn("zhou-p1", report)
        self.assertNotIn("合成记录：有早课的晚上", report)
        self.assertTrue(snapshot["synthetic_only"])
        self.assertEqual(snapshot["external_model_calls"], 0)

    def test_only_explicitly_synthetic_profiles_are_accepted(self):
        profiles, event, agents, _ = build_demo_fixtures()
        with self.assertRaisesRegex(ValueError, "合成画像"):
            SyntheticProfile(
                owner_id="synthetic-x",
                display_name="X",
                records=profiles[0].records,
                synthetic=False,
            )
        with self.assertRaisesRegex(ValueError, "synthetic-"):
            SyntheticProfile(
                owner_id="real-x",
                display_name="X",
                records=profiles[0].records,
            )

    def test_scripted_demo_is_offline_and_saves_traceable_artifacts(self):
        with patch("socket.socket", side_effect=AssertionError("不允许联网")):
            room = run_scripted_demo()
            with tempfile.TemporaryDirectory() as temp:
                json_path, html_path = save_outputs(room, Path(temp))
                state = json.loads(json_path.read_text(encoding="utf-8"))
                html = html_path.read_text(encoding="utf-8")
        self.assertEqual(len(room.trajectories), 2)
        self.assertEqual(len(room.confirmed_rules()), 2)
        self.assertEqual(room.trajectories[0].kind, "initial")
        self.assertEqual(room.trajectories[1].kind, "reenactment")
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(len(state["rules"][0]["versions"]), 2)
        self.assertEqual(state["rules"][0]["current_version"], 2)
        self.assertEqual(state["rules"][0]["versions"][1]["created_by"], "synthetic-zhou")
        self.assertTrue(
            any(
                item["version"] == 1
                and item["actor"] == "synthetic-lin"
                and item["decision"] == "approve"
                for item in state["rules"][0]["approval_history"]
            )
        )
        self.assertIn("查看 1 个旧版本", html)


if __name__ == "__main__":
    unittest.main()
