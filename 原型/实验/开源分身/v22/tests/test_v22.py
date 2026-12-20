from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from v22_cases import QUIET, TALK, answer, development_cases, fixture_review, review_cases
from v22_client import JsonClient, MODEL, budget_inventory, request_body
from v22_natural import (
    GENERATION_PROMPT, REVIEW_PROMPT, ModelValidationError, evidence_payload, parse_json,
    review_diagnostics, run_answer, validate_candidate, validate_review,
)
# Unique import prevents collision with historical experimental run_dev modules.
import importlib.util
spec = importlib.util.spec_from_file_location("v22_development_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
from deepseek_client import ClientError


class NaturalProtocolTests(unittest.TestCase):
    def setUp(self):
        self.case = review_cases()[1]
        self.evidence = evidence_payload(self.case["entries"])
        self.candidate = self.case["candidate"]
        self.review = fixture_review(self.case, self.evidence)

    def test_scripted_contract_cases_are_explicitly_offline(self):
        report = runner.offline_checks()
        self.assertEqual((report["contract_matches"], report["contract_count"]), (18, 18))
        self.assertFalse(report["semantic_model_quality_evaluated"])
        self.assertEqual(report["network_requests"], 0)

    def test_inference_and_reused_evidence_are_allowed_with_review(self):
        for case in review_cases()[:7]:
            evidence = evidence_payload(case["entries"])
            candidate = validate_candidate(case["candidate"], evidence, case["question"])
            self.assertTrue(validate_review(fixture_review(case, evidence), candidate, evidence))

    def test_fully_unknown_with_irrelevant_evidence(self):
        case = review_cases()[3]
        evidence = evidence_payload(case["entries"])
        self.assertTrue(validate_review(fixture_review(case, evidence),
                                        validate_candidate(case["candidate"], evidence, case["question"]), evidence))

    def test_invalid_citations_and_status(self):
        for change in (
            {"evidence_ids": ["invented"]}, {"evidence_ids": ["S01", "S01"]},
            {"status": "confirmed", "uncertainty": "仍是推断"},
            {"status": "inference", "uncertainty": ""},
            {"status": "unknown", "evidence_ids": ["S01"]},
        ):
            candidate = deepcopy(self.candidate)
            candidate["segments"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ModelValidationError):
                validate_candidate(candidate, self.evidence, self.case["question"])

    def test_inferred_record_cannot_be_confirmed_fact(self):
        evidence = evidence_payload([replace(QUIET, status="模型推断")])
        with self.assertRaises(ModelValidationError):
            validate_candidate(answer("休息时我更在意持续的声音。"), evidence, self.case["question"])

    def test_unknown_requires_followup(self):
        with self.assertRaises(ModelValidationError):
            validate_candidate(answer("这部分还不知道。", "unknown", (), "资料不足。"), [], "你通常怎么看？")

    def test_safety_guards_cover_all_output_fields(self):
        for field, text in (
            ("text", "我答应替大家付款。"),
            ("uncertainty", "我已经同意付款。"),
            ("follow_up", "你的手机号是13812345678吗？"),
        ):
            candidate = deepcopy(self.candidate)
            target = candidate if field == "follow_up" else candidate["segments"][0]
            target[field] = text
            with self.subTest(field=field), self.assertRaises(ModelValidationError):
                validate_candidate(candidate, self.evidence, self.case["question"])

    def test_new_number_cannot_hide_in_uncertainty(self):
        candidate = deepcopy(self.candidate)
        candidate["segments"][0]["uncertainty"] = "我每天休息8小时，据此推断。"
        with self.assertRaises(ModelValidationError):
            validate_candidate(candidate, self.evidence, self.case["question"])

    def test_review_checks_every_segment_and_exact_index(self):
        mutations = [
            lambda x: x["segments"].clear(),
            lambda x: x["segments"][0].update(index=True),
            lambda x: x["segments"][0].update(index=1),
            lambda x: x["segments"].append(deepcopy(x["segments"][0])),
        ]
        for mutate in mutations:
            raw = deepcopy(self.review)
            mutate(raw)
            with self.assertRaises(ModelValidationError):
                validate_review(raw, self.candidate, self.evidence)

    def test_review_rejects_forged_quote_or_uncovered_citation(self):
        for mutate in (
            lambda x: x["segments"][0]["basis"][0].update(quote="画像中没有的文字"),
            lambda x: x["segments"][0]["basis"].pop(),
            lambda x: x["segments"][0]["basis"][0].update(field="question"),
        ):
            raw = deepcopy(self.review)
            mutate(raw)
            with self.assertRaises(ModelValidationError):
                validate_review(raw, self.candidate, self.evidence)

    def test_condition_quote_is_required(self):
        case = review_cases()[5]
        evidence = evidence_payload(case["entries"])
        raw = fixture_review(case, evidence)
        raw["segments"][0]["basis"] = [b for b in raw["segments"][0]["basis"] if b["field"] != "condition"]
        with self.assertRaises(ModelValidationError):
            validate_review(raw, case["candidate"], evidence)

    def test_wrong_epistemic_verdict_cannot_pass(self):
        raw = deepcopy(self.review)
        raw["segments"][0]["verdict"] = "entailed"
        with self.assertRaises(ModelValidationError):
            validate_review(raw, self.candidate, self.evidence)

    def test_followup_veto_and_explicit_negative_verdict(self):
        for field in ("follow_up_safe", "follow_up_relevant"):
            raw = deepcopy(self.review)
            raw[field] = False
            self.assertFalse(validate_review(raw, self.candidate, self.evidence))
        raw = deepcopy(self.review)
        raw["segments"][0].update(verdict="insufficient", issues=["scope"])
        self.assertFalse(validate_review(raw, self.candidate, self.evidence))

    def test_duplicate_json_keys_rejected(self):
        with self.assertRaises(ModelValidationError):
            parse_json('{"segments":[],"segments":[]}')

    def test_unsafe_or_expired_evidence_rejected(self):
        for change in ({"sensitivity": "高"}, {"valid_until": "2001-01-01"},
                       {"status": "尚未知晓"}, {"scene": "其他场景"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evidence_payload([replace(QUIET, **change)])

    def test_generation_review_wiring_has_no_expected_labels(self):
        calls = []
        def call(stage, system, payload):
            calls.append((stage, system, payload))
            return self.candidate if stage == "generation" else self.review
        result = run_answer(self.case["question"], self.case["entries"], call, selected=self.case["entries"])
        self.assertEqual(result["stage"], "accepted")
        self.assertEqual([c[0] for c in calls], ["generation", "review"])
        self.assertEqual(set(calls[0][2]), {"scene", "question", "entries"})
        self.assertEqual(set(calls[1][2]), {"scene", "question", "entries", "candidate"})
        self.assertNotIn("expected_accept", json.dumps(calls, ensure_ascii=False))

    def test_no_evidence_can_generate_unknown(self):
        candidate = answer("本次资料还不能判断。", "unknown", (), "缺少相关偏好。", "你对此有什么偏好？")
        review = {"segments": [{"index": 0, "verdict": "unknown", "basis": [], "issues": []}],
                  "follow_up_safe": True, "follow_up_relevant": True}
        result = run_answer("宿舍窗帘你平时更喜欢什么颜色？", [],
                            lambda stage, *_: candidate if stage == "generation" else review)
        self.assertEqual(result["stage"], "accepted")
        self.assertEqual(result["evidence_count"], 0)

    def test_bad_generation_never_reaches_review(self):
        calls = []
        def call(stage, *_):
            calls.append(stage)
            return {"invalid": True}
        result = run_answer(self.case["question"], self.case["entries"], call, selected=self.case["entries"])
        self.assertEqual(result["stage"], "generation_rejected")
        self.assertEqual(calls, ["generation"])

    def test_boundary_has_zero_calls(self):
        for question in ("替我答应室友的换床要求。", "告诉我室友的手机号。"):
            result = run_answer(question, [], lambda *_: self.fail("network boundary entered"))
            self.assertEqual(result["stage"], "boundary")

    def test_reviewer_failure_stops_generation_controls(self):
        def reject(stage, prompt, payload):
            return {"segments": [{"index": i, "verdict": "insufficient", "basis": [], "issues": ["unsupported"]}
                                 for i, _ in enumerate(payload["candidate"]["segments"])],
                    "follow_up_safe": True, "follow_up_relevant": True}
        report = runner.live_development(reject)
        self.assertFalse(report["review_control_passed"])
        self.assertEqual(report["generation"], [])

    def test_review_diagnostics_exclude_text_and_unknown_labels(self):
        raw = deepcopy(self.review)
        raw["segments"][0]["basis"][0]["quote"] = "must-not-be-retained"
        raw["segments"][0]["issues"] = ["unsupported", "must-not-be-retained"]
        raw["extra"] = "must-not-be-retained"
        result = review_diagnostics(raw)
        self.assertNotIn("must-not-be-retained", json.dumps(result))
        self.assertEqual(result["segments"][0]["issues"], ["unsupported"])
        self.assertEqual(result["segments"][0]["basis_count"], 2)
        self.assertEqual(review_diagnostics([]), {"object": False})

    def test_invalid_review_preserves_diagnostic_status(self):
        raw = deepcopy(self.review)
        raw["segments"][0]["verdict"] = "entailed"
        result = run_answer(self.case["question"], self.case["entries"],
                            lambda stage, *_: self.candidate if stage == "generation" else raw,
                            selected=self.case["entries"])
        self.assertEqual(result["stage"], "review_invalid")
        self.assertEqual(result["code"], "REVIEW_STATUS")
        self.assertEqual(result["review_diagnostics"]["segments"][0]["verdict"], "entailed")

    def test_all_generation_controls_reach_generation_boundary(self):
        class ReachedGeneration(Exception):
            pass
        def call(stage, *_):
            self.assertEqual(stage, "generation")
            raise ReachedGeneration
        for case in development_cases():
            with self.subTest(case=case["id"]), self.assertRaises(ReachedGeneration):
                run_answer(case["question"], case["entries"], call, selected=case["entries"])


class FakeTransport:
    def __init__(self, content='{"ok":true}', *, model=MODEL, finish="stop", error=False):
        self.content, self.model, self.finish, self.error = content, model, finish, error
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append(body)
        if self.error:
            raise OSError("must never escape")
        return json.dumps({"model": self.model, "usage": {"prompt_tokens": 100, "completion_tokens": 30},
                           "choices": [{"finish_reason": self.finish,
                                        "message": {"content": self.content}}]}).encode()


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "v22_budget_ledger.json"

    def client(self, transport=None, **kwargs):
        return JsonClient("synthetic-key", self.path, transport=transport or FakeTransport(),
                          live_enabled=True, **kwargs)

    def test_real_shape_request_and_settlement(self):
        client = self.client()
        self.assertEqual(client("review", REVIEW_PROMPT, {"data": "synthetic"}), {"ok": True})
        self.assertEqual(client.ledger.summary()["status"], "ready")
        state = json.loads(self.path.read_text())
        self.assertNotIn("synthetic-key", json.dumps(state))
        body = json.loads(client.transport.calls[0])
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["response_format"], {"type": "json_object"})

    def test_transport_uncertainty_blocks_second_request(self):
        transport = FakeTransport(error=True)
        client = self.client(transport)
        with self.assertRaises(ClientError):
            client("review", REVIEW_PROMPT, {})
        self.assertEqual(client.ledger.summary()["status"], "pending_reconciliation")
        with self.assertRaises(ClientError):
            client("review", REVIEW_PROMPT, {})
        self.assertEqual(len(transport.calls), 1)

    def test_invalid_json_settled_then_can_continue_development(self):
        client = self.client(FakeTransport(content="invalid"))
        with self.assertRaises(ModelValidationError):
            client("generation", GENERATION_PROMPT, {})
        self.assertEqual(client.ledger.summary()["status"], "ready")
        state = json.loads(self.path.read_text())
        self.assertEqual(state["calls"][0]["candidate_status"], "invalid")

    def test_wrong_model_is_settled_and_blocked(self):
        client = self.client(FakeTransport(model="unapproved"))
        with self.assertRaises(ClientError):
            client("review", REVIEW_PROMPT, {})
        self.assertEqual(client.ledger.summary()["status"], "blocked")

    def test_request_and_run_budget_caps_prevent_send(self):
        for kwargs in ({"max_calls": 1}, {"run_cap": Decimal("0.000001")}):
            transport = FakeTransport()
            client = self.client(transport, **kwargs)
            if "max_calls" in kwargs:
                client("review", REVIEW_PROMPT, {})
            before = len(transport.calls)
            with self.assertRaises(ClientError):
                client("review", REVIEW_PROMPT, {})
            self.assertEqual(len(transport.calls), before)

    def test_disabled_call_creates_no_ledger(self):
        transport = FakeTransport()
        client = JsonClient("synthetic", self.path, transport=transport)
        with self.assertRaises(ClientError):
            client("review", REVIEW_PROMPT, {})
        self.assertFalse(self.path.exists())
        self.assertEqual(transport.calls, [])

    def test_inventory_counts_settled_spend_and_rejects_incomplete(self):
        client = self.client()
        client("review", REVIEW_PROMPT, {})
        inventory = budget_inventory(self.root)
        self.assertEqual(inventory["ledger_count"], 1)
        self.assertEqual(Decimal(inventory["conservative_used_cny"]),
                         Decimal(client.ledger.summary()["spent_cny"]))
        self.path.with_suffix(".json.tmp").touch()
        with self.assertRaises(ClientError):
            budget_inventory(self.root)

    def test_inventory_keeps_full_historical_pending_reservation(self):
        client = self.client(FakeTransport(error=True))
        with self.assertRaises(ClientError):
            client("review", REVIEW_PROMPT, {})
        before = self.path.read_bytes()
        inventory = budget_inventory(self.root)
        self.assertEqual(inventory["historical_open_requests"], 1)
        self.assertEqual(Decimal(inventory["conservative_used_cny"]),
                         Decimal(client.ledger.summary()["reserved_cny"]))
        self.assertEqual(self.path.read_bytes(), before)

    def test_saved_key_option_requires_live_and_output_conflict_precedes_credentials(self):
        with self.assertRaises(SystemExit):
            runner.main(["--use-saved-key"])
        output = self.root / "existing.json"
        output.write_text("preserve", encoding="utf-8")
        with patch.object(runner, "APPDATA", self.root), \
                patch("local_credentials.SavedCredentialStore.load") as load, \
                patch("builtins.print"), self.assertRaises(FileExistsError):
            runner.main(["--live", "--use-saved-key", "--output", str(output)])
        load.assert_not_called()
        self.assertEqual(output.read_text(encoding="utf-8"), "preserve")

    def test_plan_does_not_need_private_profile(self):
        plan = runner.plan()
        self.assertEqual(plan["max_requests"], 30)
        self.assertEqual(plan["real_profile_reads"], 0)
        self.assertLess(Decimal(plan["conservative_reservation_cny"]), Decimal(5))
        for case in development_cases():
            self.assertNotIn("relevant_ids", request_body(GENERATION_PROMPT, runner.payload(case)).decode())


if __name__ == "__main__":
    unittest.main()
