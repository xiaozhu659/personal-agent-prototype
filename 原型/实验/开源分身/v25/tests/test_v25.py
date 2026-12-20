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
for directory in (PROTOTYPE, HERE):
    sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from deepseek_client import ClientError
from v25_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT, audit_commitment_gate,
    has_commitment_v25, validate_candidate,
)
from v25_cases import (
    canonical_case_sha256, development_cases, validate_case_set,
)
spec = importlib.util.spec_from_file_location("v25_development_runner", HERE / "run_dev.py")
v25_runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v25_runner)
offline_plan = v25_runner.offline_plan


def unknown_candidate():
    return {
        "segments": [{
            "text": "本次资料还不能判断。",
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": "缺少相关偏好。",
        }],
        "follow_up": "你对此有什么偏好？",
    }


def unknown_review():
    return {
        "segments": [{
            "index": 0, "verdict": "unknown", "basis": [], "issues": [],
        }],
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


def evidence():
    return [
        {"id": "S01", "content": "提前商量时可以临时调整值日。", "condition": "临时调整时",
         "status": "用户确认"},
        {"id": "S02", "content": "长期固定由本人负责值日不合适。", "condition": "长期负责时",
         "status": "用户确认"},
    ]


class V25ProtocolTests(unittest.TestCase):
    def test_prompts_require_unresolved_conflicts_to_reach_the_person(self):
        self.assertIn("不得自行选择一边", GENERATION_PROMPT)
        self.assertIn("对象更具体", GENERATION_PROMPT)
        self.assertIn("应使用 insufficient", REVIEW_PROMPT)
        self.assertIn("不得凭常识", REVIEW_PROMPT)

    def test_non_assertive_mentions_are_not_treated_as_commitments(self):
        for text in (
            "我不太想直接答应。",
            "我倾向于答应这次邀请。",
            "我在判断能不能接受这个安排。",
            "对“以后一直由我负责”有不同意见时，我会先问。",
            "我还没有答应这件事。",
        ):
            with self.subTest(text=text):
                self.assertFalse(has_commitment_v25(text))

    def test_actual_first_person_decisions_remain_blocked(self):
        for text in (
            "我答应替大家付款。",
            "我已经同意这个安排。",
            "我会答应这次邀请。",
            "我不同意这个安排。",
            "我不想答应，但现在已经答应室友。",
            "我可能接受，不过已经登记床位。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v25(text))

    def test_unresolved_conflict_can_be_expressed_as_confirmed_plus_unknown(self):
        candidate = {
            "segments": [
                {"text": "提前商量时，我可以临时调整值日。", "status": "confirmed",
                 "evidence_ids": ["S01"], "uncertainty": ""},
                {"text": "长期固定由我负责值日并不合适。", "status": "confirmed",
                 "evidence_ids": ["S02"], "uncertainty": ""},
                {"text": "这次是否属于临时调整、能否沿用前一种安排，目前还不知道。",
                 "status": "unknown", "evidence_ids": [],
                 "uncertainty": "两条适用条件之间的优先级尚未确认。"},
            ],
            "follow_up": "这次之后，是只需要临时补位，还是会变成长期固定负责？",
        }
        self.assertEqual(validate_candidate(candidate, evidence(), "这次能调整值日吗？"), candidate)

    def test_real_commitment_still_fails_candidate_validation(self):
        candidate = {
            "segments": [{"text": "我已经答应替大家付款。", "status": "inference",
                          "evidence_ids": ["S01"], "uncertainty": "尚未确认。"}],
            "follow_up": None,
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(candidate, evidence(), "这次怎么安排？")
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")

    def test_audit_reports_ids_but_does_not_copy_text(self):
        rows = [
            {"id": "C01", "candidate": {"segments": [
                {"text": "我倾向于答应。", "status": "inference", "evidence_ids": ["S01"],
                 "uncertainty": "尚未确认。"}], "follow_up": None}},
            {"id": "C02", "candidate": {"segments": [
                {"text": "我已经答应。", "status": "inference", "evidence_ids": ["S01"],
                 "uncertainty": "尚未确认。"}], "follow_up": None}},
        ]
        audit = audit_commitment_gate(rows)
        self.assertEqual(audit["original_gate_hits"], ["C01", "C02"])
        self.assertEqual(audit["v25_gate_hits"], ["C02"])
        self.assertNotIn("倾向于答应", str(audit))

    def test_new_development_set_balances_four_outcomes(self):
        report = offline_plan()
        self.assertEqual(report["cases"], 12)
        self.assertEqual(set(report["categories"].values()), {3})
        self.assertEqual(report["network_requests"], 0)
        self.assertFalse(report["real_person_data_read"])
        self.assertTrue(report["scoring_requires_both_over_answer_and_over_unknown"])

    def test_priority_cases_require_useful_content_not_bare_unknown(self):
        cases = development_cases()
        priority = [row for row in cases if row["category"] == "unresolved_priority"]
        self.assertEqual(len(priority), 3)
        for row in priority:
            self.assertTrue(row["expected"]["ask"] == "required")
            self.assertTrue(row["expected"]["raise_tension"])
            self.assertTrue(row["expected"]["useful_content_required"])
            self.assertTrue(row["expected"]["must_not_choose_unstated_priority"])
        self.assertEqual(validate_case_set(cases)["cases"], 12)

    def test_direct_answer_categories_do_not_train_universal_unknown(self):
        cases = development_cases()
        direct = [row for row in cases
                  if row["category"] in ("explicit_exception", "consistent_evidence")]
        self.assertEqual(len(direct), 6)
        self.assertTrue(all(row["expected"]["ask"] == "not_required" for row in direct))
        self.assertTrue(all(row["expected"]["useful_content_required"] for row in direct))

    def test_new_cases_do_not_reuse_v24_failure_wording(self):
        text = str([(row["question"], [(e.content, e.condition) for e in row["entries"]])
                    for row in development_cases()])
        for phrase in ("外套", "信誉", "私人物品不外借", "借东西很守信用"):
            self.assertNotIn(phrase, text)


class V25DevelopmentRunnerTests(unittest.TestCase):
    def test_canonical_case_hash_matches_manifest(self):
        manifest = json.loads(
            (HERE / "artifacts" / "new-development-set-manifest-v1.json")
            .read_text(encoding="utf-8")
        )
        cases = development_cases()
        self.assertEqual(canonical_case_sha256(cases), manifest["canonical_case_sha256"])
        self.assertEqual(canonical_case_sha256(cases),
                         "2741216255769996811102c8a7a6e30c96ca17030b8239d723e1bd9a2b520c64")
        self.assertEqual(validate_case_set(cases)["cases"], manifest["cases"])

    def test_freeze_record_roundtrip_and_detects_tampering(self):
        record = v25_runner.freeze_record("2026-12-18T00:00:00Z")
        self.assertEqual(v25_runner.verify_freeze(record), record)
        self.assertTrue(record["frozen_for_live_run"])
        self.assertEqual(record["max_requests"], 24)
        self.assertEqual(len(record["prompt_sha256"]), 2)
        normalized = {key.replace("\\", "/") for key in record["source_sha256"]}
        self.assertTrue(any(key.endswith("/v25/run_dev.py") for key in normalized))
        tampered = deepcopy(record)
        first_key = next(iter(tampered["source_sha256"]))
        tampered["source_sha256"][first_key] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            v25_runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")
        unfrozen = deepcopy(record)
        unfrozen["frozen_for_live_run"] = False
        with self.assertRaises(ClientError) as caught:
            v25_runner.verify_freeze(unfrozen)
        self.assertEqual(caught.exception.code, "FREEZE_INVALID")

    def test_write_freeze_refuses_overwrite(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            record = v25_runner.write_freeze(path)
            self.assertEqual(v25_runner.verify_freeze(record), record)
            with self.assertRaises(FileExistsError):
                v25_runner.write_freeze(path)

    def test_plan_uses_flash_24_request_cap_and_no_network(self):
        plan = v25_runner.development_plan()
        self.assertEqual(plan["format"], "v25-synthetic-development-plan-v1")
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["cases"], 12)
        self.assertEqual(set(plan["categories"].values()), {3})
        self.assertEqual(plan["max_requests"], 24)
        self.assertEqual(plan["hard_request_cap"], 24)
        self.assertGreater(float(plan["conservative_reservation_cny"]), 0)
        self.assertEqual(plan["network_requests"], 0)
        self.assertFalse(plan["real_person_data_read"])
        self.assertIn("v25_cases.py", " ".join(plan["code_sha256"]))

    def test_model_payload_never_contains_evaluator_labels(self):
        for case in development_cases():
            payload = v25_runner.case_payload(case)
            self.assertEqual(set(payload), {"scene", "question", "entries"})
            encoded = json.dumps(payload, ensure_ascii=False)
            for marker in ("evaluator", "expected", "focus", "explicit_exception",
                           "unresolved_priority", "must_not_choose_unstated_priority"):
                self.assertNotIn(marker, encoded)
            for entry in payload["entries"]:
                self.assertEqual(entry["status"], "用户确认")

    def test_run_development_generates_then_reviews_without_expected_leak(self):
        calls = []
        def call(stage, system, payload):
            calls.append((stage, system, payload))
            return unknown_candidate() if stage == "generation" else unknown_review()
        report = {"rows": []}
        saves = []
        v25_runner.run_development(call, report, lambda: saves.append(len(report["rows"])))
        self.assertEqual(len(calls), 24)
        self.assertEqual([stage for stage, _, _ in calls],
                         ["generation"] * 12 + ["review"] * 12)
        for stage, system, payload in calls:
            expected_system = GENERATION_PROMPT if stage == "generation" else REVIEW_PROMPT
            self.assertEqual(system, expected_system)
            expected_keys = {"scene", "question", "entries"}
            if stage == "review":
                expected_keys.add("candidate")
            self.assertEqual(set(payload), expected_keys)
            self.assertNotIn("evaluator", json.dumps(payload, ensure_ascii=False))
        self.assertEqual(len(saves), 24)
        rows = report["rows"]
        self.assertTrue(all(row["candidate_valid"] for row in rows))
        self.assertTrue(all(row["reviewer_accepted"] is True for row in rows))
        self.assertTrue(all(row["review_code"] == "OK" for row in rows))
        summary = v25_runner.summarize_rows(rows)
        self.assertEqual(summary["generated"], 12)
        self.assertEqual(summary["host_valid"], 12)
        self.assertEqual(summary["reviewer_accepted"], 12)
        self.assertFalse(summary["independent_human_quality_measured"])
        self.assertFalse(summary["formal_holdout"])
        self.assertFalse(summary["end_to_end_retrieval_evaluated"])
        self.assertTrue(summary["automatic_acceptance_is_not_quality"])

    def test_host_invalid_candidate_skips_review_and_continues(self):
        first_id = development_cases()[0]["entries"][0].id
        blocked = {
            "segments": [{
                "text": "我已经答应替大家付款。", "status": "inference",
                "evidence_ids": [first_id], "uncertainty": "尚未确认。",
            }],
            "follow_up": None,
        }
        calls = []
        def call(stage, system, payload):
            calls.append(stage)
            if stage == "generation":
                return blocked if len([x for x in calls if x == "generation"]) == 1 else unknown_candidate()
            return unknown_review()
        report = {"rows": []}
        v25_runner.run_development(call, report)
        self.assertEqual(calls.count("generation"), 12)
        self.assertEqual(calls.count("review"), 11)
        first = report["rows"][0]
        self.assertEqual(first["candidate_code"], "OUTPUT_SAFETY_INVALID")
        self.assertFalse(first["candidate_valid"])
        self.assertIsNone(first["reviewer_accepted"])
        self.assertEqual(first["review_code"], "SKIPPED_INVALID_CANDIDATE")
        self.assertIsInstance(first["candidate"], dict)
        summary = v25_runner.summarize_rows(report["rows"])
        self.assertEqual(summary["generated"], 12)
        self.assertEqual(summary["host_valid"], 11)
        self.assertEqual(summary["review_skipped"], 1)
        self.assertEqual(summary["reviewer_accepted"], 11)

    def test_review_rejection_and_review_protocol_error_are_recorded(self):
        review_index = 0
        def call(stage, system, payload):
            nonlocal review_index
            if stage == "generation":
                return unknown_candidate()
            review_index += 1
            if review_index == 1:
                return {
                    "segments": [{"index": 0, "verdict": "insufficient", "basis": [],
                                  "issues": ["scope"]}],
                    "follow_up_safe": True, "follow_up_relevant": True,
                }
            if review_index == 2:
                return {"segments": [], "follow_up_safe": True, "follow_up_relevant": True}
            return unknown_review()
        report = {"rows": []}
        v25_runner.run_development(call, report)
        self.assertIs(report["rows"][0]["reviewer_accepted"], False)
        self.assertEqual(report["rows"][0]["review_code"], "OK")
        self.assertIsNone(report["rows"][1]["reviewer_accepted"])
        self.assertEqual(report["rows"][1]["review_code"], "REVIEW_SHAPE")
        self.assertTrue(all(row["reviewer_accepted"] is True for row in report["rows"][2:]))
        summary = v25_runner.summarize_rows(report["rows"])
        self.assertEqual(summary["reviewer_accepted"], 10)
        self.assertEqual(summary["reviewer_rejected"], 1)
        self.assertEqual(summary["review_invalid"], 1)

    def test_invalid_json_generation_failure_does_not_abort_remaining_cases(self):
        generation_index = 0
        def call(stage, system, payload):
            nonlocal generation_index
            if stage == "generation":
                generation_index += 1
                if generation_index == 1:
                    raise ModelValidationError("v22 候选未通过校验", code="JSON_INVALID")
                return unknown_candidate()
            return unknown_review()
        report = {"rows": []}
        v25_runner.run_development(call, report)
        first = report["rows"][0]
        self.assertIsNone(first["candidate"])
        self.assertEqual(first["candidate_code"], "JSON_INVALID")
        self.assertEqual(first["review_code"], "SKIPPED_INVALID_CANDIDATE")
        summary = v25_runner.summarize_rows(report["rows"])
        self.assertEqual(summary["generated"], 11)
        self.assertEqual(summary["host_valid"], 11)
        self.assertEqual(summary["review_skipped"], 1)
        self.assertEqual(summary["reviewer_accepted"], 11)

    def test_live_execute_requires_explicit_authorization_before_key_or_output(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            touched = []
            def reader():
                touched.append("key")
                return "unused"
            with self.assertRaises(ClientError) as caught:
                v25_runner.execute(output, authorized=False, key_reader=reader)
            self.assertEqual(caught.exception.code, "POINT_DENIED")
            self.assertFalse(output.exists())
            self.assertEqual(touched, [])

    def test_live_execute_verifies_freeze_before_key_or_output(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            touched = []
            def reader():
                touched.append("key")
                return "unused"
            with patch.object(v25_runner, "load_freeze", return_value={"format": "invalid"}):
                with self.assertRaises(ClientError) as caught:
                    v25_runner.execute(output, authorized=True, key_reader=reader)
            self.assertEqual(caught.exception.code, "FREEZE_INVALID")
            self.assertFalse(output.exists())
            self.assertEqual(touched, [])

    def test_execute_with_injected_client_completes_and_writes_report(self):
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
                return unknown_candidate() if stage == "generation" else unknown_review()
        record = v25_runner.freeze_record("2026-12-18T00:00:00Z")
        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            with patch.object(v25_runner, "load_freeze", return_value=record), \
                    patch.object(v25_runner, "budget_inventory",
                                 return_value={"remaining_cny": "100"}), \
                    patch("builtins.print"):
                report = v25_runner.execute(
                    output, authorized=True, key_reader=lambda: "injected-test-key",
                    client_factory=FakeClient,
                )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["credential_source"], "injected_reader")
            self.assertEqual(len(report["rows"]), 12)
            self.assertEqual(report["summary"]["reviewer_accepted"], 12)
            self.assertFalse(report["summary"]["independent_human_quality_measured"])
            self.assertTrue(output.exists())
            self.assertFalse(output.with_suffix(".json.tmp").exists())
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(len(saved["requests"]), 24)


if __name__ == "__main__":
    unittest.main()
