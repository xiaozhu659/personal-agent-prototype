"""Mechanism tests for v17 repeat-conflict escalation and reversible exit."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V17_ROOT = HERE.parent
if str(V17_ROOT) not in sys.path:
    sys.path.insert(0, str(V17_ROOT))

import engine  # noqa: E402


class EscalationEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = engine.run_autonomous("root-v17")
        cls.root_run = cls.root.run

    def test_default_run_is_still_one_start_to_horizon(self) -> None:
        run = self.root_run
        self.assertEqual(run["engine_version"], "offline-synthetic-escalation-agents-v3")
        self.assertEqual(run["mode"], "offline_synthetic_escalation_planning_agents")
        self.assertEqual(run["config"]["seed"], 1)
        self.assertEqual(run["external_model_calls"], 0)
        stats = run["result"]["stats"]
        self.assertEqual(stats["simulated_hours"], 110)
        self.assertEqual(stats["planned_days"], 5)
        self.assertEqual(stats["timeline_nodes"], 13)
        self.assertEqual(stats["human_steps_required_to_finish"], 0)
        self.assertEqual(stats["external_model_calls"], 0)
        self.assertEqual(
            run["result"]["stop_reason"]["code"],
            "simulation_horizon_reached",
        )

    def test_three_unresolved_conflicts_change_the_third_response(self) -> None:
        noise_nodes = [
            node
            for node in self.root_run["nodes"]
            if node["id"] in {"N02", "N07", "N10"}
        ]
        self.assertEqual(len(noise_nodes), 3)
        first, second, third = noise_nodes
        self.assertEqual(first["outcome"]["status"], "open")
        self.assertIn("连续未解决 1 次", " ".join(first["state_changes"]))
        self.assertEqual(
            [action["kind"] for action in first["actions"]],
            ["message", "continue"],
        )
        self.assertEqual(second["outcome"]["status"], "open")
        self.assertIn("连续未解决 2 次", " ".join(second["state_changes"]))
        self.assertEqual(
            [action["kind"] for action in second["actions"]],
            ["proposal", "counterproposal"],
        )
        self.assertEqual(third["category"], "重复冲突升级")
        self.assertEqual(third["outcome"]["status"], "protected_exit")
        self.assertEqual(
            [action["kind"] for action in third["actions"]],
            ["fairness_check", "exit_notice"],
        )
        self.assertEqual(set(third["cause_refs"]), {"N02", "N07"})
        self.assertEqual(third["rule_applied"], "EXIT-01")
        self.assertNotIn("原样重复一遍", " ".join(a["label"] for a in third["actions"]))

    def test_fairness_check_and_exit_are_traceable_but_simulation_only(self) -> None:
        escalation = self.root_run["result"]["escalation"]
        self.assertEqual(escalation["max_level"], 3)
        self.assertEqual(len(escalation["fairness_checks"]), 1)
        check = escalation["fairness_checks"][0]
        self.assertEqual(check["id"], "FAIR-01")
        self.assertEqual(check["attempts"], 3)
        self.assertEqual(check["actor_id"], engine.SHEN)
        self.assertEqual(check["scope"], "simulation_only")
        exit_item = escalation["exit_actions"][0]
        self.assertEqual(exit_item["id"], "EXIT-01")
        self.assertTrue(exit_item["reversible"])
        self.assertFalse(exit_item["ends_real_relationship"])
        self.assertEqual(exit_item["scope"], "simulation_only")
        third = next(
            node for node in self.root_run["nodes"] if node["category"] == "重复冲突升级"
        )
        self.assertEqual(exit_item["source_action_id"], third["actions"][0]["id"])
        self.assertIn(
            "不等于结束室友关系",
            third["actions"][0]["public_text"],
        )
        self.assertIn("现实关系终止", self.root_run["result"]["reality_boundary"])
        self.assertNotIn(
            "confirmed_by_real_people",
            json.dumps(self.root_run, ensure_ascii=False),
        )

    def test_exit_changes_later_evenings_without_new_repeated_negotiation(self) -> None:
        after_exit = [
            node
            for node in self.root_run["nodes"]
            if node["category"] == "保护性退出后的后续"
        ]
        self.assertEqual(len(after_exit), 1)
        self.assertEqual(after_exit[0]["outcome"]["status"], "resolved_by_exit")
        self.assertEqual(after_exit[0]["rule_applied"], "EXIT-01")
        action = after_exit[0]["actions"][0]
        self.assertEqual(action["kind"], "plan_observation")
        self.assertEqual(action["decision_trace"]["basis"], "observation_of_prior_protective_exit")
        self.assertEqual(action["sources"][0]["type"], "simulation_exit")
        self.assertNotIn(
            "proposal",
            [item["kind"] for node in after_exit for item in node["actions"]],
        )
        open_items = self.root_run["result"]["open_items"]
        self.assertTrue(
            any(item["kind"] == "simulation_unresolved_protected_exit" for item in open_items)
        )

    def test_a_resolvable_path_does_not_force_exit(self) -> None:
        resolved = engine.run_autonomous("seed-fifteen", {"seed": 15}).run
        stats = resolved["result"]["stats"]
        self.assertEqual(stats["simulated_arrangements"], ["ARR-02", "ARR-01"])
        self.assertEqual(stats["fairness_checks"], 0)
        self.assertEqual(stats["simulation_exit_actions"], 0)
        self.assertFalse(
            any(node["category"] == "重复冲突升级" for node in resolved["nodes"])
        )
        self.assertIn("未触发保护性退出", resolved["result"]["escalation"]["summary"])
        # The successful arrangement path still enters a later morning plan.
        later_plan = next(
            node
            for node in resolved["nodes"]
            if node["category"] == "自主计划" and node["day"] == 3
        )
        self.assertEqual(
            later_plan["actions"][1]["decision_trace"]["applied_arrangement_id"],
            "ARR-01",
        )

    def test_unproxyable_entry_request_still_does_not_pause_the_run(self) -> None:
        guest = next(
            node for node in self.root_run["nodes"] if node["category"] == "不可代理边界"
        )
        self.assertEqual(guest["outcome"]["status"], "continued_with_boundary")
        self.assertEqual(guest["pending_human_id"], "PH-01")
        self.assertTrue(
            any(node["offset_hours"] > guest["offset_hours"] for node in self.root_run["nodes"])
        )
        pending = self.root_run["result"]["pending_human_decisions"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "awaiting_real_person_after_run")

    def test_private_memory_and_profile_sources_never_cross_agents(self) -> None:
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
                    if source["type"] == "simulation_exit":
                        self.assertEqual(source["id"], "EXIT-01")
        self.assertNotIn("checkpoints", self.root_run)
        self.assertNotIn("_checkpoints", json.dumps(self.root_run, ensure_ascii=False))

    def test_same_input_is_deterministic_and_seed_changes_external_path(self) -> None:
        repeated = engine.run_autonomous("root-v17").run
        self.assertEqual(repeated["trace_sha256"], self.root_run["trace_sha256"])
        other = engine.run_autonomous("seed-seven", {"seed": 7}).run
        self.assertNotEqual(other["external_calendar"], self.root_run["external_calendar"])
        self.assertNotEqual(other["trace_sha256"], self.root_run["trace_sha256"])
        self.assertGreater(other["result"]["stats"]["plan_choices"]["安静自习"], 0)

    def test_branch_can_trigger_escalation_while_source_stays_unchanged(self) -> None:
        source = engine.run_autonomous("seed-fifteen-source", {"seed": 15})
        before = json.dumps(source.run, ensure_ascii=False, sort_keys=True)
        branch = engine.branch_from_node(
            source,
            run_id="escalation-branch",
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
            json.dumps(source.run, ensure_ascii=False, sort_keys=True),
        )
        self.assertEqual(branch["parent"]["run_id"], "seed-fifteen-source")
        self.assertEqual(branch["nodes"][0], source.run["nodes"][0])
        self.assertEqual(branch["result"]["stats"]["simulation_exit_actions"], 1)
        self.assertEqual(branch["result"]["stats"]["fairness_checks"], 1)
        self.assertEqual(branch["result"]["stats"]["simulated_arrangements"], [])
        self.assertTrue(
            any(node["category"] == "重复冲突升级" for node in branch["nodes"])
        )
        self.assertEqual(source.run["result"]["stats"]["simulation_exit_actions"], 0)

    def test_saved_replay_digest_and_input_validation(self) -> None:
        saved = engine.replay_saved(self.root_run)
        self.assertEqual(saved, self.root_run)
        self.assertIsNot(saved, self.root_run)
        supplied = saved["trace_sha256"]
        del saved["trace_sha256"]
        digest = hashlib.sha256(
            json.dumps(saved, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(digest, supplied)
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


if __name__ == "__main__":
    unittest.main()
