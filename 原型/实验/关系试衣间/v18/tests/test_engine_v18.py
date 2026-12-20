"""Mechanism tests for proactive schedule changes and structured actions."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V18_ROOT = HERE.parent
if str(V18_ROOT) not in sys.path:
    sys.path.insert(0, str(V18_ROOT))

import contracts  # noqa: E402
import engine  # noqa: E402
import scenarios  # noqa: E402


class ProactiveEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = engine.run_autonomous("root-v18")
        cls.root_run = cls.root.run

    def test_proactive_decision_happens_before_the_evening_conflict(self) -> None:
        run = self.root_run
        self.assertEqual(run["engine_version"], "offline-synthetic-proactive-structured-agents-v1")
        self.assertEqual(run["mode"], "offline_synthetic_proactive_structured_agents")
        self.assertEqual(run["external_model_calls"], 0)
        stats = run["result"]["stats"]
        self.assertEqual(stats["simulated_hours"], 110)
        self.assertEqual(stats["planned_days"], 5)
        self.assertEqual(stats["human_steps_required_to_finish"], 0)
        self.assertEqual(stats["proactive_decisions"], 1)
        self.assertEqual(stats["proactive_plan_changes"], 1)
        self.assertEqual(stats["alternative_offers"], 0)
        update = next(
            node for node in run["nodes"] if node["category"] == "日程变化与主动调整"
        )
        evening = next(
            node for node in run["nodes"] if node["category"] == "主动改期的后续"
        )
        self.assertLess(update["offset_hours"], evening["offset_hours"])
        decision = run["result"]["proactive"]["decisions"][0]
        self.assertEqual(decision["decision"], "reschedule_self_headphones")
        self.assertTrue(decision["applied"])
        self.assertEqual(decision["to_plan"], "tang_headphones")
        self.assertEqual(decision["scope"], "simulation_only")

    def test_private_sources_stay_isolated_and_public_plan_is_explicit(self) -> None:
        prefixes = {
            engine.SHEN: ("S-", "M-S-"),
            engine.TANG: ("T-", "M-T-"),
        }
        update = next(
            node for node in self.root_run["nodes"] if node["category"] == "日程变化与主动调整"
        )
        action = update["actions"][0]
        self.assertEqual(action["actor_id"], engine.TANG)
        self.assertIn("other_agent_public_morning_plan", action["decision_trace"]["basis"])
        public_sources = [
            source for source in action["sources"] if source["type"] == "public_plan"
        ]
        self.assertEqual(len(public_sources), 1)
        self.assertTrue(public_sources[0]["id"].startswith("A-"))
        for node in self.root_run["nodes"]:
            for candidate in node["actions"]:
                profile_prefix, memory_prefix = prefixes[candidate["actor_id"]]
                for source in candidate["sources"]:
                    if source["type"] == "synthetic_profile":
                        self.assertTrue(source["id"].startswith(profile_prefix), source)
                    if source["type"] == "memory":
                        self.assertTrue(source["id"].startswith(memory_prefix), source)
        self.assertNotIn("checkpoints", self.root_run)

    def test_scenario_contracts_generate_four_different_agent_responses(self) -> None:
        expected = {
            "discussion-delay-40": (
                "reschedule_self_headphones",
                "moderate",
                "scheduled_online_activity_delay",
            ),
            "rehearsal-delay-80": (
                "offer_bounded_alternative",
                "high",
                "venue_closure_and_online_delay",
            ),
            "peer-feedback-short-20": (
                "move_own_speaking_task",
                "low",
                "meeting_shortened_and_channel_changed",
            ),
            "defense-rehearsal-delay-70": (
                "keep_original_noisy",
                "high_for_owner",
                "high_priority_personal_task_delay",
            ),
        }
        self.assertEqual(set(expected), set(scenarios.scenario_ids()))
        decisions = set()
        for scenario_id, (decision_id, level, event_type) in expected.items():
            with self.subTest(scenario=scenario_id):
                scenario = scenarios.get_scenario(scenario_id)
                scenarios.validate_scenario(scenario)
                self.assertGreaterEqual(len(scenario["resources"]), 3)
                self.assertEqual(scenario["severity"]["level"], level)
                self.assertEqual(scenario["event_type"], event_type)
                run = engine.run_autonomous(
                    f"scenario-{scenario_id}",
                    {"proactive_scenario": scenario_id},
                ).run
                decision = run["result"]["proactive"]["decisions"][0]
                self.assertEqual(decision["decision"], decision_id)
                decisions.add(decision_id)
                update = next(
                    node
                    for node in run["nodes"]
                    if node["category"] == "日程变化与主动调整"
                )
                change = update["actions"][0]["structured_action"]
                self.assertEqual(
                    change["decision"]["payload"]["scenario_id"],
                    scenario_id,
                )
                self.assertEqual(
                    change["decision"]["payload"]["priority_context_bonus"],
                    round(
                        scenarios.priority_bonuses(scenario)[decision_id],
                        6,
                    ),
                )
        self.assertEqual(len(decisions), 4)

    def test_varied_scenarios_change_resources_pressure_and_escalation(self) -> None:
        rehearsal = engine.run_autonomous(
            "rehearsal",
            {"proactive_scenario": "rehearsal-delay-80"},
        ).run
        update = next(
            node
            for node in rehearsal["nodes"]
            if node["category"] == "日程变化与主动调整"
        )
        alternative = rehearsal["result"]["proactive"]["alternative_offers"][0]
        self.assertEqual(alternative["preferred_window"]["start"], "21:15")
        self.assertEqual(alternative["preferred_window"]["end"], "22:00")
        self.assertEqual(alternative["fallback_window"]["ends_by"], "22:35")
        self.assertEqual(alternative["fallback_window"]["location"], "公共学习区")
        self.assertEqual(
            [action["kind"] for action in update["actions"]],
            ["offer_alternative", "acknowledge_alternative"],
        )
        self.assertEqual(rehearsal["result"]["stats"]["alternative_offers"], 1)
        kept = engine.run_autonomous(
            "defense",
            {"proactive_scenario": "defense-rehearsal-delay-70"},
        ).run
        self.assertEqual(kept["result"]["stats"]["proactive_plan_changes"], 0)
        self.assertEqual(kept["result"]["stats"]["fairness_checks"], 1)
        self.assertEqual(kept["result"]["stats"]["simulation_exit_actions"], 1)
        self.assertGreaterEqual(kept["result"]["stats"]["max_conflict_escalation"], 3)
        self.assertIn(
            "选择保留原计划",
            kept["result"]["proactive"]["summary"],
        )

    def test_bounded_alternative_is_acknowledged_without_real_commitment(self) -> None:
        branch = engine.branch_from_node(
            self.root,
            run_id="bounded-alternative",
            from_node="N01",
            changes=[
                {
                    "actor_id": engine.TANG,
                    "traits": {"fairness": 0.85, "generosity": 0.85},
                }
            ],
        ).run
        decision = branch["result"]["proactive"]["decisions"][0]
        self.assertEqual(decision["decision"], "offer_bounded_alternative")
        offer = branch["result"]["proactive"]["alternative_offers"][0]
        self.assertEqual(offer["scope"], "simulation_only")
        self.assertTrue(offer["requires_real_confirmation"])
        self.assertFalse(offer["requires_counterparty_permission"])
        ack = next(
            action
            for node in branch["nodes"]
            for action in node["actions"]
            if action["structured_action"]["action_type"] == "acknowledge_alternative"
        )
        self.assertFalse(
            ack["structured_action"]["decision"]["payload"]["requires_own_plan_change"]
        )
        self.assertEqual(
            ack["structured_action"]["decision"]["payload"]["meaning"],
            "receipt_acknowledged_not_real_commitment",
        )
        self.assertIn("不是现实承诺", ack["public_text"])
        self.assertEqual(branch["result"]["stats"]["alternative_offers"], 1)
        self.assertEqual(self.root_run["result"]["stats"]["alternative_offers"], 0)

    def test_evening_observes_the_afternoon_decision_without_deciding_again(self) -> None:
        evening = next(
            node for node in self.root_run["nodes"] if node["category"] == "主动改期的后续"
        )
        self.assertEqual(evening["outcome"]["status"], "resolved_by_reschedule")
        self.assertEqual([action["kind"] for action in evening["actions"]], ["plan_observation"])
        observation = evening["actions"][0]
        self.assertEqual(
            observation["decision_trace"]["basis"],
            "observation_of_proactive_reschedule",
        )
        self.assertEqual(
            observation["decision_trace"]["source_action_id"],
            self.root_run["result"]["proactive"]["decisions"][0]["source_action_id"],
        )
        self.assertEqual(len(self.root_run["result"]["proactive"]["decisions"]), 1)
        self.assertNotIn("21:00", observation["public_text"])

    def test_every_action_has_a_separate_valid_decision_expression_contract(self) -> None:
        summary = self.root_run["action_contract_summary"]
        action_count = sum(len(node["actions"]) for node in self.root_run["nodes"])
        self.assertEqual(summary["validated_actions"], action_count)
        self.assertTrue(summary["all_simulation_scoped"])
        self.assertTrue(summary["by_type"]["set_plan"])
        self.assertTrue(summary["by_type"]["reschedule_self"])
        for node in self.root_run["nodes"]:
            for action in node["actions"]:
                contract = action["structured_action"]
                self.assertEqual(contract["schema"], contracts.SCHEMA)
                self.assertEqual(contract["scope"], "simulation_only")
                self.assertTrue(contract["requires_real_confirmation_before_reality"])
                self.assertEqual(
                    contract["decision"]["provider"],
                    "offline_synthetic_profile_memory_mechanism",
                )
                self.assertEqual(
                    contract["expression"]["provider"],
                    "offline_mechanism_template",
                )
                self.assertEqual(
                    contract["expression"]["public_text"],
                    action["public_text"],
                )
                self.assertEqual(
                    contract["expression"]["binds_to_action_id"],
                    action["id"],
                )
                contracts.validate_contract(contract, action_id=action["id"])
        self.assertNotIn("_structured_details", json.dumps(self.root_run, ensure_ascii=False))

    def test_invalid_contracts_fail_closed(self) -> None:
        action = next(
            action
            for node in self.root_run["nodes"]
            for action in node["actions"]
            if action["structured_action"]["action_type"] == "reschedule_self"
        )
        contract = deepcopy(action["structured_action"])
        contract["scope"] = "real_world"
        with self.assertRaises(contracts.ActionContractError):
            contracts.validate_contract(contract, action_id=action["id"])
        contract = deepcopy(action["structured_action"])
        contract["expression"]["public_text"] = "我保证现实里照做"
        with self.assertRaises(contracts.ActionContractError):
            contracts.validate_contract(contract, action_id=action["id"])
        contract = deepcopy(action["structured_action"])
        contract["decision"]["provider"] = "real_human_decision"
        with self.assertRaises(contracts.ActionContractError):
            contracts.validate_contract(contract, action_id=action["id"])

    def test_same_scenario_is_deterministic_and_seed_can_avoid_forced_change(self) -> None:
        repeated = engine.run_autonomous("root-v18").run
        self.assertEqual(repeated["trace_sha256"], self.root_run["trace_sha256"])
        no_update = engine.run_autonomous("seed-fifteen", {"seed": 15}).run
        self.assertEqual(no_update["result"]["stats"]["proactive_decisions"], 0)
        self.assertIn("没有出现", no_update["result"]["proactive"]["summary"])
        self.assertFalse(
            any(node["category"] == "日程变化与主动调整" for node in no_update["nodes"])
        )

    def test_branch_preserves_scenario_policy_and_does_not_mutate_source(self) -> None:
        source = engine.run_autonomous(
            "source-defense",
            {"proactive_scenario": "defense-rehearsal-delay-70"},
        )
        before = json.dumps(source.run, ensure_ascii=False, sort_keys=True)
        branch = engine.branch_from_node(
            source,
            run_id="branch-cooperative-defense",
            from_node="N01",
            changes=[
                {
                    "actor_id": engine.TANG,
                    "traits": {
                        "fairness": 1.0,
                        "generosity": 1.0,
                        "planning": 1.0,
                        "initiative": 1.0,
                    },
                }
            ],
        ).run
        self.assertEqual(before, json.dumps(source.run, ensure_ascii=False, sort_keys=True))
        self.assertEqual(branch["config"]["proactive_scenario"], "defense-rehearsal-delay-70")
        self.assertNotEqual(
            branch["result"]["proactive"]["decisions"][0]["decision"],
            "keep_original_noisy",
        )
        self.assertEqual(
            branch["result"]["stats"]["simulation_exit_actions"],
            0,
        )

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
        bad_configs = (
            {"simulation_hours": 3},
            {"seed": -1},
            {"seed": True},
            {"unknown": True},
            {"scene": "other-scene"},
            {"proactive_scenario": "not-a-scenario"},
            {"proactive_scenario": True},
        )
        for config in bad_configs:
            with self.subTest(config=config), self.assertRaises(engine.SimulationInputError):
                engine.run_autonomous("bad", config)


if __name__ == "__main__":
    unittest.main()
