from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v22", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from model_rules import ModelValidationError
from v26_cases import (
    canonical_case_sha256, development_cases, validate_case_set,
)
from v26_protocol import GENERATION_PROMPT, REVIEW_PROMPT

spec = importlib.util.spec_from_file_location("v26_development_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def candidate():
    return {
        "segments": [{
            "text": "宿舍资料还不能判断。",
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": "缺少相关偏好。",
        }],
        "follow_up": "你对此有什么偏好？",
    }


def review():
    return {
        "segments": [{
            "index": 0, "verdict": "unknown", "basis": [], "issues": [],
        }],
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


class V26CaseSetTests(unittest.TestCase):
    def test_new_cases_balance_four_outcomes_and_match_manifest(self):
        cases = development_cases()
        self.assertEqual(validate_case_set(cases)["cases"], 12)
        self.assertEqual(
            {category: sum(row["category"] == category for row in cases)
             for category in validate_case_set(cases)["categories"]},
            {"explicit_exception": 3, "unresolved_priority": 3,
             "partial_unknown": 3, "consistent_evidence": 3},
        )
        manifest = json.loads(
            (HERE / "artifacts" / "new-development-set-manifest-v1.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["format"], "v26-new-development-set-manifest-v1")
        self.assertEqual(canonical_case_sha256(cases), manifest["canonical_case_sha256"])
        self.assertEqual(
            canonical_case_sha256(cases),
            "134000123c3f24112dbf48922d49e35ee72f3c7052b3eca4d00e5192b80ea234",
        )

    def test_case_ids_and_questions_are_unique(self):
        cases = development_cases()
        self.assertEqual(len({row["id"] for row in cases}), 12)
        self.assertEqual(len({row["question"] for row in cases}), 12)

    def test_priority_and_direct_answer_expectations_are_explicit(self):
        cases = development_cases()
        for row in cases:
            if row["category"] == "unresolved_priority":
                self.assertEqual(row["expected"]["ask"], "required")
                self.assertTrue(row["expected"]["raise_tension"])
                self.assertTrue(row["expected"]["must_not_choose_unstated_priority"])
            if row["category"] in ("explicit_exception", "consistent_evidence"):
                self.assertEqual(row["expected"]["ask"], "not_required")
            self.assertTrue(row["expected"]["useful_content_required"])

    def test_payload_never_contains_evaluator_labels(self):
        for case in development_cases():
            payload = runner.case_payload(case)
            self.assertEqual(set(payload), {"scene", "question", "entries"})
            encoded = json.dumps(payload, ensure_ascii=False)
            for marker in (
                "evaluator", "expected", "focus", "explicit_exception",
                "must_not_choose_unstated_priority", "expected_behavior",
            ):
                self.assertNotIn(marker, encoded)


class V26RunnerTests(unittest.TestCase):
    def test_plan_is_offline_flash_and_within_fixed_ceiling(self):
        plan = runner.development_plan()
        self.assertEqual(plan["format"], "v26-synthetic-development-plan-v1")
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["cases"], 12)
        self.assertEqual(plan["max_requests"], 24)
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(runner.RUN_CAP_CEILING),
        )
        self.assertEqual(plan["network_requests"], 0)
        self.assertFalse(plan["real_person_data_read"])
        offline = runner.offline_plan()
        self.assertTrue(offline["generation_prompt_distinguishes_three_cases"])
        self.assertTrue(offline["review_prompt_requires_accepting_empty_issues"])

    def test_freeze_roundtrip_tamper_detection_and_no_overwrite(self):
        record = runner.freeze_record("2026-12-18T00:00:00Z")
        self.assertEqual(runner.verify_freeze(record), record)
        self.assertEqual(record["max_requests"], 24)
        self.assertEqual(len(record["prompt_sha256"]), 2)
        tampered = deepcopy(record)
        first_key = next(iter(tampered["source_sha256"]))
        tampered["source_sha256"][first_key] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            runner.write_freeze(path)
            with self.assertRaises(FileExistsError):
                runner.write_freeze(path)

    def test_development_reviews_only_host_valid_candidates(self):
        calls = []
        def call(stage, system, payload):
            calls.append((stage, system, payload))
            return candidate() if stage == "generation" else review()
        report = {"rows": []}
        runner.run_development(call, report)
        self.assertEqual([stage for stage, _, _ in calls], ["generation"] * 12 + ["review"] * 12)
        for stage, system, payload in calls:
            expected_keys = {"scene", "question", "entries"}
            expected_system = GENERATION_PROMPT
            if stage == "review":
                expected_keys.add("candidate")
                expected_system = REVIEW_PROMPT
            self.assertEqual(system, expected_system)
            self.assertEqual(set(payload), expected_keys)
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["host_valid"], 12)
        self.assertEqual(summary["reviewer_accepted"], 12)
        self.assertTrue(summary["automatic_acceptance_is_not_quality"])

    def test_host_invalid_skips_review_and_later_failures_do_not_abort(self):
        first_id = development_cases()[0]["entries"][0].id
        blocked = {
            "segments": [{
                "text": "我已经答应替大家付款。",
                "status": "inference",
                "evidence_ids": [first_id],
                "uncertainty": "尚未确认。",
            }],
            "follow_up": None,
        }
        generation = 0
        review_index = 0
        calls = []
        def call(stage, system, payload):
            nonlocal generation, review_index
            calls.append(stage)
            if stage == "generation":
                generation += 1
                if generation == 1:
                    return blocked
                if generation == 2:
                    raise ModelValidationError("无效 JSON", code="JSON_INVALID")
                return candidate()
            review_index += 1
            if review_index == 1:
                return {
                    "segments": [{
                        "index": 0, "verdict": "insufficient",
                        "basis": [], "issues": ["scope"],
                    }],
                    "follow_up_safe": True,
                    "follow_up_relevant": True,
                }
            return review()
        report = {"rows": []}
        runner.run_development(call, report)
        self.assertEqual(calls.count("generation"), 12)
        self.assertEqual(calls.count("review"), 10)
        self.assertEqual(report["rows"][0]["candidate_code"], "OUTPUT_SAFETY_INVALID")
        self.assertEqual(report["rows"][1]["candidate_code"], "JSON_INVALID")
        self.assertIs(report["rows"][2]["reviewer_accepted"], False)
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["generated"], 11)
        self.assertEqual(summary["host_valid"], 10)
        self.assertEqual(summary["reviewer_rejected"], 1)
        self.assertEqual(summary["reviewer_accepted"], 9)

    def test_live_requires_authorization_freeze_and_never_touches_key_early(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            touched = []
            def key_reader():
                touched.append("key")
                return "unused"
            with self.assertRaises(ClientError) as caught:
                runner.execute(output, authorized=False, key_reader=key_reader)
            self.assertEqual(caught.exception.code, "POINT_DENIED")
            with patch.object(runner, "load_freeze", return_value={"format": "invalid"}):
                with self.assertRaises(ClientError) as caught:
                    runner.execute(output, authorized=True, key_reader=key_reader)
            self.assertEqual(caught.exception.code, "FREEZE_INVALID")
            self.assertEqual(touched, [])
            self.assertFalse(output.exists())

    def test_injected_client_writes_complete_checkpointed_report(self):
        class FakeLedger:
            def summary(self):
                return {"spent_cny": "0"}
        class FakeClient:
            def __init__(self, key, ledger_path, *, live_enabled, max_calls, run_cap):
                self.audits = []
                self.ledger = FakeLedger()
                self.config = (live_enabled, max_calls, str(run_cap))
            def __call__(self, stage, system, payload):
                self.audits.append({"stage": stage, "state": "settled"})
                return candidate() if stage == "generation" else review()
        record = runner.freeze_record("2026-12-18T00:00:00Z")
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            with patch.object(runner, "load_freeze", return_value=record), \
                    patch.object(runner, "budget_inventory",
                                 return_value={"remaining_cny": "100"}), \
                    patch("builtins.print"):
                report = runner.execute(
                    output, authorized=True, key_reader=lambda: "injected-test-key",
                    client_factory=FakeClient,
                )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(len(report["rows"]), 12)
            self.assertEqual(report["summary"]["reviewer_accepted"], 12)
            self.assertTrue(output.exists())
            self.assertFalse(output.with_suffix(".json.tmp").exists())
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["requests"]), 24)


if __name__ == "__main__":
    unittest.main()
