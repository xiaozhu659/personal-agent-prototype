"""Focused offline tests for the v34 decision-driven life simulation."""

from dataclasses import replace
import json
from pathlib import Path
import socket
import sys
import unittest


HERE = Path(__file__).resolve().parent
V34_ROOT = HERE.parent
V33_ROOT = V34_ROOT.parent / "v33"
for _path in (str(V34_ROOT), str(V33_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from contracts import (  # noqa: E402
    DecisionProviderSnapshot,
    canonical_json,
    canonical_sha256,
)
from demo_v34 import run_all  # noqa: E402
from life_cases import LIN, WEN, build_life_cases  # noqa: E402
from life_engine import (  # noqa: E402
    LifeEngineError,
    run_life_simulation,
)
from offline_provider import OfflineDecisionProvider  # noqa: E402


def _case(case_id: str):
    return next(
        item for item in build_life_cases()
        if item.case_id == case_id
    )


class RecordingProvider:
    provider_id = "v34-test-recording-wrapper"
    model_id = "offline-recording"

    def __init__(self) -> None:
        self.inner = OfflineDecisionProvider()
        self.contexts = []

    def snapshot(self) -> DecisionProviderSnapshot:
        snapshot = self.inner.snapshot()
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=snapshot.decision_calls,
            external_model_calls=snapshot.external_model_calls,
            extra={"wrapped_provider": snapshot.provider_id},
        )

    def decide(self, context):
        self.contexts.append(context.to_dict())
        return self.inner.decide(context)


class DecisionDrivenLifeTests(unittest.TestCase):
    def test_multi_day_clock_is_ordered_and_closes_after_planned_days(self) -> None:
        outcome = run_life_simulation(_case("V34LIFE-A"))
        result = outcome.result
        self.assertEqual(result.planned_days, 4)
        self.assertEqual(result.days_started, 4)
        self.assertTrue(result.completed_planned_period)
        self.assertFalse(result.stopped_by_explicit_exit)
        self.assertEqual(result.timeline[0]["kind"], "simulation_event")
        self.assertEqual(
            result.timeline[-1]["kind"],
            "simulation_period_complete",
        )
        for index, entry in enumerate(result.timeline, start=1):
            self.assertEqual(entry["sequence"], index)
            self.assertTrue(entry["time_label"])
            self.assertIn("天", entry["time_label"])
            if index > 1:
                prior = result.timeline[index - 2]
                self.assertGreaterEqual(
                    (entry["day"], entry["minute"]),
                    (prior["day"], prior["minute"]),
                )
        self.assertEqual(result.counts["events_seen"], 4)
        self.assertEqual(result.counts["negotiations"], 3)

    def test_decisions_create_arrangement_that_changes_a_later_life_event(self) -> None:
        result = run_life_simulation(_case("V34LIFE-A")).result
        self.assertEqual(len(result.arrangements), 1)
        arrangement = result.arrangements[0]
        self.assertEqual(arrangement["event_id"], "V34A01")
        self.assertEqual(arrangement["status"], "observed_in_simulation")
        self.assertFalse(arrangement["human_confirmed"])
        self.assertEqual(arrangement["terms"]["scope"], "simulation_only")
        self.assertEqual(
            arrangement["terms"]["effects"],
            ["quiet_audio_in_simulation"],
        )
        self.assertEqual(arrangement["terms"]["start_minute"], 21 * 60 + 30)
        self.assertEqual(arrangement["terms"]["end_minute"], 22 * 60 + 10)
        self.assertEqual(len(arrangement["applied_entries"]), 3)

        kinds = [item["kind"] for item in result.timeline]
        self.assertIn("arrangement_created", kinds)
        self.assertIn("arrangement_started", kinds)
        self.assertIn("arrangement_observed", kinds)
        self.assertIn("standing_arrangement_applied", kinds)
        standing = next(
            item
            for item in result.timeline
            if item["kind"] == "standing_arrangement_applied"
        )
        self.assertEqual(standing["event_id"], "V34A02")
        self.assertEqual(
            standing["rule_id"],
            arrangement["arrangement_id"],
        )
        self.assertEqual(
            arrangement["applied_entries"][-1],
            standing["entry_id"],
        )
        second_day_negotiations = [
            item for item in result.negotiations
            if item["event_id"] == "V34A02"
        ]
        self.assertEqual(second_day_negotiations, [])
        self.assertEqual(
            result.counts["events_resolved_by_standing_arrangement"],
            1,
        )

    def test_changing_one_private_constraint_changes_life_outcome(self) -> None:
        original = _case("V34LIFE-A")
        original_result = run_life_simulation(original).result
        self.assertEqual(
            [item["action"] for item in original_result.negotiations[0]["decisions"]],
            ["propose", "counterpropose", "accept_trial"],
        )
        self.assertEqual(
            original_result.arrangements[0]["terms"]["start_minute"],
            21 * 60 + 30,
        )

        first_event = original.events[0]
        flexible_wen = replace(
            first_event.states[WEN],
            acceptable_start_minute=21 * 60,
            acceptable_end_minute=22 * 60 + 50,
        )
        changed_event = replace(
            first_event,
            states={
                LIN: first_event.states[LIN],
                WEN: flexible_wen,
            },
        )
        changed = replace(
            original,
            events=(changed_event,) + original.events[1:],
        )
        changed_result = run_life_simulation(changed).result
        self.assertEqual(
            [item["action"] for item in changed_result.negotiations[0]["decisions"]],
            ["propose", "accept_trial"],
        )
        self.assertEqual(
            changed_result.arrangements[0]["terms"]["start_minute"],
            22 * 60,
        )
        self.assertNotEqual(
            original_result.report_sha256,
            changed_result.report_sha256,
        )

    def test_refusal_and_deferral_do_not_create_arrangements(self) -> None:
        result = run_life_simulation(_case("V34LIFE-A")).result
        open_kinds = {item["kind"] for item in result.open_items}
        self.assertEqual(
            open_kinds,
            {"unaccepted_proposal", "deferred_topic"},
        )
        self.assertEqual(
            {item["event_id"] for item in result.open_items},
            {"V34A03", "V34A04"},
        )
        self.assertTrue(
            all(not item["decided_by_agent"] for item in result.open_items)
        )
        self.assertTrue(
            all(not item["reality_action_taken"] for item in result.open_items)
        )
        self.assertEqual(
            [item["event_id"] for item in result.arrangements],
            ["V34A01"],
        )

    def test_boundary_does_not_interrupt_simulation_but_remains_for_human(self) -> None:
        result = run_life_simulation(_case("V34LIFE-B")).result
        actions = [
            item["action"]
            for item in result.negotiations[0]["decisions"]
        ]
        self.assertEqual(
            actions,
            ["propose", "hold_boundary", "counterpropose", "accept_trial"],
        )
        self.assertTrue(result.completed_planned_period)
        self.assertFalse(result.stopped_by_explicit_exit)
        self.assertEqual(len(result.pending_human), 1)
        pending = result.pending_human[0]
        self.assertEqual(pending["kind"], "reality_decision")
        self.assertTrue(pending["human_confirmation_required"])
        self.assertFalse(pending["reality_action_taken"])
        self.assertEqual(result.open_items, [])
        arrangement = result.arrangements[0]
        self.assertEqual(
            arrangement["terms"]["effects"],
            ["simulation_reminder_board"],
        )
        self.assertNotIn(
            "send_real_medication_reminder",
            arrangement["terms"]["effects"],
        )
        self.assertEqual(arrangement["status"], "observed_in_simulation")

    def test_explicit_exit_truncates_future_events_and_agent_actions(self) -> None:
        result = run_life_simulation(_case("V34LIFE-C")).result
        self.assertTrue(result.stopped_by_explicit_exit)
        self.assertFalse(result.completed_planned_period)
        self.assertEqual(result.days_started, 2)
        self.assertEqual(
            [item["event_id"] for item in result.negotiations],
            ["V34C01", "V34C02"],
        )
        self.assertNotIn("V34C03", json.dumps(result.to_dict(), ensure_ascii=False))
        self.assertNotIn("V34C04", json.dumps(result.to_dict(), ensure_ascii=False))
        self.assertTrue(
            all(entry["day"] <= 2 for entry in result.timeline)
        )
        stop = next(
            item
            for item in result.timeline
            if item["entry_id"] == result.stopped_at_entry_id
        )
        self.assertEqual(stop["kind"], "simulation_stopped_explicit_exit")
        statuses = {
            item["actor_id"]: item["status"]
            for item in result.final_agents
        }
        self.assertEqual(statuses[WEN], "exited_simulation")
        self.assertEqual(
            statuses[LIN],
            "active_when_exit_stopped_run",
        )
        self.assertFalse(
            any(
                item["kind"] == "simulation_period_complete"
                for item in result.timeline
            )
        )

    def test_each_agent_receives_only_own_private_memory_and_public_history(self) -> None:
        provider = RecordingProvider()
        outcome = run_life_simulation(
            _case("V34LIFE-A"),
            provider=provider,
        )
        later_contexts = [
            item for item in provider.contexts
            if item["scenario"]["scenario_id"] in {"V34A03", "V34A04"}
        ]
        self.assertTrue(later_contexts)
        for context in later_contexts:
            actor_id = context["actor_id"]
            other_id = WEN if actor_id == LIN else LIN
            serialized = canonical_json(context)
            own_texts = [
                item["text"]
                for item in outcome.private_memories[actor_id]
            ]
            other_memory_ids = {
                item["memory_id"]
                for item in outcome.private_memories[other_id]
            }
            self.assertTrue(own_texts)
            self.assertTrue(
                any(text in serialized for text in own_texts)
            )
            self.assertEqual(
                context["private_state"]["actor_id"],
                actor_id,
            )
            supplied_memory_ids = {
                item["fact_id"]
                for item in context["private_state"]["facts"]
                if item["fact_id"].startswith("memory-")
            }
            self.assertTrue(
                supplied_memory_ids.intersection({
                    item["memory_id"]
                    for item in outcome.private_memories[actor_id]
                })
            )
            self.assertFalse(
                supplied_memory_ids.intersection(other_memory_ids)
            )

        public = json.dumps(
            outcome.to_public_dict(),
            ensure_ascii=False,
        )
        self.assertNotIn('"private_memories"', public)
        cited_memory_texts = {
            citation["statement"]
            for negotiation in outcome.to_public_dict()["negotiations"]
            for decision in negotiation["decisions"]
            for citation in decision["basis"]
            if citation["source_id"].startswith("memory-")
        }
        for memories in outcome.private_memories.values():
            for memory in memories:
                if memory["text"] in cited_memory_texts:
                    # Public basis citations are voluntary public speech.
                    self.assertIn(memory["text"], public)
                else:
                    self.assertNotIn(memory["text"], public)
                    self.assertNotIn(memory["memory_id"], public)

    def test_private_memory_hashes_match_internal_private_records(self) -> None:
        outcome = run_life_simulation(_case("V34LIFE-A"))
        by_actor = {
            item["actor_id"]: item
            for item in outcome.result.final_agents
        }
        for actor_id, memories in outcome.private_memories.items():
            self.assertEqual(
                by_actor[actor_id]["private_memory_count"],
                len(memories),
            )
            self.assertEqual(
                by_actor[actor_id]["private_memory_sha256"],
                canonical_sha256(memories),
            )

    def test_every_saved_arrangement_is_simulation_only_and_unconfirmed(self) -> None:
        for case in build_life_cases():
            result = run_life_simulation(case).result
            for arrangement in result.arrangements:
                self.assertEqual(
                    arrangement["terms"]["scope"],
                    "simulation_only",
                )
                self.assertFalse(arrangement["human_confirmed"])
                self.assertEqual(
                    arrangement["terms_sha256"],
                    canonical_sha256(arrangement["terms"]),
                )
            self.assertEqual(result.external_model_calls, 0)
            self.assertFalse(result.api_key_access)
            self.assertFalse(result.real_profile_access)

    def test_reports_are_stable_and_reseal_from_public_fields(self) -> None:
        case = _case("V34LIFE-A")
        first = run_life_simulation(case).result
        second = run_life_simulation(case).result
        self.assertEqual(first.report_sha256, second.report_sha256)
        material = first.to_dict()
        stored = material.pop("report_sha256")
        self.assertEqual(stored, canonical_sha256(material))

    def test_offline_development_runs_with_sockets_disabled(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args, **_kwargs):
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied
        socket.create_connection = denied
        try:
            development, summary = run_all()
        finally:
            socket.socket.connect = original_connect
            socket.create_connection = original_create
        self.assertEqual(development["external_model_calls"], 0)
        self.assertEqual(summary["case_count"], 3)
        self.assertEqual(summary["completed_case_count"], 2)
        self.assertEqual(summary["explicit_exit_case_count"], 1)
        self.assertEqual(summary["arrangement_count"], 3)
        self.assertEqual(summary["standing_arrangement_reuse_count"], 1)
        self.assertFalse(development["formal_holdout"])
        self.assertFalse(development["generative_model"])

    def test_invalid_planned_period_or_late_event_fails_closed(self) -> None:
        case = _case("V34LIFE-A")
        with self.assertRaises(LifeEngineError) as days_error:
            run_life_simulation(replace(case, planned_days=0))
        self.assertEqual(
            days_error.exception.code,
            "PLANNED_DAYS_INVALID",
        )
        first = case.events[0]
        late = replace(
            first,
            minute=first.scenario.start_window_minute + 1,
        )
        with self.assertRaises(LifeEngineError) as late_error:
            run_life_simulation(
                replace(case, events=(late,) + case.events[1:])
            )
        self.assertEqual(
            late_error.exception.code,
            "EVENT_AFTER_WINDOW_START",
        )


if __name__ == "__main__":
    unittest.main()
