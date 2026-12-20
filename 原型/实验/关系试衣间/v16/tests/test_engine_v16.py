"""Mechanism tests for the v16 daily-planning dorm simulator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V16_ROOT = HERE.parent
if str(V16_ROOT) not in sys.path:
    sys.path.insert(0, str(V16_ROOT))

import engine  # noqa: E402


class EmergentEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = engine.run_autonomous("root-v16", {"seed": 15})
        cls.root_run = cls.root.run

    def test_one_start_completes_five_autonomous_days(self) -> None:
        self.assertEqual(self.root_run["engine_version"], "offline-synthetic-planning-agents-v2")
        self.assertTrue(self.root_run["is_fixture"])
        self.assertEqual(self.root_run["external_model_calls"], 0)
        stats = self.root_run["result"]["stats"]
        self.assertEqual(stats["simulated_hours"], 110)
        self.assertEqual(stats["planned_days"], 5)
        self.assertEqual(stats["timeline_nodes"], 12)
        self.assertEqual(stats["human_steps_required_to_finish"], 0)
        self.assertEqual(
            self.root_run["result"]["stop_reason"]["code"],
            "simulation_horizon_reached",
        )
        plans = [node for node in self.root_run["nodes"] if node["category"] == "自主计划"]
        self.assertEqual([node["day"] for node in plans], [1, 2, 3, 4, 5])
        self.assertTrue(all(node["outcome"]["status"] == "plan_recorded" for node in plans))

    def test_daily_plans_compete_instead_of_repeating_a_fixed_script(self) -> None:
        seed_seven = engine.run_autonomous("seed-seven", {"seed": 7}).run
        choices = seed_seven["result"]["stats"]["plan_choices"]
        self.assertGreater(choices["安静自习"], 0, choices)
        self.assertGreater(choices["外放线上活动"], 0, choices)
        self.assertNotEqual(seed_seven["external_calendar"], self.root_run["external_calendar"])
        self.assertNotEqual(seed_seven["trace_sha256"], self.root_run["trace_sha256"])
        repeated = engine.run_autonomous("root-v16", {"seed": 15}).run
        self.assertEqual(repeated["trace_sha256"], self.root_run["trace_sha256"])
        for plan_node in (
            node for node in self.root_run["nodes"] if node["category"] == "自主计划"
        ):
            for action in plan_node["actions"]:
                self.assertEqual(action["kind"], "plan")
                self.assertGreaterEqual(len(action["decision_trace"]["scores"]), 3)
                self.assertIn("synthetic_profile", {s["type"] for s in action["sources"]})

    def test_retrieved_memories_and_arrangements_change_later_morning_choices(
        self,
    ) -> None:
        first_conflict = self.root_run["nodes"][2]
        later_plan = next(
            node
            for node in self.root_run["nodes"]
            if node["category"] == "自主计划" and node["day"] == 3
        )
        self.assertEqual(first_conflict["outcome"]["status"], "resolved")
        later_tang = later_plan["actions"][1]
        self.assertEqual(later_tang["decision_trace"]["selected_option"], "tang_headphones")
        self.assertEqual(
            later_tang["decision_trace"]["applied_arrangement_id"],
            "ARR-01",
        )
        self.assertIn(
            "ARR-01",
            [source["id"] for source in later_tang["sources"]],
        )
        self.assertTrue(
            any(
                source["type"] == "memory"
                and source.get("retrieval_score") is not None
                for source in later_tang["sources"]
            )
        )
        self.assertTrue(
            any(
                "quiet_plan" in memory["matched_tags"]
                for memory in later_tang["retrieved_memories"]
            )
        )
        observation = next(
            node for node in self.root_run["nodes"] if node["category"] == "安排的后续影响"
        )
        observed_action = observation["actions"][0]
        self.assertEqual(observation["outcome"]["status"], "resolved_by_plan")
        self.assertEqual(observation["rule_applied"], "ARR-01")
        self.assertEqual(
            observed_action["decision_trace"]["basis"],
            "observation_of_morning_plan",
        )
        self.assertEqual(
            observed_action["decision_trace"]["source_action_id"],
            later_tang["id"],
        )
        self.assertEqual(
            [item["id"] for item in self.root_run["result"]["simulated_arrangements"]],
            ["ARR-02", "ARR-01"],
        )

    def test_unproxyable_question_is_reported_after_run_without_pausing(self) -> None:
        guest = next(node for node in self.root_run["nodes"] if node["category"] == "不可代理边界")
        self.assertEqual(guest["outcome"]["status"], "continued_with_boundary")
        self.assertEqual(guest["pending_human_id"], "PH-01")
        self.assertIn("不能由模拟偏好代替", guest["actions"][0]["private_reason"])
        later = [node for node in self.root_run["nodes"] if node["offset_hours"] > guest["offset_hours"]]
        self.assertTrue(later)
        pending = self.root_run["result"]["pending_human_decisions"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "awaiting_real_person_after_run")
        self.assertIn("不进入", pending[0]["simulation_default"])
        for action in guest["actions"]:
            self.assertEqual(action["decision_trace"]["basis"], "hard_boundary")

    def test_agents_read_only_their_own_profiles_and_private_memories(self) -> None:
        prefixes = {
            engine.SHEN: ("S-", "M-S-"),
            engine.TANG: ("T-", "M-T-"),
        }
        for node in self.root_run["nodes"]:
            for action in node["actions"]:
                profile_prefix, memory_prefix = prefixes[action["actor_id"]]
                for source in action["sources"]:
                    if source["type"] == "synthetic_profile":
                        self.assertTrue(source["id"].startswith(profile_prefix), source)
                    if source["type"] == "memory":
                        self.assertTrue(source["id"].startswith(memory_prefix), source)
        self.assertNotIn("checkpoints", self.root_run)
        self.assertNotIn("_checkpoints", json.dumps(self.root_run, ensure_ascii=False))

    def test_simulation_arrangements_are_not_real_world_commitments(self) -> None:
        self.assertEqual(
            self.root_run["result"]["stats"]["pending_human_items"],
            1,
        )
        for arrangement in self.root_run["result"]["simulated_arrangements"]:
            self.assertEqual(arrangement["scope"], "simulation_only")
            self.assertTrue(arrangement["requires_real_confirmation"])
        self.assertIn("不是现实协议", self.root_run["result"]["reality_boundary"])
        self.assertNotIn(
            "confirmed_by_real_people",
            json.dumps(self.root_run, ensure_ascii=False),
        )

    def test_branch_changes_only_the_future_and_preserves_the_source(self) -> None:
        before = json.dumps(self.root_run, ensure_ascii=False, sort_keys=True)
        branch = engine.branch_from_node(
            self.root,
            run_id="branch-v16",
            from_node="N01",
            changes=[
                {
                    "actor_id": engine.TANG,
                    "traits": {"fairness": 0.05, "generosity": 0.05},
                }
            ],
        ).run
        self.assertEqual(
            before,
            json.dumps(self.root_run, ensure_ascii=False, sort_keys=True),
        )
        self.assertEqual(branch["nodes"][0], self.root_run["nodes"][0])
        self.assertEqual(branch["parent"]["run_id"], "root-v16")
        self.assertEqual(branch["parent"]["branch_from_node_id"], "N01")
        self.assertEqual(branch["parent"]["changes"][0]["traits"]["fairness"], 0.05)
        self.assertNotEqual(branch["nodes"][1:], self.root_run["nodes"][1:])
        self.assertEqual(branch["result"]["stats"]["simulated_arrangements"], [])
        self.assertGreaterEqual(branch["result"]["stats"]["open_simulation_items"], 4)
        self.assertEqual(branch["nodes"][-1]["outcome"]["status"], "open")
        self.assertEqual(self.root_run["result"]["stats"]["simulated_arrangements"], ["ARR-02", "ARR-01"])

    def test_saved_replay_is_read_only_and_digest_matches(self) -> None:
        saved = engine.replay_saved(self.root_run)
        self.assertEqual(saved, self.root_run)
        self.assertIsNot(saved, self.root_run)
        supplied = saved["trace_sha256"]
        original = saved["nodes"][0]["title"]
        del saved["trace_sha256"]
        digest = hashlib.sha256(
            json.dumps(saved, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(digest, supplied)
        saved["nodes"][0]["title"] = "caller-only edit"
        self.assertEqual(self.root_run["nodes"][0]["title"], original)

    def test_input_validation_fails_closed(self) -> None:
        for config in (
            {"simulation_hours": 3},
            {"seed": -1},
            {"seed": True},
            {"unknown": True},
            {"scene": "other-scene"},
        ):
            with self.subTest(config=config), self.assertRaises(engine.SimulationInputError):
                engine.run_autonomous("bad", config)
        with self.assertRaises(engine.SimulationInputError):
            engine.branch_from_node(
                self.root,
                run_id="bad",
                from_node="N99",
                changes=[],
            )
        with self.assertRaises(engine.SimulationInputError):
            engine.branch_from_node(
                self.root,
                run_id="bad",
                from_node="N01",
                changes=[
                    {
                        "actor_id": engine.TANG,
                        "traits": {"fairness": 9},
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
