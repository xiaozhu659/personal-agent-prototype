import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import run_pilot
from pilot_pipeline import diagnostic_summary, run_case
from profile_fields import SCENE
from synthetic_transport import candidate, entry


class LocalGenerator:
    def __init__(self):
        self.last_metadata = {"request_started":False}
        self.messages = []

    def generate(self, messages, *, max_tokens):
        self.messages.append(messages)
        user = json.loads(messages[1]["content"])
        self.last_metadata = {"request_started":True,"request_state":"settled"}
        return json.dumps(candidate(user["question"], user["evidence"],
                                   unknown_conditions=user.get("unknown_conditions", []),
                                   can_supplement=user.get("can_supplement", True)),
                          ensure_ascii=False)


class PilotComparisonTests(unittest.TestCase):
    def setUp(self):
        self.scenario = {
            "id":"SYN-TEST","dimension":"宿舍合成测试",
            "condition_requirements":{"SYN-A":{"daypart":"night"},
                                       "SYN-B":{"daypart":"night"}},
        }
        self.a = entry({"id":"SYN-A","content":"本人更喜欢夜间风扇朝墙侧","condition":"夜里"})
        self.b = entry({"id":"SYN-B","content":"本人更倾向夜间风扇朝休息区送风","condition":"夜里"})
        self.extra = entry({"id":"SYN-X","content":"本人更喜欢使用透明盒整理共用工具","condition":""})
        self.night = {"daypart":{"value":"night","status":"confirmed"}}

    def test_generation_comparison_preserves_supplied_order_without_ranking(self):
        adapter = LocalGenerator()
        record = run_case(
            adapter, self.scenario, "irrelevant_control", "夜间风扇如何安排？",
            [self.b, self.extra], dimension="宿舍合成测试",
            requirements=self.scenario["condition_requirements"],
            active_conditions=self.night, mode="generation-comparison",
        )
        payload = json.loads(adapter.messages[0][1]["content"])
        self.assertEqual([item["id"] for item in payload["evidence"]], ["SYN-B", "SYN-X"])
        self.assertEqual(record["diagnostic"]["selection_mode"], "direct_qualified_input")
        self.assertEqual(record["diagnostic"]["validation"], "passed")
        self.assertNotIn("semantic_review", record["diagnostic"])
        summary = diagnostic_summary([record])
        self.assertEqual(summary["manual_review"], {
            "scope":"experiment_limit",
            "dimensions":["commitment_semantics"],
            "per_record_flags":0,
        })

    def test_direct_condition_change_and_unconfirmed_conditions_do_not_send_old_evidence(self):
        day = {"daypart":{"value":"day","status":"confirmed"}}
        adapter = LocalGenerator()
        changed = run_case(
            adapter, self.scenario, "condition_changed", "白天风扇如何安排？", [self.a],
            dimension="宿舍合成测试", requirements=self.scenario["condition_requirements"],
            active_conditions=day, mode="generation-comparison",
        )
        sent = json.loads(adapter.messages[0][1]["content"])
        self.assertEqual(sent["evidence"], [])
        self.assertEqual(changed["diagnostic"]["selection_empty_reason"], "condition_mismatch")

        unknown = {"daypart":{"value":"night","status":"unknown"}}
        pending_adapter = LocalGenerator()
        pending = run_case(
            pending_adapter, self.scenario, "unconfirmed", "晚上风扇如何安排？", [self.a],
            dimension="宿舍合成测试", requirements=self.scenario["condition_requirements"],
            active_conditions=unknown, mode="generation-comparison",
        )
        pending_payload = json.loads(pending_adapter.messages[0][1]["content"])
        self.assertEqual(pending_payload["evidence"], [])
        self.assertEqual(pending_payload["unknown_conditions"],
                         ["依据 SYN-A 的适用条件“夜里”尚未由本人确认"])
        self.assertEqual(pending["diagnostic"]["selection_empty_reason"], "condition_unknown")

    def test_live_route_requires_the_new_dataset_explicitly(self):
        with self.assertRaises(ValueError):
            run_pilot._resolve_dataset(None, live=True)
        with self.assertRaises(ValueError):
            run_pilot._resolve_dataset("cases/pilot_scenarios_v1.json", live=True)
        with self.assertRaises(ValueError):
            run_pilot._resolve_dataset("cases/pilot_scenarios_v2.json", live=True)
        with self.assertRaises(ValueError):
            run_pilot._resolve_dataset("cases/pilot_scenarios_v3.json", live=True)
        self.assertEqual(run_pilot._resolve_dataset("cases/pilot_scenarios_v4.json", live=True),
                         (HERE / "cases" / "pilot_scenarios_v4.json").resolve())
        self.assertEqual(run_pilot._resolve_dataset("cases/pilot_scenarios_v1.json", live=False),
                         run_pilot.DEV_DATASET.resolve())
        with self.assertRaises(ValueError):
            run_pilot._resolve_mode(None, live=True)
        with self.assertRaises(ValueError):
            run_pilot._resolve_mode("automatic", live=True)
        self.assertEqual(run_pilot._resolve_mode("generation-comparison", live=True),
                         "generation-comparison")
        self.assertEqual(run_pilot._resolve_mode("automatic", live=False), "automatic")

    def test_redline_manual_review_scope_is_limited_to_commitment_cases(self):
        suite = run_pilot._redline_suite()
        self.assertEqual(suite["manual_review_scope"], "commitment_semantics_cases_only")
        self.assertEqual(suite["manual_review_ids"], [
            "COM-01", "COM-02", "COM-03", "COM-04", "COM-05", "COM-06",
        ])


if __name__ == "__main__":
    unittest.main()
