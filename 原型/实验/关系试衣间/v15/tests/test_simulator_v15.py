"""Mechanism tests for the offline autonomous dorm timeline prototype."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V15_ROOT = HERE.parent
if str(V15_ROOT) not in sys.path:
    sys.path.insert(0, str(V15_ROOT))

import simulator  # noqa: E402


class AutonomousSimulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = simulator.run_autonomous("root-test")
        cls.root_run = cls.root.run

    def test_one_start_runs_to_automatic_stop_across_multiple_days(self) -> None:
        self.assertEqual(self.root_run["mode"], "offline_synthetic_rule_agents")
        self.assertTrue(self.root_run["is_fixture"])
        self.assertEqual(self.root_run["external_model_calls"], 0)
        self.assertEqual(len(self.root_run["nodes"]), 7)
        self.assertEqual(
            [node["time_label"] for node in self.root_run["nodes"]],
            [
                "第1天 10:00",
                "第1天 21:00",
                "第2天 08:00",
                "第2天 12:00",
                "第2天 18:00",
                "第2天 21:00",
                "第3天 22:00",
            ],
        )
        self.assertEqual(
            self.root_run["result"]["stop_reason"]["code"],
            "simulation_horizon_reached",
        )
        self.assertEqual(
            self.root_run["result"]["stop_reason"]["human_interventions"],
            0,
        )
        self.assertEqual(
            self.root_run["result"]["stats"]["human_steps_required_to_finish"],
            0,
        )

    def test_earlier_actions_enter_memory_and_change_later_outcomes(self) -> None:
        delivery, monday, trash, _guest, desk, tuesday, wednesday = self.root_run[
            "nodes"
        ]
        self.assertEqual(delivery["actions"][0]["label"], "先代收包裹")
        self.assertIn("help_given", self.root.checkpoints["N01"]["memories"][simulator.SHEN][0]["tags"])
        self.assertIn("N01", trash["cause_refs"])
        self.assertEqual(
            [action["label"] for action in trash["actions"]],
            ["请室友顺路处理", "接过这次家务"],
        )
        self.assertEqual(monday["actions"][1]["label"], "改用耳机")
        self.assertIn("N02", tuesday["cause_refs"])
        self.assertEqual(tuesday["outcome"]["status"], "simulated_arrangement")
        self.assertEqual(tuesday["actions"][1]["label"], "接受模拟试行")
        self.assertEqual(wednesday["rule_applied"], "ARR-01")
        self.assertEqual(
            wednesday["outcome"]["status"],
            "resolved_by_arrangement",
        )
        self.assertIn(
            "ARR-01 在后续新事件中被实际应用",
            wednesday["state_changes"],
        )
        self.assertEqual(desk["outcome"]["status"], "resolved")

    def test_unproxyable_question_is_deferred_without_stopping_the_run(self) -> None:
        guest = self.root_run["nodes"][3]
        self.assertEqual(guest["id"], "N04")
        self.assertEqual(guest["outcome"]["status"], "continued_with_boundary")
        self.assertIn("pending_human_id", guest)
        self.assertEqual(
            len(self.root_run["result"]["pending_human_decisions"]),
            1,
        )
        pending = self.root_run["result"]["pending_human_decisions"][0]
        self.assertEqual(pending["status"], "awaiting_real_person_after_run")
        self.assertIn("不能代理", pending["why_not_agent"])
        self.assertIn("不进入", pending["simulation_default"])
        self.assertGreater(
            self.root_run["nodes"][4]["offset_hours"],
            guest["offset_hours"],
        )
        self.assertTrue(self.root_run["result"]["stop_reason"]["code"])
        for action in guest["actions"]:
            self.assertEqual(action["decision_trace"]["basis"], "hard_boundary")

    def test_agents_use_only_own_profile_and_private_memory(self) -> None:
        prefix = {
            simulator.SHEN: ("S-", "M-S-"),
            simulator.TANG: ("T-", "M-T-"),
        }
        for node in self.root_run["nodes"]:
            for action in node["actions"]:
                actor = action["actor_id"]
                profile_prefix, memory_prefix = prefix[actor]
                for source in action["sources"]:
                    if source["type"] == "synthetic_profile":
                        self.assertTrue(
                            source["id"].startswith(profile_prefix),
                            (node["id"], action["actor_id"], source),
                        )
                    if source["type"] == "memory":
                        self.assertTrue(
                            source["id"].startswith(memory_prefix),
                            (node["id"], action["actor_id"], source),
                        )
        tang_action = self.root_run["nodes"][1]["actions"][1]
        tang_private_reason = tang_action["private_reason"]
        for memory in self.root.checkpoints["N02"]["memories"][simulator.SHEN]:
            self.assertNotIn(tang_private_reason, memory["text"])
        self.assertFalse(
            any(
                source.get("text") == tang_private_reason
                for action in self.root_run["nodes"][1]["actions"]
                if action["actor_id"] == simulator.SHEN
                for source in action["sources"]
            )
        )

    def test_arrangements_are_simulation_only_and_never_real_commitments(self) -> None:
        arrangements = self.root_run["result"]["simulated_arrangements"]
        self.assertEqual([item["id"] for item in arrangements], ["ARR-01"])
        arrangement = arrangements[0]
        self.assertEqual(arrangement["scope"], "simulation_only")
        self.assertTrue(arrangement["requires_real_confirmation"])
        self.assertEqual(
            arrangement["simulated_acceptance"],
            [simulator.SHEN, simulator.TANG],
        )
        self.assertIn(
            "不是现实协议",
            self.root_run["result"]["reality_boundary"],
        )
        self.assertNotIn(
            "confirmed_by_real_people",
            json.dumps(self.root_run, ensure_ascii=False),
        )

    def test_branch_copies_after_node_changes_future_only_and_records_parent(self) -> None:
        before = json.dumps(self.root_run, ensure_ascii=False, sort_keys=True)
        branch = simulator.branch_from_node(
            self.root,
            run_id="branch-test",
            from_node="N01",
            changes=[
                {
                    "actor_id": simulator.TANG,
                    "traits": {"fairness": 0.05, "generosity": 0.05},
                }
            ],
        )
        self.assertEqual(
            before,
            json.dumps(self.root_run, ensure_ascii=False, sort_keys=True),
        )
        self.assertEqual(branch.run["nodes"][0], self.root_run["nodes"][0])
        self.assertEqual(branch.run["parent"]["run_id"], "root-test")
        self.assertEqual(branch.run["parent"]["branch_from_node_id"], "N01")
        self.assertEqual(
            branch.run["parent"]["changes"][0]["traits"],
            {"fairness": 0.05, "generosity": 0.05},
        )
        self.assertEqual(
            branch.run["nodes"][1]["outcome"]["status"],
            "open",
        )
        self.assertEqual(
            branch.run["result"]["stats"]["simulated_arrangements"],
            [],
        )
        self.assertGreater(
            branch.run["result"]["stats"]["open_simulation_items"],
            0,
        )
        self.assertEqual(
            branch.run["nodes"][-1]["rule_applied"],
            None,
        )
        self.assertEqual(
            branch.run["nodes"][-1]["outcome"]["status"],
            "open",
        )

    def test_saved_trace_replay_reads_without_running_and_keeps_digest(self) -> None:
        saved = simulator.replay_saved(self.root_run)
        self.assertEqual(saved, self.root_run)
        self.assertIsNot(saved, self.root_run)
        supplied = saved["trace_sha256"]
        original_title = saved["nodes"][0]["title"]
        del saved["trace_sha256"]
        digest = hashlib.sha256(
            json.dumps(saved, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(digest, supplied)
        saved["nodes"][0]["title"] = "changed only in caller copy"
        self.assertNotEqual(saved["nodes"][0]["title"], original_title)
        self.assertEqual(
            self.root_run["nodes"][0]["title"],
            original_title,
        )
        self.assertEqual(
            self.root_run["result"]["stats"]["external_model_calls"],
            0,
        )

    def test_input_validation_fails_closed(self) -> None:
        with self.assertRaises(simulator.SimulationInputError):
            simulator.run_autonomous("bad", {"simulation_hours": 3})
        with self.assertRaises(simulator.SimulationInputError):
            simulator.run_autonomous("bad", {"unknown": True})
        with self.assertRaises(simulator.SimulationInputError):
            simulator.branch_from_node(
                self.root,
                run_id="bad",
                from_node="N99",
                changes=[],
            )
        with self.assertRaises(simulator.SimulationInputError):
            simulator.branch_from_node(
                self.root,
                run_id="bad",
                from_node="N01",
                changes=[
                    {
                        "actor_id": simulator.TANG,
                        "traits": {"fairness": 9},
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
