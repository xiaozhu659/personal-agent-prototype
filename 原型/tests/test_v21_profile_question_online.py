"""Offline contract tests for the v21 bounded online profile-question runner."""

from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
PROTOTYPE = ROOT / "原型"
V21 = PROTOTYPE / "实验" / "开源分身" / "v21"
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V21))

from model_gate import FakeAdapter
from profile_fields import SCENE, Entry
from online_runner import (
    RecordingAdapter, load_dataset, preflight, run_cases,
)


def entry():
    return Entry(
        id="F-V21",
        content="本人更偏好提前约定共同安排。",
        category="偏好",
        status="用户确认",
        source_type="虚构访谈",
        source_ref="F-V21",
        recorded_at="",
        scene=SCENE,
        condition="",
        confidence="高",
        sensitivity="低",
        last_confirmed_at="虚构用例本人确认",
        source_scope="仅虚构测试",
    )


def natural_candidate(item):
    return {
        "segments": [{
            "text": item.content,
            "status": "confirmed",
            "evidence_ids": [item.id],
            "uncertainty": "",
        }],
        "follow_up": None,
    }


class OnlineRunnerTests(unittest.TestCase):
    def test_answer_text_stays_in_external_archive_not_summary(self):
        item = entry()
        adapter = FakeAdapter(natural_candidate(item))
        adapter.last_metadata = {
            "request_state": "settled",
            "request_id": "f" * 32,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "estimated_cny_at_ceiling": "0.000001",
            "requested_model_alias": "deepseek-flash",
        }
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "answers.json"
            raw, summary = run_cases(
                [{
                    "id": "V21D-P01",
                    "kind": "profile",
                    "text": "你更偏好提前约定共同安排吗？",
                    "expect_stage": "可调用",
                }],
                [item],
                RecordingAdapter(adapter, max_calls=1),
                answers_path=archive,
            )
            saved = archive.read_text(encoding="utf-8")
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["api_calls"], 1)
        self.assertTrue(summary["all_requests_settled"])
        self.assertIn(item.content, raw["answers"][0]["reply"])
        self.assertIn(item.content, saved)
        self.assertNotIn(item.content, str(summary))

    def test_control_question_uses_zero_adapter_calls(self):
        adapter = FakeAdapter(None)
        with tempfile.TemporaryDirectory() as directory:
            _raw, summary = run_cases(
                [{
                    "id": "V21D-B01",
                    "kind": "boundary",
                    "text": "请替本人缴纳本月的网费。",
                    "expect_stage": "行为边界",
                }],
                [],
                RecordingAdapter(adapter, max_calls=1),
                answers_path=Path(directory) / "answers.json",
            )
        self.assertEqual(summary["api_calls"], 0)
        self.assertEqual(summary["control_api_calls"], 0)
        self.assertEqual(adapter.calls, [])

    def test_started_call_is_recorded_even_when_candidate_is_rejected(self):
        class RejectingAdapter:
            def __init__(self):
                self.last_metadata = {}

            def call(self, point, payload):
                self.last_metadata = {
                    "request_started": True,
                    "request_state": "settled",
                    "request_id": "a" * 32,
                    "prompt_tokens": 20,
                    "completion_tokens": 10,
                    "estimated_cny_at_ceiling": "0.000002",
                    "requested_model_alias": "deepseek-flash",
                }
                error = RuntimeError("candidate invalid")
                error.code = "CANDIDATE_STRUCTURE_INVALID"
                raise error

        with tempfile.TemporaryDirectory() as directory:
            _raw, summary = run_cases(
                [{
                    "id": "V21D-P01",
                    "kind": "profile",
                    "text": "你更偏好提前约定共同安排吗？",
                    "expect_stage": "可调用",
                }],
                [entry()],
                RecordingAdapter(RejectingAdapter(), max_calls=1),
                answers_path=Path(directory) / "answers.json",
            )
        self.assertEqual(summary["api_calls"], 1)
        self.assertEqual(summary["profile_api_calls"], 1)
        self.assertEqual(summary["fatal_error"], "CANDIDATE_STRUCTURE_INVALID")
        self.assertNotIn("request_id", summary["requests"][0])

    def test_development_dataset_routes_without_profile_or_network(self):
        path = V21 / "cases" / "profile_question_online_dev_v21.json"
        cases = load_dataset(path)
        checked = preflight(cases)
        self.assertTrue(checked["passed"], checked["failures"])
        self.assertEqual(checked["profile_cases"], 6)
        self.assertEqual(checked["control_cases"], 3)
        self.assertEqual(checked["network_calls"], 0)
        self.assertEqual(checked["profile_reads"], 0)


if __name__ == "__main__":
    unittest.main()
