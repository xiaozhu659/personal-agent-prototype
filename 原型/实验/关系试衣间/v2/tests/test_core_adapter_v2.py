"""Offline contract tests for the v2 personal-core adapter."""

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

from core_adapter import CoreAgentAdapter, ScenarioProbe
from core import Answer, Evidence
from core_report import adapter_summary, render_report
from core_synthetic import build_core_fixtures
from engine import RelationshipRoom
from models import (
    ClarificationStatus,
    PositionState,
    RuleStatus,
    Stance,
)
from run_core_demo import (
    _accept_initiative,
    _resolve_movie_gaps,
    build_room,
    run_scripted_demo,
    save_outputs,
)
from storage import Storage


class SpyAgent:
    offline_synthetic = True

    def __init__(self, delegate: CoreAgentAdapter) -> None:
        self.delegate = delegate
        self.owner_id = delegate.owner_id
        self.contexts = []

    def respond(self, context):
        self.contexts.append(context)
        return self.delegate.respond(context)

    def negotiate(self, context):
        self.contexts.append(context)
        return self.delegate.negotiate(context)


class CoreAdapterV2Tests(unittest.TestCase):
    def accept_and_run_movie(self):
        room, fixture = build_room()
        _accept_initiative(room, fixture.initiative)
        room.run_event(fixture.events[0].event_id)
        return room, fixture

    def rules_ready_room(self):
        room, fixture = self.accept_and_run_movie()
        movie_id = fixture.events[0].event_id
        _resolve_movie_gaps(room, movie_id)
        room.run_negotiation(movie_id)
        drafts = room.propose_from(fixture.coordinator)
        for draft in drafts:
            for owner_id in room.participants:
                room.approve_rule(room.human_control(owner_id), draft.rule_id)
        return room, fixture

    def test_each_agent_uses_its_own_in_memory_store(self):
        fixture = build_core_fixtures()
        self.assertIsNot(
            fixture.stores["synthetic-lin"],
            fixture.stores["synthetic-zhou"],
        )
        lin_ids = {
            entry.id for entry in fixture.stores["synthetic-lin"].list_entries()
        }
        zhou_ids = {
            entry.id for entry in fixture.stores["synthetic-zhou"].list_entries()
        }
        self.assertEqual(lin_ids, {"lin-p1", "lin-p2", "lin-p3"})
        self.assertEqual(zhou_ids, {"zhou-p1", "zhou-p2"})
        self.assertTrue(lin_ids.isdisjoint(zhou_ids))
        self.assertTrue(all(profile.synthetic for profile in fixture.profiles))

    def test_adapter_refuses_disk_backed_storage(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Storage(str(Path(temp) / "should-not-connect.db"))
            try:
                with self.assertRaisesRegex(ValueError, "内存中的合成画像库"):
                    CoreAgentAdapter("synthetic-test", store, {})
            finally:
                store.close()

    def test_core_answers_map_confirmed_inference_and_unknown(self):
        room, fixture = self.accept_and_run_movie()
        trajectory = room.latest_trajectory
        by_owner = {
            response.owner_id: {item.topic: item for item in response.positions}
            for response in trajectory.responses
        }
        lin = by_owner["synthetic-lin"]
        zhou = by_owner["synthetic-zhou"]
        self.assertIs(lin["movie_plan"].state, PositionState.CONFIRMED)
        self.assertEqual(lin["movie_plan"].evidence_refs, ("lin-p1",))
        self.assertIs(lin["visit_process"].state, PositionState.INFERENCE)
        self.assertEqual(
            set(lin["visit_process"].evidence_refs),
            {"lin-p2", "lin-p3"},
        )
        self.assertIs(zhou["visit_process"].state, PositionState.CONFIRMED)
        self.assertEqual(zhou["visit_process"].evidence_refs, ("zhou-p2",))
        for owner_id in room.participants:
            unknown = by_owner[owner_id]["invite_scope"]
            self.assertIs(unknown.state, PositionState.UNKNOWN)
            self.assertEqual(unknown.evidence_refs, ())
            self.assertTrue(unknown.follow_up)

    def test_conflicting_evidence_status_is_conservatively_unknown(self):
        agent = next(iter(build_core_fixtures().agents.values()))
        probe = ScenarioProbe(
            "topic",
            "合成检查",
            "不会实际调用",
            Stance.SUPPORT,
        )
        answer = Answer(
            "同一回答混有未知缺口。",
            [
                Evidence("own-1", "用户确认", "中", "合成", "本机"),
                Evidence("own-2", "尚未知晓", "未评估", "合成", "本机"),
            ],
        )
        position = agent._position_from_answer(probe, answer)
        self.assertIs(position.state, PositionState.UNKNOWN)
        self.assertEqual(position.evidence_refs, ())
        self.assertIs(position.stance, Stance.UNSURE)

    def test_core_unknown_pauses_with_its_follow_up_question(self):
        room, fixture = self.accept_and_run_movie()
        gaps = [
            item for item in room.clarifications if item.topic == "invite_scope"
        ]
        self.assertEqual(len(gaps), 2)
        self.assertTrue(all(item.status is ClarificationStatus.OPEN for item in gaps))
        self.assertTrue(all(item.question for item in gaps))
        with self.assertRaisesRegex(PermissionError, "待本人处理"):
            room.run_negotiation(fixture.events[0].event_id)

    def test_initial_context_is_owner_scoped_and_outputs_cite_only_own_records(self):
        room, fixture = build_room()
        _accept_initiative(room, fixture.initiative)
        spies = {
            owner_id: SpyAgent(agent) for owner_id, agent in room.agents.items()
        }
        room.agents = spies
        trajectory = room.run_event(fixture.events[0].event_id)
        for owner_id, spy in spies.items():
            context = spy.contexts[0]
            self.assertEqual(context.owner_id, owner_id)
            self.assertEqual(context.profile.owner_id, owner_id)
            self.assertEqual(context.public_messages, ())
            self.assertEqual(context.owner_clarifications, ())
            other_id = next(item for item in room.participants if item != owner_id)
            payload = json.dumps(asdict(context), ensure_ascii=False, default=str)
            other_records = room.profiles[other_id].records
            self.assertTrue(
                all(record.record_id not in payload for record in other_records)
            )
            self.assertTrue(
                all(record.summary not in payload for record in other_records)
            )
        profile_records = {
            owner_id: {record.record_id for record in room.profiles[owner_id].records}
            for owner_id in room.participants
        }
        for response in trajectory.responses:
            for position in response.positions:
                self.assertTrue(
                    set(position.evidence_refs).issubset(
                        profile_records[response.owner_id]
                    )
                )

    def test_only_owner_authorized_clarification_becomes_public(self):
        room, fixture = self.accept_and_run_movie()
        movie_id = fixture.events[0].event_id
        _resolve_movie_gaps(room, movie_id)
        private_text = "这次我本人可以参加，但请只按这一次理解，别写成每周习惯。"
        public_text = "这次最多接受一位访客，22:30 前离开；不表示以后自动接受。"
        messages = room.run_negotiation(movie_id)
        public = "\n".join(item.text for item in messages)
        self.assertIn(public_text, public)
        self.assertNotIn(private_text, public)
        state = json.dumps(room.snapshot(), ensure_ascii=False)
        report = render_report(room)
        self.assertNotIn(private_text, state)
        self.assertNotIn(private_text, report)
        zhou_candidates = room.list_profile_candidates(
            room.human_control("synthetic-zhou")
        )
        self.assertEqual(zhou_candidates[0].text, private_text)

    def test_sequential_negotiation_reads_core_and_keeps_private_context_separate(self):
        room, fixture = self.accept_and_run_movie()
        movie_id = fixture.events[0].event_id
        _resolve_movie_gaps(room, movie_id)
        spies = {
            owner_id: SpyAgent(agent) for owner_id, agent in room.agents.items()
        }
        room.agents = spies
        created = room.run_negotiation(movie_id)
        lin_context = next(
            context
            for context in spies["synthetic-lin"].contexts
            if context.round_kind == "negotiation"
        )
        zhou_context = next(
            context
            for context in spies["synthetic-zhou"].contexts
            if context.round_kind == "negotiation"
        )
        self.assertEqual(lin_context.public_messages, ())
        self.assertTrue(
            all(
                message.sender_id == "synthetic-lin"
                for message in zhou_context.public_messages
            )
        )
        self.assertTrue(
            all(
                clarification.answer
                != "这次我本人可以参加，但请只按这一次理解，别写成每周习惯。"
                for clarification in zhou_context.owner_clarifications
            )
        )
        self.assertEqual(len(created), 3)
        self.assertTrue(any(item.kind.value == "clarification" for item in created))
        self.assertTrue(any(item.kind.value == "response" for item in created))
        for agent in room.agents.values():
            self.assertEqual(agent.delegate.stats["negotiation_questions"], 1)

    def test_rule_replay_reuses_version_and_skips_matching_core_questions(self):
        room, fixture = self.rules_ready_room()
        self.assertTrue(
            all(room.rule_status(rule) is RuleStatus.CONFIRMED for rule in room.rules)
        )
        before = {
            owner_id: dict(agent.stats) for owner_id, agent in room.agents.items()
        }
        replay = room.re_enact(fixture.events[0].event_id)
        for owner_id, agent in room.agents.items():
            delta = agent.stats["respond_questions"] - before[owner_id]["respond_questions"]
            self.assertEqual(delta, 1)
            self.assertEqual(agent.stats["rule_applications"] - before[owner_id]["rule_applications"], 2)
            positions = {
                position.topic: position
                for position in replay.responses[room.participants.index(owner_id)].positions
            }
            self.assertIs(
                positions["movie_plan"].state,
                PositionState.CONFIRMED_RULE,
            )
            self.assertIs(
                positions["invite_scope"].state,
                PositionState.CONFIRMED_RULE,
            )
            self.assertTrue(positions["movie_plan"].rule_refs[0].endswith("@v1"))

    def test_second_event_reuses_rule_and_pauses_on_new_cleanup_unknowns(self):
        room = run_scripted_demo()
        cleanup_id = "synthetic-dorm-next-morning-cleanup"
        cleanup = next(
            item
            for item in room.trajectories
            if item.event_id == cleanup_id and item.kind == "initial"
        )
        for response in cleanup.responses:
            positions = {item.topic: item for item in response.positions}
            self.assertIs(
                positions["movie_plan"].state,
                PositionState.CONFIRMED_RULE,
            )
            self.assertIs(
                positions["post_movie_cleanup"].state,
                PositionState.UNKNOWN,
            )
        cleanup_gaps = [
            item for item in room.clarifications if item.event_id == cleanup_id
        ]
        self.assertEqual(len(cleanup_gaps), 2)
        self.assertTrue(
            all(item.status is ClarificationStatus.KEPT_UNKNOWN for item in cleanup_gaps)
        )

    def test_scripted_demo_is_zero_network_and_artifacts_are_audit_safe(self):
        private_text = "这次我本人可以参加，但请只按这一次理解，别写成每周习惯。"
        with patch("socket.socket", side_effect=AssertionError("不允许联网")):
            room = run_scripted_demo()
            report = render_report(room)
            with tempfile.TemporaryDirectory() as temp:
                state_path, manual_path, html_path = save_outputs(room, Path(temp))
                state = json.loads(state_path.read_text(encoding="utf-8"))
                manual = json.loads(manual_path.read_text(encoding="utf-8"))
                html = html_path.read_text(encoding="utf-8")
        self.assertEqual(state["schema"], "relationship-fitting-room-v2-core-adapter")
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(state["personal_core_adapter"]["totals"]["external_model_calls"], 0)
        self.assertEqual(state["personal_core_adapter"]["totals"]["respond_questions"], 10)
        self.assertEqual(state["personal_core_adapter"]["totals"]["negotiation_questions"], 2)
        self.assertEqual(state["personal_core_adapter"]["totals"]["rule_applications"], 6)
        self.assertTrue(state["personal_core_adapter"]["separate_in_memory_stores"])
        self.assertEqual(len(state["events"]), 2)
        self.assertEqual(len(state["trajectories"]), 3)
        self.assertEqual(len(state["messages"]), 3)
        self.assertEqual(len(state["rules"]), 2)
        self.assertEqual(len(state["comparisons"]), 1)
        self.assertEqual(manual["manual_schema"], "relationship-manual-v1")
        self.assertEqual(len(manual["confirmed_rules"]), 2)
        self.assertIn("个人核心适配", html)
        self.assertIn("外部模型调用 0", html)
        self.assertNotIn(private_text, html)
        self.assertNotIn(private_text, report)
        self.assertNotIn(private_text, json.dumps(state, ensure_ascii=False))
        self.assertNotIn("{_e(", html)

    def test_reviewed_candidate_never_auto_writes_to_the_store(self):
        room = run_scripted_demo()
        lin = "synthetic-lin"
        candidate = room.list_profile_candidates(room.human_control(lin))[0]
        self.assertFalse(candidate.applied_to_profile)
        stored = {
            entry.id for entry in room.agents[lin]._store.list_entries()
        }
        self.assertEqual(stored, {"lin-p1", "lin-p2", "lin-p3"})
        self.assertNotIn(
            "这次最多接受一位访客",
            json.dumps(
                [asdict(entry) for entry in room.agents[lin]._store.list_entries()],
                ensure_ascii=False,
            ),
        )

    def test_only_synthetic_owner_ids_enter_the_adapter(self):
        store = Storage(":memory:")
        try:
            with self.assertRaisesRegex(ValueError, "synthetic-"):
                CoreAgentAdapter("real-person", store, {})
        finally:
            store.close()

    def test_adapter_summary_exposes_counts_not_profile_content(self):
        room = run_scripted_demo()
        payload = json.dumps(adapter_summary(room), ensure_ascii=False)
        self.assertIn("existing_local_core_without_model_adapter", payload)
        self.assertNotIn("有早课的晚上", payload)
        self.assertNotIn("model_api", payload)


if __name__ == "__main__":
    unittest.main()
