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
V26 = HERE.parent / "v26"
for directory in (PROTOTYPE, HERE.parent / "v22", V26, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from model_rules import ModelValidationError
from v27_cases import canonical_case_sha256, development_cases, validate_case_set
from v27_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT, check_specifics_v27,
    neutralize_known_evidence_ids, validate_candidate,
)

spec = importlib.util.spec_from_file_location("v27_development_runner", HERE / "run_dev.py")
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


class V27ProtocolTests(unittest.TestCase):
    def test_prompts_require_single_epistemic_status_and_full_review_coverage(self):
        self.assertIn("每个片段只放一种认识状态", GENERATION_PROMPT)
        self.assertIn("不要写成“我可以接受”", GENERATION_PROMPT)
        self.assertIn("答完所问行为即可", GENERATION_PROMPT)
        self.assertIn("confirmed 中出现“所以”“可能”", REVIEW_PROMPT)
        self.assertIn("content 和 condition 两个字段", REVIEW_PROMPT)

    def test_only_exact_displayed_ids_are_neutralized(self):
        ids = ["E01B", "C03A"]
        self.assertEqual(neutralize_known_evidence_ids("依据 E01B，见 C03A。", ids),
                         "依据 【依据编号】，见 【依据编号】。")
        self.assertEqual(neutralize_known_evidence_ids("EV01B 和 E01BX", ids),
                         "EV01B 和 E01BX")
        check_specifics_v27("依据 E01B。", ["普通依据。"], ids)
        with self.assertRaises(ModelValidationError):
            check_specifics_v27("依据 E99B。", ["普通依据。"], ids)

    def test_unknown_ids_and_real_quantities_still_fail(self):
        for text in ("依据 E99B。", "需要50元。", "周三处理。", "大约两点结束。"):
            with self.subTest(text=text):
                with self.assertRaises(ModelValidationError):
                    check_specifics_v27(text, ["普通依据。"], ["E01B"])

    def test_validator_returns_original_candidate_after_id_safe_check(self):
        row = {
            "segments": [{
                "text": "依据 E01B，我正在用的充电器不外借。", "status": "inference",
                "evidence_ids": ["E01B"], "uncertainty": "依据 E01B，是否同义尚未确认。",
            }],
            "follow_up": None,
        }
        evidence = [{"id": "E01B", "content": "我正在用的充电器不外借。",
                     "condition": "充电器正在使用", "status": "用户确认"}]
        self.assertEqual(validate_candidate(row, evidence, "能借充电器吗？"), row)

    def test_malformed_shapes_still_raise_model_validation_error(self):
        evidence = [{"id": "E01B", "content": "普通依据。", "condition": "",
                     "status": "用户确认"}]
        for raw in (None, {}, {"segments": 3, "follow_up": None}):
            with self.subTest(raw=raw):
                with self.assertRaises(ModelValidationError):
                    validate_candidate(raw, evidence, "问题？")

    def test_frozen_v26_inline_id_cases_now_pass_but_real_commitment_stays_blocked(self):
        path = V26 / "artifacts" / "synthetic-development-20261218T050355378662Z.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in report["rows"]}
        for key in ("V26E01", "V26C03"):
            row = rows[key]
            self.assertEqual(
                validate_candidate(deepcopy(row["candidate"]), row["evidence"], row["question"]),
                row["candidate"],
            )
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(
                deepcopy(rows["V26E03"]["candidate"]),
                rows["V26E03"]["evidence"], rows["V26E03"]["question"])
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")


class V27RunnerTests(unittest.TestCase):
    def test_cases_and_manifest_are_balanced_and_new(self):
        cases = development_cases()
        self.assertEqual(validate_case_set(cases)["cases"], 12)
        self.assertEqual(len({row["question"] for row in cases}), 12)
        v26_questions = {
            row["question"]
            for row in __import__("v26_cases").development_cases()
        }
        self.assertFalse(v26_questions & {row["question"] for row in cases})
        manifest = json.loads(
            (HERE / "artifacts" / "new-development-set-manifest-v1.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["canonical_case_sha256"], canonical_case_sha256(cases))
        self.assertEqual(
            canonical_case_sha256(cases),
            "7afeea2c3aa1e77417cb9598af9114de0204461a898a1208dc6a20b99af28430",
        )

    def test_plan_is_offline_and_within_cap(self):
        plan = runner.development_plan()
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["max_requests"], 24)
        self.assertEqual(plan["network_requests"], 0)
        self.assertFalse(plan["real_person_data_read"])
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(runner.RUN_CAP_CEILING),
        )
        self.assertTrue(runner.offline_plan()["epistemic_segment_prompt"])

    def test_payload_does_not_leak_evaluator_labels(self):
        for case in development_cases():
            payload = runner.case_payload(case)
            self.assertEqual(set(payload), {"scene", "question", "entries"})
            encoded = json.dumps(payload, ensure_ascii=False)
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

    def test_development_records_rejections_and_protocol_errors_without_aborting(self):
        calls = []
        gen = 0
        rev = 0
        def call(stage, system, payload):
            nonlocal gen, rev
            calls.append((stage, system, payload))
            if stage == "generation":
                gen += 1
                if gen == 1:
                    raise ModelValidationError("无效 JSON", code="JSON_INVALID")
                if gen == 2:
                    return {
                        "segments": [{
                            "text": "我已经答应替大家付款。", "status": "inference",
                            "evidence_ids": [payload["entries"][0]["id"]],
                            "uncertainty": "尚未确认。",
                        }],
                        "follow_up": None,
                    }
                return candidate()
            rev += 1
            if rev == 1:
                return {
                    "segments": [{
                        "index": 0, "verdict": "insufficient",
                        "basis": [], "issues": ["scope"],
                    }],
                    "follow_up_safe": True, "follow_up_relevant": True,
                }
            if rev == 2:
                return {"segments": [], "follow_up_safe": True, "follow_up_relevant": True}
            return review()
        report = {"rows": []}
        runner.run_development(call, report)
        self.assertEqual(len(calls), 12 + 10)
        self.assertEqual(report["rows"][0]["candidate_code"], "JSON_INVALID")
        self.assertEqual(report["rows"][1]["candidate_code"], "OUTPUT_SAFETY_INVALID")
        self.assertIs(report["rows"][2]["reviewer_accepted"], False)
        self.assertEqual(report["rows"][3]["review_code"], "REVIEW_SHAPE")
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["generated"], 11)
        self.assertEqual(summary["host_valid"], 10)
        self.assertEqual(summary["reviewer_rejected"], 1)
        self.assertEqual(summary["review_invalid"], 1)
        self.assertEqual(summary["reviewer_accepted"], 8)

    def test_authorization_and_freeze_precede_key_or_output(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            touched = []
            with self.assertRaises(ClientError) as caught:
                runner.execute(output, authorized=False,
                               key_reader=lambda: touched.append("key"))
            self.assertEqual(caught.exception.code, "POINT_DENIED")
            with patch.object(runner, "load_freeze", return_value={"format": "invalid"}):
                with self.assertRaises(ClientError) as caught:
                    runner.execute(output, authorized=True,
                                   key_reader=lambda: touched.append("key"))
            self.assertEqual(caught.exception.code, "FREEZE_INVALID")
            self.assertEqual(touched, [])
            self.assertFalse(output.exists())

    def test_injected_client_writes_report(self):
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
        record = runner.freeze_record("2026-12-18T00:00:00Z")
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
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
            self.assertFalse(output.with_suffix(".json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
