from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("v39_answer_probe", HERE / "run_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

from deepseek_client import ClientError


def scripted_candidate(payload):
    if payload["entries"]:
        return {
            "claims": [{
                "type": "quote",
                "evidence_id": payload["entries"][0]["id"],
                "field": "content",
                "quote": payload["entries"][0]["content"],
            }],
            "follow_up": None,
        }
    if "占自习座位" in payload["question"]:
        return {
            "claims": [{
                "type": "conditional_undecided",
                "topic": "每个周日早上固定替室友到教学楼占自习座位",
                "action": "答应",
                "checks": ["室友需要持续多少周", "是否影响自己的课程与休息"],
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": ["G04"],
            }],
            "follow_up": "室友需要持续多少周？会影响你的课程或休息吗？",
        }
    return {
        "claims": [{
            "type": "proposal",
            "action": "和室友一起清洁公共接水盘",
            "principle_ids": ["G06"],
        }],
        "follow_up": None,
    }


class ProbeTests(unittest.TestCase):
    def test_plan_is_three_flash_generations_within_cap_and_offline(self):
        plan = probe.build_plan()
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["max_requests"], 3)
        self.assertEqual(plan["semantic_review_calls"], 0)
        self.assertEqual(plan["network_requests"], 0)
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(probe.RUN_CAP_CEILING),
        )
        self.assertEqual(plan["saved_v36_v38_diagnostic_baseline"]["candidates"], 14)

    def test_fake_client_pipeline_adds_diagnostics_without_review_calls(self):
        calls = []

        def call(stage, system, payload):
            calls.append((stage, deepcopy(payload)))
            self.assertIsInstance(system, str)
            return scripted_candidate(payload)

        report = {}
        probe.run_probe(call, report)
        summary = probe.summarize(report["rows"])
        self.assertEqual([stage for stage, _ in calls], ["generation"] * 3)
        self.assertEqual(summary["generated"], 3)
        self.assertEqual(summary["host_valid"], 3)
        self.assertEqual(summary["semantic_review_calls"], 0)
        self.assertEqual(summary["naturalness_diagnostics"]["candidates"], 3)
        self.assertEqual(summary["naturalness_diagnostics"]["mutations_applied"], 0)
        self.assertTrue(all(
            row["review_run"] is False for row in report["rows"]
        ))

    def test_unauthorized_execute_never_reads_a_key(self):
        def key_reader():
            raise AssertionError("unauthorized probe read a key")

        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ClientError) as caught:
                probe.execute(
                    Path(folder) / "unused.json",
                    authorized=False,
                    key_reader=key_reader,
                )
        self.assertEqual(caught.exception.code, "POINT_DENIED")


if __name__ == "__main__":
    unittest.main()
