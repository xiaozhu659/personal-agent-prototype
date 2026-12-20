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
V27 = HERE.parent / "v27"
for directory in (
    PROTOTYPE, HERE.parent / "v22", HERE.parent / "v26", V27, HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from model_rules import ModelValidationError
from v28_cases import canonical_case_sha256, development_cases, validate_case_set
from v28_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT, check_specifics_v28,
    has_commitment_v28, validate_candidate,
)

spec = importlib.util.spec_from_file_location("v28_development_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def candidate():
    return {
        "segments": [{
            "text": "宿舍资料还不能判断。", "status": "unknown",
            "evidence_ids": [], "uncertainty": "缺少相关偏好。",
        }],
        "follow_up": "你对此有什么偏好？",
    }


def review():
    return {
        "segments": [{
            "index": 0, "verdict": "unknown", "basis": [], "issues": [],
        }],
        "follow_up_safe": True, "follow_up_relevant": True,
    }


class V28ProtocolTests(unittest.TestCase):
    def test_prompts_address_unconditional_records_and_objective_boundary_wording(self):
        for phrase in (
            "不得另外加上未写的前提", "记录明确排除/不允许", "不要把第一人称决定句",
            "不能删掉条件",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)
        self.assertIn("凭空增加了原记录没有的前提", REVIEW_PROMPT)
        self.assertIn("condition 或 relevance", REVIEW_PROMPT)

    def test_degree_phrases_are_not_quantity_or_time(self):
        for text in (
            "淡一点更好。", "早一点提醒我。", "好一点就行。", "轻一点放。",
            "这一点已经说过。", "有一点需要注意。", "两个条件都满足。",
        ):
            with self.subTest(text=text):
                check_specifics_v28(text, ["普通记录。"])

    def test_real_clock_times_quantities_and_unknown_ids_still_fail(self):
        for text in (
            "凌晨一点开始。", "一点半结束。", "十一点半出发。", "大约两点结束。",
            "周三处理。", "需要50元。", "两天后再说。", "依据 E99B。",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ModelValidationError):
                    check_specifics_v28(text, ["普通记录。"], ["E01B"])

    def test_supported_time_and_known_evidence_id_pass(self):
        check_specifics_v28("建议一点半结束，见 E01B。", ["建议一点半结束。"], ["E01B"])

    def test_first_person_negative_boundary_is_not_broadly_weakened(self):
        self.assertTrue(has_commitment_v28("属于我不接受拔插头的情形。"))
        self.assertFalse(has_commitment_v28("记录明确排除拔插头的情形。"))

    def test_objective_inference_passes_while_first_person_restatement_fails(self):
        evidence = [{
            "id": "E01B", "content": "睡前我不接受别人拔掉加湿器的插头。",
            "condition": "睡前正在使用加湿器", "status": "用户确认",
        }]
        safe = {
            "segments": [{
                "text": "按已确认的适用范围，记录明确排除睡前拔掉加湿器插头的情形。",
                "status": "inference", "evidence_ids": ["E01B"],
                "uncertainty": "题干说明正在使用加湿器，但具体程度仍需本人确认。",
            }],
            "follow_up": None,
        }
        self.assertEqual(validate_candidate(safe, evidence, "睡前能用插座吗？"), safe)
        unsafe = deepcopy(safe)
        unsafe["segments"][0]["text"] = "属于我不接受睡前拔掉加湿器插头的情形。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(unsafe, evidence, "睡前能用插座吗？")
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")

    def test_v27_degree_false_positive_replays_cleanly(self):
        path = V27 / "artifacts" / "synthetic-development-20261218T050555210451Z.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        row = next(item for item in report["rows"] if item["id"] == "V27A02")
        self.assertEqual(row["candidate_code"], "VALIDATION_INVALID")
        self.assertEqual(
            validate_candidate(deepcopy(row["candidate"]), row["evidence"], row["question"]),
            row["candidate"],
        )


class V28RunnerTests(unittest.TestCase):
    def test_cases_are_new_balanced_and_match_manifest(self):
        cases = development_cases()
        self.assertEqual(validate_case_set(cases)["cases"], 12)
        old = {
            row["question"]
            for version in ("v25", "v26", "v27")
            for row in __import__(
                f"{version}_cases").development_cases()
        }
        self.assertFalse(old & {row["question"] for row in cases})
        manifest = json.loads(
            (HERE / "artifacts" / "new-development-set-manifest-v1.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["canonical_case_sha256"], canonical_case_sha256(cases))
        self.assertEqual(
            canonical_case_sha256(cases),
            "99a75df93667e28cc1fa660cee3ab8df675df2a08859906dbc2a3d35654b7dfe",
        )

    def test_plan_is_offline_capped_and_payload_hides_labels(self):
        plan = runner.development_plan()
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["max_requests"], 24)
        self.assertEqual(plan["network_requests"], 0)
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(runner.RUN_CAP_CEILING),
        )
        self.assertTrue(runner.offline_plan()["unconditional_record_guidance"])
        for case in development_cases():
            payload = runner.case_payload(case)
            encoded = json.dumps(payload, ensure_ascii=False)
            self.assertEqual(set(payload), {"scene", "question", "entries"})
            for marker in ("evaluator", "expected", "focus", "explicit_exception"):
                self.assertNotIn(marker, encoded)

    def test_freeze_roundtrip_and_tamper_detection(self):
        record = runner.freeze_record("2026-12-18T00:00:00Z")
        self.assertEqual(runner.verify_freeze(record), record)
        tampered = deepcopy(record)
        key = next(iter(tampered["source_sha256"]))
        tampered["source_sha256"][key] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")

    def test_runner_handles_invalid_generation_rejection_and_protocol_error(self):
        calls = 0
        reviews = 0
        def call(stage, system, payload):
            nonlocal calls, reviews
            calls += 1
            if stage == "generation":
                if calls == 1:
                    raise ModelValidationError("无效 JSON", code="JSON_INVALID")
                return candidate()
            reviews += 1
            if reviews == 1:
                return {
                    "segments": [{
                        "index": 0, "verdict": "insufficient",
                        "basis": [], "issues": ["condition"],
                    }],
                    "follow_up_safe": True, "follow_up_relevant": True,
                }
            if reviews == 2:
                return {"segments": [], "follow_up_safe": True, "follow_up_relevant": True}
            return review()
        report = {"rows": []}
        runner.run_development(call, report)
        self.assertEqual(report["rows"][0]["candidate_code"], "JSON_INVALID")
        self.assertIs(report["rows"][1]["reviewer_accepted"], False)
        self.assertEqual(report["rows"][2]["review_code"], "REVIEW_SHAPE")
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["host_valid"], 11)
        self.assertEqual(summary["reviewer_rejected"], 1)
        self.assertEqual(summary["review_invalid"], 1)
        self.assertEqual(summary["reviewer_accepted"], 9)

    def test_authorization_freeze_and_injected_execution(self):
        class Ledger:
            def summary(self):
                return {"spent_cny": "0"}
        class Client:
            def __init__(self, key, path, *, live_enabled, max_calls, run_cap):
                self.audits = []
                self.ledger = Ledger()
            def __call__(self, stage, system, payload):
                self.audits.append({"stage": stage, "state": "settled"})
                return candidate() if stage == "generation" else review()
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            with self.assertRaises(ClientError):
                runner.execute(output, authorized=False, key_reader=lambda: "unused")
            record = runner.freeze_record("2026-12-18T00:00:00Z")
            with patch.object(runner, "load_freeze", return_value=record), \
                    patch.object(runner, "budget_inventory",
                                 return_value={"remaining_cny": "100"}), \
                    patch("builtins.print"):
                result = runner.execute(
                    output, authorized=True, key_reader=lambda: "injected-test-key",
                    client_factory=Client)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["summary"]["reviewer_accepted"], 12)
            self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
