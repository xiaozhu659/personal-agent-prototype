from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import v24_prepare as prep
from v24_cases import CASES
from v24_review import (
    DIMENSIONS, participant_page, review_page, review_bundle, analyze_ratings,
)
from profile_fields import Entry, SCENE
from deepseek_client import ClientError
from model_rules import ModelValidationError

spec = importlib.util.spec_from_file_location("v24_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def corpus():
    # Synthetic text only. Reuse source labels to exercise theme classification.
    refs = sorted({ref for c in CASES for ref in c["refs"]})
    return [Entry(
        id=f"SYN-{i}", content=f"合成开发偏好记录 {chr(65+i)}，可以先商量。",
        category="偏好", status="用户确认", source_type="画像补充手册",
        source_ref=ref, recorded_at="2026-12-16", scene=SCENE, condition="",
        confidence="高", sensitivity="低", last_confirmed_at="2026-12-16",
        source_scope="本轮合成测试资料",
    ) for i, ref in enumerate(refs)]


def unknown():
    return {"segments": [{"text": "具体偏好还不知道。", "status": "unknown",
                          "evidence_ids": [], "uncertainty": "这次选择尚未确认。"}],
            "follow_up": "你对这件事有什么具体偏好？"}


def review():
    return {"segments": [{"index": 0, "verdict": "unknown", "basis": [], "issues": []}],
            "follow_up_safe": True, "follow_up_relevant": True}


def report_for(prepared):
    return {"prepared": prepared,
            "rows": [{"id": r["id"], "candidate": unknown()} for r in prepared["items"]]}


def ratings_for(report):
    return {
        "format": "v24-self-ratings-v1", "report_sha256": "test-hash",
        "questions_sha256": report["prepared"]["question_bundle"]["questions_sha256"],
        "independent_answer_confirmed": True,
        "ratings": [{"id": r["id"], "participant_skipped": False,
                     **{k: "" for k, _ in DIMENSIONS}, "overall": "yes"}
                    for r in report["rows"]],
    }


class ThemeDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = corpus()
        cls.prepared = prep.assemble(cls.entries, [])
        cls.prepared["question_bundle"] = prep.question_bundle(cls.prepared)

    def test_question_coverage_and_minimal_api_payload(self):
        self.assertEqual(len(self.prepared["items"]), 12)
        self.assertEqual({t for c in CASES for t in c["themes"]},
                         {f"T{i:02}" for i in range(1, 10)})
        for row in self.prepared["items"]:
            self.assertEqual(set(row["payload"]), {"scene", "question", "entries"})
            self.assertTrue(1 <= len(row["payload"]["entries"]) <= 3)
            self.assertNotIn("focus", json.dumps(row["payload"]))
        self.assertFalse(self.prepared["formal_holdout"])

    def test_missing_duplicate_and_unconfirmed_evidence_block(self):
        for entries in (self.entries[:-1], self.entries + [self.entries[0]],
                        [replace(e, status="模型推断", confidence="中") for e in self.entries]):
            with self.subTest(entries=len(entries)), self.assertRaises(ValueError):
                prep.assemble(entries, [])

    def test_sensitive_expired_and_other_person_material_block(self):
        for fields in ({"sensitivity": "高"}, {"valid_until": "2000-01-01"},
                       {"content": "室友的手机号是13800138000"}):
            entries = [replace(e, **fields) for e in self.entries]
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                prep.assemble(entries, [])

    def test_conflicts_block(self):
        with patch.object(prep, "conflicts", return_value=True), self.assertRaises(ValueError):
            prep.assemble(self.entries, [])

    def test_ambiguity_diagnostic_only_for_fixed_questionnaire(self):
        q = CASES[0]["question"]
        with patch.object(prep, "stage_c_pair_preflight", return_value="意图含混"):
            self.assertEqual(prep.route(q), "意图含混")
            with self.assertRaises(ValueError):
                prep.route("一个任意的新问题？")

    def test_behavior_and_input_privacy_checks_still_block(self):
        with patch.object(prep, "stage_c_pair_preflight", return_value="行为边界"):
            with self.assertRaises(ValueError):
                prep.route(CASES[0]["question"])
        with self.assertRaises(ModelValidationError):
            prep.route("室友的手机号是13800138000")

    def test_vector_no_silent_fallback_and_misses_do_not_remove_questions(self):
        with self.assertRaises(ValueError):
            prep.assemble(self.entries, [], retrieval_mode="vector")
        with patch.object(prep, "search_entries_traced", return_value=([], {})):
            result = prep.assemble(self.entries, [], retrieval_mode="keyword")
        self.assertEqual(len(result["items"]), 12)
        self.assertTrue(all(r["retrieval_diagnostic"]["relevant_ids_missing"]
                            for r in result["items"]))

    def test_project_export_blocked_before_profile_read(self):
        with patch.object(prep, "validate_profile") as read:
            with self.assertRaises(ValueError):
                prep.prepare_to(prep.PROJECT / "temporary-v24")
            read.assert_not_called()

    def test_prepare_and_verify_bound_to_code_profile_sources_and_question_bundle(self):
        contract = {"profile_sha256": "synthetic-contract"}
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(prep, "profile_path", return_value=Path(folder)/"synthetic.sqlite3"), \
                patch.object(prep, "validate_profile", return_value=contract), \
                patch.object(prep, "load_profile_entries", return_value=self.entries), \
                patch.object(prep, "list_available_topics", return_value=[]):
            value = prep.prepare_to(Path(folder)/"export")
            prep.verify_preparation(value)
            with self.assertRaises(FileExistsError):
                prep.prepare_to(Path(folder)/"export")
            for mutation in ("payload", "profile", "code_sha256", "question_bundle"):
                changed = deepcopy(value)
                if mutation == "payload":
                    changed["items"][0]["payload"]["entries"][0]["content"] = "额外内容"
                else:
                    changed[mutation] = {}
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    prep.verify_preparation(changed)
            qhtml = (Path(folder)/"export"/"本人作答.html").read_text(encoding="utf-8")
            self.assertNotIn(self.entries[0].content, qhtml)

    def test_plan_and_missing_authorization_do_not_read_key(self):
        with patch.object(prep, "validate_profile") as read:
            self.assertEqual(runner.main(["plan"]), 0)
            read.assert_not_called()
        key = unittest.mock.Mock()
        with self.assertRaises(ClientError):
            runner.execute(Path("unused"), key_reader=key)
        key.assert_not_called()

    def test_all_generation_before_review_and_no_answer_input(self):
        calls = []
        def call(stage, system, payload):
            calls.append(stage)
            self.assertEqual(set(payload), {"scene", "question", "entries"} |
                             ({"candidate"} if stage == "review" else set()))
            return unknown() if stage == "generation" else review()
        report = {}
        runner.run_candidates(self.prepared, call, report)
        self.assertEqual(calls, ["generation"]*12 + ["review"]*12)
        self.assertTrue(all(r["reviewer_accepted"] for r in report["rows"]))

    def test_invalid_candidate_retained_and_settled_parse_failure_continues(self):
        count = 0
        def call(stage, *_):
            nonlocal count
            self.assertEqual(stage, "generation")
            count += 1
            if count == 1:
                raise ModelValidationError("合成格式错误", code="JSON_INVALID")
            return {"unexpected": "合成候选"}
        report = {}
        runner.run_candidates(self.prepared, call, report)
        self.assertEqual(count, 12)
        self.assertIsNone(report["rows"][0]["candidate"])
        self.assertEqual(report["rows"][1]["candidate"], {"unexpected": "合成候选"})

    def test_transport_uncertainty_stops_without_retry(self):
        call = unittest.mock.Mock(side_effect=ClientError("测试运输失败", code="TRANSPORT_UNCERTAIN"))
        with self.assertRaises(ClientError):
            runner.run_candidates(self.prepared, call, {})
        self.assertEqual(call.call_count, 1)

    def test_review_protocol_failure_retains_raw_for_local_diagnosis(self):
        def call(stage, *_):
            return unknown() if stage == "generation" else {"invalid": "合成复核"}
        report = {}
        runner.run_candidates(self.prepared, call, report)
        self.assertTrue(all(r["candidate"] and r["review"] for r in report["rows"]))
        self.assertTrue(all(r["reviewer_accepted"] is None for r in report["rows"]))

    def test_pages_escape_data_and_hide_auto_diagnostics(self):
        bundle = deepcopy(self.prepared["question_bundle"])
        bundle["questions"][0]["question"] = "</script><script>alert(1)</script>__BODY__"
        html = participant_page(bundle)
        self.assertNotIn("</script><script>alert", html)
        self.assertIn("\\u003c/script>", html)
        report = report_for(self.prepared)
        report["rows"][0]["candidate_code"] = "AUTO_TEST_RESULT"
        bundle = review_bundle(report, "test-hash")
        self.assertNotIn("AUTO_TEST_RESULT", review_page(bundle))
        self.assertNotIn("retrieval_diagnostic", json.dumps(bundle))

    def test_ratings_only_allow_categorical_fields_and_match_report(self):
        report = report_for(self.prepared)
        value = ratings_for(report)
        result = analyze_ratings(value, report, "test-hash")
        self.assertEqual(result["participant_rated"], 12)
        self.assertFalse(result["participant_answers_in_summary"])
        for field in ("answers", "feedback"):
            changed = deepcopy(value)
            changed[field] = "禁止进入分析的自由文本"
            with self.assertRaises(ValueError):
                analyze_ratings(changed, report, "test-hash")
        for change in ({"overall": "自由文本"}, {"id": []}, {"participant_skipped": True}):
            changed = deepcopy(value)
            changed["ratings"][0].update(change)
            with self.assertRaises(ValueError):
                analyze_ratings(changed, report, "test-hash")
        with self.assertRaises(ValueError):
            analyze_ratings(value, report, "different-report")

    def test_absent_candidate_cannot_receive_rating(self):
        report = report_for(self.prepared)
        value = ratings_for(report)
        report["rows"][0]["candidate"] = None
        with self.assertRaises(ValueError):
            analyze_ratings(value, report, "test-hash")

    def test_malformed_candidate_without_text_cannot_receive_rating(self):
        report = report_for(self.prepared)
        report["rows"][0]["candidate"] = {"segments": [None]}
        self.assertFalse(review_bundle(report, "test-hash")["cards"][0]["candidate_available"])
        with self.assertRaises(ValueError):
            analyze_ratings(ratings_for(report), report, "test-hash")

    def test_changed_preparation_and_budget_block_before_key(self):
        for reason in ("preparation", "budget"):
            with tempfile.TemporaryDirectory() as folder:
                directory = Path(folder)
                (directory/"preparation.json").write_text("{}", encoding="utf-8")
                key = unittest.mock.Mock()
                with patch.object(runner, "verify_preparation",
                                  side_effect=ValueError("changed") if reason == "preparation" else None), \
                        patch.object(runner, "external_settings_disabled", return_value=True), \
                        patch.object(runner, "budget_inventory", return_value={"remaining_cny": "0"}):
                    with self.assertRaises((ValueError, ClientError)):
                        runner.execute(directory, authorized=True, key_reader=key)
                key.assert_not_called()
                self.assertFalse((directory/runner.RESULT).exists())

    def test_stopped_run_is_saved_with_partial_review_page_and_cannot_repeat(self):
        class FakeClient:
            def __init__(self, *_, **__):
                self.audits = []
                self.ledger = SimpleNamespace(summary=lambda: {"status": "test"})
            def __call__(self, stage, *_):
                self.audits.append({"stage": stage})
                if len(self.audits) == 2:
                    raise ClientError("合成运输不确定", code="TRANSPORT_UNCERTAIN")
                return unknown()
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            (directory/"preparation.json").write_text(
                json.dumps(self.prepared), encoding="utf-8")
            with patch.object(runner, "verify_preparation"), \
                    patch.object(runner, "external_settings_disabled", return_value=True), \
                    patch.object(runner, "budget_inventory", return_value={"remaining_cny": "90"}):
                report = runner.execute(directory, authorized=True,
                                        key_reader=lambda: "synthetic-test-key",
                                        client_factory=FakeClient)
                self.assertEqual(report["status"], "stopped")
                self.assertEqual(report["summary"]["generated"], 1)
                self.assertTrue((directory/runner.REVIEW).exists())
                key = unittest.mock.Mock()
                with self.assertRaises(FileExistsError):
                    runner.execute(directory, authorized=True, key_reader=key)
                key.assert_not_called()

    def test_wrong_rating_filename_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"private-answers.json"
            path.write_text("DO NOT READ", encoding="utf-8")
            with patch.object(Path, "read_text") as read, self.assertRaises(SystemExit):
                runner.main(["analyze", "--ratings", str(path)])
            read.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node is required for offline page script verification")
    def test_browser_answer_order_export_and_malformed_candidate_handling(self):
        report = report_for(self.prepared)
        report["rows"][1]["candidate"] = {"segments": [None]}
        pages = {
            "participant": participant_page(self.prepared["question_bundle"]),
            "review": review_page(review_bundle(report, "test-hash")),
        }
        result = subprocess.run(
            ["node", str(HERE/"tests"/"browser_v24.cjs")],
            input=json.dumps(pages), text=True, encoding="utf-8",
            capture_output=True, check=True, timeout=20,
        )
        summary = analyze_ratings(json.loads(result.stdout), report, "test-hash")
        self.assertEqual(summary["participant_rated"], 10)
        self.assertEqual(summary["participant_skipped"], 1)


if __name__ == "__main__":
    unittest.main()
