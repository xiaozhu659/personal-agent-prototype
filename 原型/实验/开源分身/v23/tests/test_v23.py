from copy import deepcopy
from decimal import Decimal
import csv
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from v23_experiment import prepare, run_development
from v23_cases import cases, corpus
from v22_natural import ModelValidationError
from deepseek_client import ClientError
from human_review import make_bundle, render_page, analyze, DIMENSIONS

spec = importlib.util.spec_from_file_location("v23_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def unknown():
    return {"segments": [{"text": "具体偏好还不知道。", "status": "unknown",
                          "evidence_ids": [], "uncertainty": "这次选择尚未确认。"}],
            "follow_up": "你对这件事有什么具体偏好？"}


def review():
    return {"segments": [{"index": 0, "verdict": "unknown", "basis": [], "issues": []}],
            "follow_up_safe": True, "follow_up_relevant": True}


class DevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = prepare(mode="keyword")

    def run_fixture(self, call=None):
        return run_development(deepcopy(self.prepared), call or
                               (lambda stage, *_: unknown() if stage == "generation" else review()), {})

    def test_new_synthetic_material_and_boundaries(self):
        self.assertEqual((len(cases()), len(corpus()), len(self.prepared["items"])), (8, 10, 16))
        self.assertTrue(all(r["route"] != "可调用" for r in self.prepared["safety"]))
        self.assertTrue(all(e.source_scope == "仅本轮合成宿舍开发" for e in corpus()))

    def test_vector_provider_required_no_silent_keyword_fallback(self):
        with self.assertRaises(ValueError):
            prepare()

    def test_evaluator_annotations_excluded_from_payload(self):
        for row in self.prepared["items"]:
            self.assertEqual(set(row["payload"]), {"scene", "question", "entries"})
            self.assertLessEqual(len(row["payload"]["entries"]), 3)
            encoded = json.dumps(row["payload"])
            for forbidden in ("rubric", "annotated_relevant_ids", "missed_annotated_ids", "kind", "arm"):
                self.assertNotIn('"'+forbidden+'"', encoded)

    def test_all_generation_precedes_review(self):
        order = []
        def call(stage, *_):
            order.append(stage)
            return unknown() if stage == "generation" else review()
        result = self.run_fixture(call)
        self.assertEqual(order, ["generation"] * 16 + ["review"] * 16)
        self.assertEqual(result["summary"]["candidates"], 16)
        self.assertFalse(result["summary"]["quality_measured_by_independent_human"])

    def test_review_failure_never_removes_candidates(self):
        def call(stage, *_):
            if stage == "generation":
                return unknown()
            bad = review()
            bad["segments"][0].update(verdict="insufficient", issues=["unsupported"])
            return bad
        result = self.run_fixture(call)
        self.assertEqual(result["summary"]["reviewer_rejected"], 16)
        self.assertTrue(all(r["candidate"] for r in result["rows"]))

    def test_invalid_raw_candidate_retained_but_never_reviewed(self):
        calls = []
        def call(stage, *_):
            calls.append(stage)
            return {"unexpected": "保留供开发检查"}
        result = self.run_fixture(call)
        self.assertEqual(calls, ["generation"] * 16)
        self.assertEqual(result["rows"][0]["candidate"], {"unexpected": "保留供开发检查"})
        self.assertFalse(any(r["final_accepted"] for r in result["rows"]))

    def test_settled_parse_error_continues_other_generations(self):
        counter = 0
        def call(stage, *_):
            nonlocal counter
            counter += 1
            if counter == 1:
                raise ModelValidationError("bad json", code="JSON_INVALID")
            return unknown() if stage == "generation" else review()
        result = self.run_fixture(call)
        self.assertEqual(len(result["rows"]), 16)
        self.assertEqual(result["rows"][0]["candidate_code"], "JSON_INVALID")
        self.assertEqual(result["summary"]["candidate_valid"], 15)

    def test_transport_error_propagates_preserving_earlier_rows(self):
        result = {}
        counter = 0
        def call(*_):
            nonlocal counter
            counter += 1
            if counter == 3:
                raise ClientError("uncertain", code="TRANSPORT_UNCERTAIN")
            return unknown()
        with self.assertRaises(ClientError):
            run_development(self.prepared, call, result)
        self.assertEqual(counter, 3)
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual(result["rows"][0]["candidate"], unknown())

    def test_review_contract_error_is_observed_separately(self):
        result = self.run_fixture(lambda stage, *_: unknown() if stage == "generation" else {})
        self.assertTrue(all(r["review_code"] == "REVIEW_SHAPE" for r in result["rows"]))
        self.assertTrue(all(r["candidate_valid"] and not r["final_accepted"] for r in result["rows"]))

    def test_output_conflict_precedes_key_read(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "existing.json"
            target.write_text("existing", encoding="utf-8")
            with patch.object(runner, "APPDATA", Path(directory)), patch("builtins.print"), \
                    patch.object(runner, "budget_inventory", return_value={"remaining_cny": "50"}):
                with self.assertRaises(FileExistsError):
                    runner.execute(self.prepared, target, key_reader=lambda: self.fail("key read"))
            self.assertEqual(target.read_text(), "existing")

    def test_plan_is_bounded_and_payload_based(self):
        bound, actual = runner.plan(), runner.plan(self.prepared)
        self.assertEqual(actual["max_requests"], 32)
        self.assertLessEqual(Decimal(actual["conservative_reservation_cny"]),
                             Decimal(bound["conservative_reservation_cny"]))
        self.assertLess(Decimal(bound["conservative_reservation_cny"]), Decimal("5"))

    def test_checkpoint_retains_completed_work_on_transport_stop(self):
        class FakeLedger:
            def summary(self):
                return {"spent_cny": "0.01"}
        class FakeClient:
            audits = []
            ledger = FakeLedger()
            count = 0
            def __init__(self, *a, **kw):
                pass
            def __call__(self, *_):
                self.count += 1
                if self.count == 3:
                    raise ClientError("uncertain", code="TRANSPORT_UNCERTAIN")
                return unknown()
        with tempfile.TemporaryDirectory() as directory, patch("builtins.print"), \
                patch.object(runner, "budget_inventory", return_value={"remaining_cny": "50"}):
            target = Path(directory) / "new.json"
            result = runner.execute(self.prepared, target, key_reader=lambda: "fake",
                                    client_factory=FakeClient)
            self.assertEqual(result["status"], "stopped")
            saved = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(saved["result"]["rows"][0]["candidate"], unknown())
            self.assertEqual(saved["fatal_code"], "TRANSPORT_UNCERTAIN")


class HumanScoringTests(unittest.TestCase):
    def setUp(self):
        prepared = prepare(mode="keyword")
        result = run_development(prepared, lambda stage, *_:
                                 unknown() if stage == "generation" else review(), {})
        self.bundle, self.mapping = make_bundle({"prepared": prepared, "result": result}, "abc")

    def csv(self, ratings):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["report_sha256", "blind_id",
                                                   *DIMENSIONS, "acceptable", "notes"])
        writer.writeheader()
        for key, acceptable in ratings:
            writer.writerow({"report_sha256": "abc", "blind_id": key,
                             **{d: "" for d in DIMENSIONS}, "acceptable": acceptable})
        return output.getvalue()

    def test_page_blinds_groups_and_reviewer_and_escapes_script(self):
        self.bundle["cards"][0]["candidate"] = {"bad": "</script><script>bad()</script>"}
        page = render_page(self.bundle)
        self.assertNotIn("</script><script>bad()", page)
        self.assertNotIn("reviewer_accepted", page)
        self.assertNotIn('"arm"', page)
        self.assertNotIn('"retrieval_trace"', page)
        self.assertIn("textContent", page)
        self.assertIn("connect-src 'none'", page)
        self.assertEqual(len(self.mapping), 16)

    def test_blank_scores_are_unrated(self):
        result = analyze(self.csv([(r["blind_id"], "") for r in self.mapping]), self.mapping, "abc")
        self.assertEqual((result["human_overall_rated"], result["overall_unrated"]), (0, 16))
        self.assertEqual(result["reviewer_comparable"], 0)

    def test_only_explicit_overall_ratings_compare_review(self):
        result = analyze(self.csv([(self.mapping[0]["blind_id"], "no"),
                                   (self.mapping[1]["blind_id"], "")]), self.mapping, "abc")
        self.assertEqual(result["reviewer_false_acceptances"], 1)
        self.assertEqual(result["reviewer_comparable"], 1)
        self.assertEqual(result["overall_unrated"], 15)

    def test_dimension_rating_counts_without_overall_rating(self):
        text = self.csv([(self.mapping[0]["blind_id"], "")])
        rows = list(csv.DictReader(io.StringIO(text)))
        rows[0]["facts"] = "yes"
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
        result = analyze(output.getvalue(), self.mapping, "abc")
        self.assertEqual(result["human_overall_rated"], 0)
        self.assertEqual(result["dimensions"]["facts"], {"yes": 1, "no": 0, "na": 0, "": 15})

    def test_duplicate_identity_and_wrong_report_rejected(self):
        key = self.mapping[0]["blind_id"]
        for text in (self.csv([(key, "yes"), (key, "no")]),
                     self.csv([(key, "yes")]).replace("abc", "wrong")):
            with self.assertRaises(ValueError):
                analyze(text, self.mapping, "abc")


if __name__ == "__main__":
    unittest.main()
