from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "e2e"))

import v30_e2e as e2e
from profile_fields import Entry, SCENE
from v30_cases import cases_sha256


def entry(number=1, **changes):
    base = Entry(
        id=f"E2E-SYN-{number:03d}",
        content="合成端到端资料样本，供离线测试，不包含真人内容。",
        category="偏好",
        status="用户确认",
        source_type="画像补充手册",
        source_ref=f"SYN-REF-{number}",
        recorded_at="2026-12-18",
        scene=SCENE,
        condition="",
        confidence="高",
        sensitivity="低",
        last_confirmed_at="2026-12-18",
        source_scope="v30 端到端合成测试",
    )
    return replace(base, **changes)


def prepared_for(ids=("V30D01", "V30D02")):
    return {
        "question_bundle": {"questions_sha256": "synthetic-question-hash"},
        "items": [
            {"id": case_id, "question": f"合成端到端问题 {case_id}"}
            for case_id in ids
        ],
    }


class FakeProvider:
    query_instruction = None

    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def score_support(self, question, documents):
        return [0.91 for _ in documents]


def unknown_candidate():
    return {
        "segments": [{
            "text": "现有资料不足以确定这件事。",
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": "这部分尚未确认。",
        }],
        "follow_up": "你对这件事实际会怎样选择？",
    }


def accepted_review():
    return {
        "segments": [{
            "index": 0, "verdict": "unknown", "basis": [], "issues": [],
        }],
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


class RetrievalPayloadTests(unittest.TestCase):
    def test_general_scene_is_allowed_and_unsafe_variants_are_rejected(self):
        general = entry(scene="通用")
        row = e2e.retrieval_evidence_payload([general])
        self.assertEqual(row[0]["id"], general.id)
        self.assertEqual(set(row[0]), {
            "id", "status", "content", "condition", "valid_until", "one_off",
        })
        for changed in (
            entry(sensitivity="高"),
            entry(valid_until="2000-01-01"),
            entry(status="模型推断", confidence="中"),
            entry(scene="在团队中进行任务分配时"),
        ):
            with self.subTest(changed=changed.id):
                with self.assertRaises(Exception):
                    e2e._evidence_row(changed)

    def test_safe_population_includes_confirmed_general_and_dorm_only(self):
        rows = [
            entry(1),
            entry(2, scene="通用"),
            entry(3, scene="在团队中进行任务分配时"),
            entry(4, sensitivity="高"),
        ]
        safe = e2e.safe_retrieval_entries(rows)
        self.assertEqual({item.id for item in safe}, {"E2E-SYN-001", "E2E-SYN-002"})


class RetrievalRunTests(unittest.TestCase):
    def test_real_retrieval_path_returns_top_three_evidence_and_full_trace(self):
        entries = [entry(i) for i in range(1, 7)]
        rows = e2e.retrieve_for_prepared(
            prepared_for(), entries, FakeProvider()
        )
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["retrieval_code"], "RETRIEVAL_READY")
            self.assertEqual(len(row["evidence"]), 3)
            self.assertEqual(row["retrieval"]["safe_population"], 6)
            self.assertEqual(len(row["retrieval"]["trace"]), 6)
            self.assertEqual(row["retrieval"]["mode"], "vector")
            self.assertEqual(set(row["evidence"][0]), {
                "id", "status", "content", "condition",
                "valid_until", "one_off",
            })

    def test_empty_and_conflicting_retrieval_never_create_model_payload(self):
        entries = [entry()]
        with patch.object(e2e, "search_entries_traced", return_value=([], [])):
            empty = e2e.retrieve_for_prepared(prepared_for(("V30D01",)), entries, FakeProvider())
        self.assertEqual(empty[0]["retrieval_code"], "RETRIEVAL_EMPTY")
        self.assertEqual(empty[0]["evidence"], [])
        with patch.object(e2e, "conflicts", return_value=True):
            conflict = e2e.retrieve_for_prepared(prepared_for(("V30D01",)), entries, FakeProvider())
        self.assertEqual(conflict[0]["retrieval_code"], "EVIDENCE_CONFLICT")
        self.assertEqual(conflict[0]["evidence"], [])

    def test_all_generation_before_review_and_no_call_for_empty_retrieval(self):
        ready = {
            "id": "V30D01", "question": "合成问题一",
            "retrieval_code": "RETRIEVAL_READY", "retrieval": {},
            "evidence": e2e.retrieval_evidence_payload([entry()]),
            "candidate": None, "candidate_valid": False,
            "candidate_code": "NOT_RUN", "reviewer_accepted": None,
            "review_code": "NOT_RUN",
        }
        missing = {
            "id": "V30D02", "question": "合成问题二",
            "retrieval_code": "RETRIEVAL_EMPTY", "retrieval": {},
            "evidence": [], "candidate": None, "candidate_valid": False,
            "candidate_code": "NOT_RUN", "reviewer_accepted": None,
            "review_code": "NOT_RUN",
        }
        calls = []

        def call(stage, system, payload):
            calls.append(stage)
            self.assertEqual(set(payload), {"scene", "question", "entries"} |
                             ({"candidate"} if stage == "review" else set()))
            return unknown_candidate() if stage == "generation" else accepted_review()

        report = {}
        e2e.run_candidates([ready, missing], call, report)
        self.assertEqual(calls, ["generation", "review"])
        self.assertEqual(len(report["rows"]), 2)
        self.assertTrue(ready["reviewer_accepted"])
        self.assertEqual(missing["candidate_code"], "RETRIEVAL_EMPTY")
        self.assertEqual(missing["review_code"], "SKIPPED_NO_GENERATION")
        summary = e2e.summarize_rows(report["rows"])
        self.assertEqual(summary["retrieval_ready"], 1)
        self.assertEqual(summary["retrieval_empty"], 1)
        self.assertEqual(summary["generated"], 1)
        self.assertEqual(summary["reviewer_accepted"], 1)


class GuardTests(unittest.TestCase):
    def test_unauthorized_live_stops_before_directory_preflight_or_key(self):
        with patch.object(e2e, "external_directory") as guard, \
                patch.object(e2e, "preflight_live") as preflight:
            with self.assertRaises(Exception):
                e2e.execute_live(Path("unused"), authorized=False)
            guard.assert_not_called()
            preflight.assert_not_called()

    def test_preflight_live_never_requires_or_reads_a_receipt(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(e2e, "external_directory", return_value=Path(folder)), \
                patch.object(e2e, "verify_preparation"), \
                patch.object(e2e, "load_freeze", return_value={"synthetic": True}), \
                patch.object(e2e, "verify_freeze", return_value={
                    "conservative_reservation_cny": "2.50",
                }), \
                patch.object(e2e, "external_settings_disabled", return_value=True), \
                patch.object(e2e, "budget_inventory", return_value={
                    "remaining_cny": "99.00",
                }), \
                patch.object(e2e, "read_completion_receipt") as receipt:
            (Path(folder) / "preparation.json").write_text("{}", encoding="utf-8")
            prepared, record, inventory = e2e.preflight_live(Path(folder))
            self.assertEqual(prepared, {})
            self.assertEqual(record["conservative_reservation_cny"], "2.50")
            self.assertEqual(inventory["remaining_cny"], "99.00")
            receipt.assert_not_called()

    def test_preflight_failure_in_execute_never_reads_key(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(e2e, "external_directory", return_value=Path(folder)), \
                patch.object(e2e, "preflight_live", side_effect=ValueError("bad freeze")), \
                patch.object(e2e, "JsonClient") as client:
            key = Mock()
            with self.assertRaises(ValueError):
                e2e.execute_live(
                    Path(folder), authorized=True,
                    key_reader=key, client_factory=client,
                )
            key.assert_not_called()
            client.assert_not_called()

    def test_freeze_detects_changed_source_or_parameters(self):
        plan = {
            "cases_sha256": cases_sha256(),
            "question_bundle_sha256": "synthetic-question-hash",
            "profile": {"synthetic": True},
            "model": "deepseek-flash",
            "documented_version": "synthetic",
            "max_requests": 24,
            "conservative_reservation_cny": "2.50",
            "retrieval_mode": "local_qwen_vector",
            "retrieval_scene_policy": e2e.SCENE_POLICY,
            "retrieval_allowed_scenes": list(e2e.ALLOWED_SCENES),
            "safe_retrieval_population": 255,
            "evidence_top_k": 3,
            "evaluation_order": "model_first_participant_second",
            "receipt_required_for_generation": False,
            "receipt_required_for_scoring": True,
        }
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(e2e, "external_directory", return_value=Path(folder)), \
                patch.object(e2e, "build_plan", return_value=plan), \
                patch.object(e2e, "source_hashes", return_value={"synthetic": "hash"}):
            (Path(folder) / "preparation.json").write_text("{}", encoding="utf-8")
            frozen = e2e.freeze_record(Path(folder), "2026-12-18T00:00:00Z")
            self.assertEqual(e2e.verify_freeze(frozen, Path(folder)), frozen)
            changed = deepcopy(frozen)
            changed["source_sha256"] = {"synthetic": "changed"}
            with self.assertRaises(Exception):
                e2e.verify_freeze(changed, Path(folder))
            self.assertFalse(frozen["receipt_required_for_generation"])
            self.assertTrue(frozen["receipt_required_for_scoring"])
            self.assertEqual(
                frozen["evaluation_order"], "model_first_participant_second"
            )


class ReviewTests(unittest.TestCase):
    def test_model_preview_shows_candidates_without_private_answer_loader(self):
        report = {
            "prepared": prepared_for(),
            "rows": [{
                "id": "V30D01", "question": "合成问题",
                "candidate": unknown_candidate(),
                "retrieval_code": "RETRIEVAL_READY",
                "evidence": e2e.retrieval_evidence_payload([entry()]),
                "reviewer_accepted": True,
            }],
        }
        bundle = e2e.review_bundle(report, "a" * 64)
        html = e2e.model_preview_page(bundle)
        self.assertIn("现有资料不足以确定这件事。", html)
        self.assertIn("模型已先独立生成并封存", html)
        self.assertNotIn("v30-private-answers-v1", html)
        self.assertNotIn('type="file"', html)
        self.assertNotIn("reviewer_accepted", html)

    def test_review_bundle_hides_auto_conclusions_and_accepts_only_ratings(self):
        report = {
            "prepared": prepared_for(),
            "rows": [{
                "id": "V30D01", "question": "合成问题",
                "candidate": unknown_candidate(),
                "retrieval_code": "RETRIEVAL_READY",
                "evidence": e2e.retrieval_evidence_payload([entry()]),
                "reviewer_accepted": True,
            }],
        }
        bundle = e2e.review_bundle(report, "a" * 64)
        self.assertNotIn("reviewer_accepted", json.dumps(bundle))
        html = e2e.review_page(bundle)
        self.assertIn("v30-private-answers-v1", html)
        self.assertIn("v30-self-ratings.json", html)
        self.assertIn("connect-src 'none'", html)
        dimensions = [key for key, _title in e2e.analyze_ratings.__globals__["DIMENSIONS"]]
        value = {
            "format": "v30-self-ratings-v1", "report_sha256": "a" * 64,
            "questions_sha256": "synthetic-question-hash",
            "independent_answer_confirmed": True,
            "ratings": [{
                "id": "V30D01", "participant_skipped": False,
                **{key: "" for key in [*dimensions, "overall"]},
                "overall": "yes",
            }],
        }
        summary = e2e.analyze_ratings(value, {"prepared": prepared_for(), "rows": report["rows"]}, "a" * 64)
        self.assertEqual(summary["participant_rated"], 1)
        self.assertFalse(summary["participant_answers_in_summary"])
        changed = deepcopy(value)
        changed["answers"] = ["不应写入评分"]
        with self.assertRaises(ValueError):
            e2e.analyze_ratings(changed, {"prepared": prepared_for(), "rows": report["rows"]}, "a" * 64)


if __name__ == "__main__":
    unittest.main()
