"""Offline contract tests for relationship fitting room v1."""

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
    CandidateStatus,
    ClarificationStatus,
    InitiativeDecision,
    InitiativeStatus,
    RuleStatus,
    SyntheticProfile,
)
from report import render_report
from run_demo import (
    _accept_demo_initiative,
    _resolve_movie_gaps,
    build_room,
    run_scripted_demo,
    save_outputs,
)


class SpyAgent:
    offline_synthetic = True

    def __init__(self, delegate):
        self.delegate = delegate
        self.owner_id = delegate.owner_id
        self.contexts = []

    def respond(self, context):
        self.contexts.append(context)
        return self.delegate.respond(context)

    def negotiate(self, context):
        self.contexts.append(context)
        return self.delegate.negotiate(context)


class MultiAgentV1Tests(unittest.TestCase):
    def setUp(self):
        self.room, self.coordinator, self.event_ids = build_room()
        self.lin, self.zhou = self.room.participants
        self.controls = {
            owner: self.room.human_control(owner) for owner in self.room.participants
        }

    def accept_and_run_movie(self):
        _accept_demo_initiative(self.room)
        self.room.run_event(self.event_ids[0])

    def ready_for_rules(self):
        self.accept_and_run_movie()
        _resolve_movie_gaps(self.room)
        self.room.run_negotiation(self.event_ids[0])
        self.room.propose_from(self.coordinator)
        return self.room.rules[tuple(self.room.rules)[0]]

    def test_agent_initiative_needs_both_humans_before_event_runs(self):
        proposal = self.room.agents[self.zhou].initiative
        initiative = self.room.propose_initiative(proposal)
        self.assertEqual(initiative.proposer_id, self.zhou)
        self.assertEqual(self.room.initiative_status(initiative), InitiativeStatus.PENDING)
        with self.assertRaisesRegex(PermissionError, "双方真人同意"):
            self.room.run_event(self.event_ids[0])
        self.room.decide_initiative(
            self.controls[self.zhou],
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
        )
        self.assertEqual(
            self.room.initiative_status(initiative),
            InitiativeStatus.PARTIALLY_ACCEPTED,
        )
        with self.assertRaisesRegex(PermissionError, "双方真人同意"):
            self.room.run_event(self.event_ids[0])
        self.room.decide_initiative(
            self.controls[self.lin],
            initiative.initiative_id,
            InitiativeDecision.ACCEPT,
        )
        self.assertEqual(self.room.initiative_status(initiative), InitiativeStatus.ACCEPTED)
        self.assertEqual(self.room.run_event(self.event_ids[0]).kind, "initial")

    def test_one_human_can_decline_agent_initiated_simulation(self):
        initiative = self.room.propose_initiative(self.room.agents[self.zhou].initiative)
        self.room.decide_initiative(
            self.controls[self.lin],
            initiative.initiative_id,
            InitiativeDecision.DECLINE,
            "本次不想演练",
        )
        self.assertEqual(self.room.initiative_status(initiative), InitiativeStatus.DECLINED)
        with self.assertRaisesRegex(PermissionError, "双方真人同意"):
            self.room.run_event(self.event_ids[0])

    def test_initial_contexts_are_owner_scoped_and_do_not_copy_other_answers(self):
        _accept_demo_initiative(self.room)
        spies = {
            owner: SpyAgent(agent) for owner, agent in self.room.agents.items()
        }
        self.room.agents = spies
        self.room.run_event(self.event_ids[0])
        lin_context = spies[self.lin].contexts[0]
        zhou_context = spies[self.zhou].contexts[0]
        self.assertEqual(lin_context.profile.owner_id, self.lin)
        self.assertEqual(zhou_context.profile.owner_id, self.zhou)
        self.assertEqual(lin_context.public_history, ())
        self.assertEqual(lin_context.public_messages, ())
        self.assertEqual(lin_context.owner_clarifications, ())
        lin_payload = json.dumps(asdict(lin_context), ensure_ascii=False, default=str)
        zhou_payload = json.dumps(asdict(zhou_context), ensure_ascii=False, default=str)
        self.assertNotIn("zhou-p1", lin_payload)
        self.assertNotIn("周（合成）", lin_context.profile.display_name)
        self.assertNotIn("lin-p1", zhou_payload)
        self.assertNotIn("林（合成）", zhou_context.profile.display_name)

    def test_unknowns_pause_and_only_the_interrogated_owner_can_answer(self):
        self.accept_and_run_movie()
        self.assertEqual(len(self.room.clarifications), 3)
        request = self.room.clarifications[0]
        with self.assertRaisesRegex(PermissionError, "本人可以回答"):
            self.room.answer_clarification(
                self.controls[self.zhou if request.owner_id == self.lin else self.lin],
                request.request_id,
                "越权回答",
            )
        with self.assertRaisesRegex(PermissionError, "待本人处理"):
            self.room.run_negotiation(self.event_ids[0])
        self.room.keep_unknown(self.controls[request.owner_id], request.request_id)
        self.assertEqual(
            self.room.clarifications[0].status, ClarificationStatus.KEPT_UNKNOWN
        )

    def test_private_reply_is_not_sent_to_other_agent_or_public_report(self):
        self.accept_and_run_movie()
        request = next(
            item
            for item in self.room.clarifications
            if item.owner_id == self.lin and item.topic == "invite_scope"
        )
        secret = "只在本人本机保留的私人补充：周六下午我要复习。"
        self.room.answer_clarification(
            self.controls[self.lin],
            request.request_id,
            secret,
            use_in_simulation=False,
            propose_profile_update=True,
        )
        for item in tuple(self.room.clarifications):
            if item.status is ClarificationStatus.OPEN:
                self.room.keep_unknown(self.controls[item.owner_id], item.request_id)
        spies = {
            owner: SpyAgent(agent) for owner, agent in self.room.agents.items()
        }
        self.room.agents = spies
        self.room.run_negotiation(self.event_ids[0])
        lin_payload = json.dumps(
            asdict(spies[self.lin].contexts[0]), ensure_ascii=False, default=str
        )
        zhou_payload = json.dumps(
            asdict(spies[self.zhou].contexts[0]), ensure_ascii=False, default=str
        )
        self.assertNotIn(secret, lin_payload)
        self.assertNotIn(secret, zhou_payload)
        public = json.dumps(self.room.snapshot(), ensure_ascii=False)
        report = render_report(self.room)
        self.assertNotIn(secret, public)
        self.assertNotIn(secret, report)
        candidate = self.room.list_profile_candidates(self.controls[self.lin])[0]
        self.assertEqual(candidate.text, secret)
        self.assertFalse(candidate.applied_to_profile)

    def test_profile_candidate_requires_owner_review_and_never_auto_applies(self):
        self.accept_and_run_movie()
        request = next(
            item for item in self.room.clarifications if item.owner_id == self.lin
        )
        text = "这次可以接待一位访客，不表示形成长期习惯。"
        self.room.answer_clarification(
            self.controls[self.lin],
            request.request_id,
            text,
            use_in_simulation=False,
            propose_profile_update=True,
        )
        candidate = self.room.list_profile_candidates(self.controls[self.lin])[0]
        self.assertEqual(candidate.status, CandidateStatus.PENDING)
        with self.assertRaises(PermissionError):
            self.room.review_profile_candidate(
                self.controls[self.zhou],
                candidate.candidate_id,
                CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW,
            )
        reviewed = self.room.review_profile_candidate(
            self.controls[self.lin],
            candidate.candidate_id,
            CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW,
        )
        self.assertEqual(reviewed.status, CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW)
        self.assertFalse(reviewed.applied_to_profile)
        self.assertEqual(self.room.profiles[self.lin].records[0].record_id, "lin-p1")
        self.assertNotIn("已写入画像", render_report(self.room))

    def test_public_negotiation_is_sequential_and_does_not_copy_other_private_context(self):
        _accept_demo_initiative(self.room)
        spies = {
            owner: SpyAgent(agent) for owner, agent in self.room.agents.items()
        }
        self.room.agents = spies
        self.room.run_event(self.event_ids[0])
        _resolve_movie_gaps(self.room)
        created = self.room.run_negotiation(self.event_ids[0])
        lin_neg = next(
            context
            for context in spies[self.lin].contexts
            if context.round_kind == "negotiation"
        )
        zhou_neg = next(
            context
            for context in spies[self.zhou].contexts
            if context.round_kind == "negotiation"
        )
        self.assertEqual(lin_neg.public_messages, ())
        self.assertTrue(all(item.sender_id == self.lin for item in zhou_neg.public_messages))
        self.assertNotIn(
            "散场后先停止播放",
            json.dumps(asdict(lin_neg), ensure_ascii=False, default=str),
        )
        self.assertTrue(
            any("散场后先停止播放" in item.answer for item in zhou_neg.owner_clarifications)
        )
        self.assertGreaterEqual(len(created), 6)
        self.assertTrue(any(item.reply_to for item in created))

    def test_single_approval_edit_and_replay_only_use_current_human_confirmed_rule(self):
        rule = self.ready_for_rules()
        with self.assertRaises(PermissionError):
            self.room.approve_rule(self.zhou, rule.rule_id, "Agent 冒充本人")
        self.room.approve_rule(self.controls[self.lin], rule.rule_id)
        self.assertEqual(
            self.room.rule_status(rule.rule_id), RuleStatus.PARTIALLY_APPROVED
        )
        with self.assertRaisesRegex(PermissionError, "双方真人"):
            self.room.re_enact(self.event_ids[0])
        edited = self.room.edit_rule(
            self.controls[self.zhou],
            rule.rule_id,
            "修改后的条款",
            "若次日有早课，22:30 前结束；不自动视为已经答应。",
        )
        self.assertEqual(edited.current.version, 2)
        self.assertEqual(self.room.rule_status(rule.rule_id), RuleStatus.PENDING)
        self.assertEqual(self.room.current_approvals(rule.rule_id), ())
        self.room.approve_rule(self.controls[self.lin], rule.rule_id)
        self.room.approve_rule(self.controls[self.zhou], rule.rule_id)
        replay = self.room.re_enact(self.event_ids[0])
        self.assertEqual(
            [(item.rule_id, item.version) for item in replay.applied_rules],
            [(rule.rule_id, 2)],
        )
        self.assertEqual(replay.responses[0].positions[1].rule_refs, (f"{rule.rule_id}@v2",))

    def test_second_event_keeps_confirmed_rule_and_pauses_on_new_unknowns(self):
        room = run_scripted_demo()
        movie_id, cleanup_id = self.event_ids
        cleanup_round = next(
            item
            for item in room.trajectories
            if item.event_id == cleanup_id and item.kind == "initial"
        )
        self.assertEqual(len(cleanup_round.applied_rules), 2)
        self.assertTrue(
            all(
                response.positions[0].state.value == "confirmed_rule"
                for response in cleanup_round.responses
            )
        )
        cleanup_gaps = [
            item
            for item in room.clarifications
            if item.event_id == cleanup_id and item.topic == "post_movie_cleanup"
        ]
        self.assertEqual(len(cleanup_gaps), 2)
        self.assertTrue(
            all(item.status is ClarificationStatus.KEPT_UNKNOWN for item in cleanup_gaps)
        )
        delta = room.compare_trajectories()
        self.assertGreaterEqual(delta.open_before, 3)
        self.assertLess(delta.open_after, delta.open_before)
        self.assertIn("movie_end", delta.newly_aligned_topics)
        self.assertIn("post_movie_cleanup", room.relationship_manual()["open_topics"][0]["topic"])

    def test_exit_blocks_future_actions_but_preserves_history_and_manual(self):
        room = run_scripted_demo()
        before = room.snapshot()
        room.request_exit(room.human_control(self.lin), "先结束合成演练")
        with self.assertRaisesRegex(PermissionError, "已退出"):
            room.re_enact(self.event_ids[0])
        with self.assertRaisesRegex(PermissionError, "已退出"):
            room.keep_unknown(
                room.human_control(self.zhou), room.clarifications[-1].request_id
            )
        with self.assertRaisesRegex(PermissionError, "已退出"):
            room.edit_rule(
                room.human_control(self.lin),
                next(iter(room.rules)),
                "不应成功",
                "退出后",
            )
        after = room.snapshot()
        self.assertEqual(after["status"], "exited")
        self.assertEqual(after["rules"], before["rules"])
        self.assertEqual(after["messages"], before["messages"])
        self.assertEqual(after["manual"], before["manual"])
        self.assertEqual(after["audit"][:-1], before["audit"])

    def test_report_manual_and_snapshot_are_audit_safe_and_have_no_template_leak(self):
        room = run_scripted_demo()
        report = render_report(room)
        snapshot = room.snapshot()
        self.assertIn("主动发起", report)
        self.assertIn("连续事件与生活轨迹", report)
        self.assertIn("公开协商", report)
        self.assertIn("关系使用说明书", report)
        self.assertIn("仍然开放", report)
        self.assertNotIn("{_e(", report)
        self.assertNotIn("合成记录：有早课的晚上", report)
        self.assertNotIn("lin-p1", report)
        self.assertNotIn("zhou-p1", report)
        self.assertTrue(snapshot["synthetic_only"])
        self.assertEqual(snapshot["external_model_calls"], 0)
        self.assertFalse(snapshot["profile_candidates"][0]["applied_to_profile"])
        self.assertNotIn("text", snapshot["profile_candidates"][0])
        self.assertEqual(len(snapshot["events"]), 2)
        self.assertEqual(len(snapshot["manual"]["confirmed_rules"]), 2)

    def test_only_explicit_synthetic_profiles_are_accepted(self):
        profiles, _, _, _ = build_room()[0].profiles.values(), None, None, None
        records = tuple(profiles)[0].records
        with self.assertRaisesRegex(ValueError, "合成画像"):
            SyntheticProfile("synthetic-x", "X", records, synthetic=False)
        with self.assertRaisesRegex(ValueError, "synthetic-"):
            SyntheticProfile("real-x", "X", records)

    def test_scripted_demo_is_offline_and_saves_traceable_artifacts(self):
        with patch("socket.socket", side_effect=AssertionError("不允许联网")):
            room = run_scripted_demo()
            with tempfile.TemporaryDirectory() as temp:
                json_path, manual_path, html_path = save_outputs(room, Path(temp))
                state = json.loads(json_path.read_text(encoding="utf-8"))
                manual = json.loads(manual_path.read_text(encoding="utf-8"))
                html = html_path.read_text(encoding="utf-8")
        self.assertEqual(state["schema"], "relationship-fitting-room-v1")
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(len(state["events"]), 2)
        self.assertEqual(len(state["trajectories"]), 3)
        self.assertEqual(len(state["rules"]), 2)
        self.assertTrue(all(item["status"] == "confirmed" for item in state["rules"]))
        self.assertEqual(len(state["messages"]), 6)
        self.assertEqual(len(state["comparisons"]), 1)
        self.assertEqual(manual["manual_schema"], "relationship-manual-v1")
        self.assertTrue(manual["simulation_only"])
        self.assertEqual(len(manual["confirmed_rules"]), 2)
        self.assertIn("双方公开协商", html)
        self.assertEqual(state["initiatives"][0]["status"], "accepted")
        self.assertEqual(state["profile_candidates"][0]["status"], "approved_for_profile_workflow")
        self.assertFalse(state["profile_candidates"][0]["applied_to_profile"])


if __name__ == "__main__":
    unittest.main()
