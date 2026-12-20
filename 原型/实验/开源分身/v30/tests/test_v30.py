from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import v30_prepare as prep
from profile_fields import Entry, SCENE
from v30_cases import CASES, cases_sha256, question_bundle, validate_cases
from v30_review import participant_page, validate_receipt


def synthetic_entries():
    refs = sorted({ref for case in CASES for ref in case["anchors"]})
    rows = []
    for number, ref in enumerate(refs, start=1):
        rows.append(Entry(
            id=f"SYN-{number:03d}",
            content=f"合成资料 {number}，用于测试本轮宿舍检索，不包含真人内容。",
            category="偏好",
            status="用户确认",
            source_type="画像补充手册",
            source_ref=ref,
            recorded_at="2026-12-18",
            scene=SCENE,
            condition="",
            confidence="高",
            sensitivity="低",
            last_confirmed_at="2026-12-18",
            source_scope="v30 合成测试",
        ))
    return rows


class FakeProvider:
    query_instruction = None

    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def score_support(self, question, documents):
        return [0.9 for _ in documents]


def receipt_for():
    return {
        "format": "v30-completion-receipt-v1",
        "questions_sha256": cases_sha256(),
        "completed": 10,
        "skipped": 2,
        "all_answered_or_explicitly_skipped": True,
        "independent_before_agent": True,
        "answers_exported": True,
        "answers_included": False,
    }


class CaseTests(unittest.TestCase):
    def test_twelve_new_questions_cover_all_themes_and_have_anchors(self):
        info = validate_cases()
        self.assertEqual(info["cases"], 12)
        self.assertEqual(info["themes"], [f"T{i:02}" for i in range(1, 10)])
        self.assertEqual(len({case["question"] for case in CASES}), 12)
        self.assertTrue(all(case["id"].startswith("V30D") for case in CASES))

    def test_participant_page_contains_only_questions_and_no_anchor_metadata(self):
        bundle = question_bundle()
        html = participant_page(bundle)
        self.assertIn("connect-src 'none'", html)
        self.assertIn("v30-private-answers.json", html)
        self.assertIn("v30-completion-receipt.json", html)
        self.assertIn("answers_included:false", html)
        self.assertNotIn("SUP-", html)
        self.assertNotIn("focus", json.dumps(bundle))

    def test_receipt_accepts_attestation_only_and_rejects_answers(self):
        value = receipt_for()
        result = validate_receipt(value, cases_sha256())
        self.assertEqual(result["completed"], 10)
        self.assertEqual(result["skipped"], 2)
        self.assertFalse(result["answers_read"])
        for mutation in ("answer", "extra_text", "wrong_hash", "bad_count",
                         "not_independent", "includes_answers"):
            changed = deepcopy(value)
            if mutation in ("answer", "extra_text"):
                changed[mutation] = "不应进入回执的文字"
            elif mutation == "wrong_hash":
                changed["questions_sha256"] = "0" * 64
            elif mutation == "bad_count":
                changed["completed"] = 11
            elif mutation == "not_independent":
                changed["independent_before_agent"] = False
            else:
                changed["answers_included"] = True
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_receipt(changed, cases_sha256())


class ProfileBoundaryTests(unittest.TestCase):
    def test_safety_filters_remove_unconfirmed_expired_sensitive_private_and_other_scene(self):
        base = synthetic_entries()[0]
        variants = [
            base,
            replace(base, id="UNCONFIRMED", status="模型推断", confidence="中"),
            replace(base, id="EXPIRED", valid_until="2000-01-01"),
            replace(base, id="HIGH", sensitivity="高"),
            replace(base, id="PRIVATE", content="室友的手机号是13800138000"),
            replace(base, id="OTHER", scene="通用"),
        ]
        safe, rejected = prep.safe_profile_entries(variants)
        self.assertEqual([entry.id for entry in safe], [base.id])
        self.assertEqual(sum(rejected.values()), 5)
        self.assertIn("not_user_confirmed", rejected)
        self.assertIn("high_sensitivity_or_privacy", rejected)
        self.assertIn("not_dorm_scene", rejected)

    def test_missing_anchor_blocks_and_duplicate_ref_expands_occurrences(self):
        entries = synthetic_entries()
        with self.assertRaises(ValueError):
            prep.resolve_anchors(CASES, entries[:-1])
        existing = next(
            entry for entry in entries if entry.source_ref == CASES[0]["anchors"][0]
        )
        duplicate = replace(existing, id="SYN-DUP", content="第二条同来源合成资料。")
        companions = [
            entry for entry in entries
            if entry.source_ref in CASES[0]["anchors"]
            and entry.source_ref != existing.source_ref
        ]
        resolved = prep.resolve_anchors(
            (CASES[0],),
            prep.safe_profile_entries([existing, duplicate, *companions])[0],
        )
        all_rows = [
            row for rows in resolved.values() for row in rows
        ]
        self.assertEqual(sum(row["ref"] == existing.source_ref for row in all_rows), 2)

    def test_project_export_is_blocked_before_profile_read(self):
        with patch.object(prep, "validate_profile") as read:
            with self.assertRaises(ValueError):
                prep.prepare_kit(prep.PROJECT / "temporary-v30")
            read.assert_not_called()


class AuditTests(unittest.TestCase):
    def test_audit_uses_zero_external_calls_and_public_summary_has_no_ids_or_text(self):
        entries = synthetic_entries()
        public, private = prep.audit_zero_model(
            entries=entries, contract={"synthetic": True},
            provider=FakeProvider(),
        )
        self.assertEqual(public["external_model_calls"], 0)
        self.assertEqual(public["api_requests"], 0)
        self.assertFalse(public["formal_holdout"])
        self.assertEqual(public["modes"]["keyword"]["summary"]["questions"], 12)
        self.assertEqual(public["modes"]["vector"]["summary"]["questions"], 12)
        encoded_public = json.dumps(public, ensure_ascii=False)
        self.assertNotIn("SYN-", encoded_public)
        self.assertNotIn("合成资料", encoded_public)
        self.assertNotIn("entry_id", encoded_public)
        self.assertIn("entry_id", json.dumps(private, ensure_ascii=False))

    def test_vector_summary_reports_gate_recall_and_accepted_overflow_terms(self):
        entries = synthetic_entries()
        public, _private = prep.audit_zero_model(
            entries=entries, contract={}, provider=FakeProvider()
        )
        summary = public["modes"]["vector"]["summary"]
        self.assertEqual(summary["anchor_occurrences"], 23)
        self.assertGreater(summary["top3_occurrences"], 0)
        self.assertIn("missing_anchor_stages", summary)
        self.assertEqual(
            sum(summary["missing_anchor_stages"].values())
            + summary["anchor_hits_top3"],
            summary["anchor_occurrences"],
        )


class KitTests(unittest.TestCase):
    def test_prepare_verify_and_receipt_never_read_or_include_private_answers(self):
        entries = synthetic_entries()
        contract = {"synthetic_contract": True}
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "kit"
            code = {"synthetic": "hash"}
            with patch.object(prep, "profile_path", return_value=Path(folder) / "profile.db"), \
                    patch.object(prep, "validate_profile", return_value=contract), \
                    patch.object(prep, "load_profile_entries", return_value=entries), \
                    patch.object(prep, "code_hashes", return_value=code):
                prepared = prep.prepare_kit(directory)
                with self.assertRaises(FileExistsError):
                    prep.prepare_kit(directory)
                prep.verify_preparation(prepared)
                html = (directory / "本人独立作答.html").read_text(encoding="utf-8")
                self.assertNotIn("合成资料", html)
                self.assertIn("v30-private-answers.json", html)
                receipt = receipt_for()
                receipt_path = Path(folder) / "v30-completion-receipt.json"
                receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
                summary = prep.read_completion_receipt(receipt_path, prepared)
                self.assertFalse(summary["answers_read"])
                private_path = Path(folder) / "v30-private-answers.json"
                private_path.write_text("{}", encoding="utf-8")
                with self.assertRaises(ValueError):
                    prep.read_completion_receipt(private_path, prepared)

    def test_changed_code_profile_or_question_bundle_blocks_verification(self):
        entries = synthetic_entries()
        contract = {"synthetic_contract": True}
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "kit"
            with patch.object(prep, "profile_path", return_value=Path(folder) / "profile.db"), \
                    patch.object(prep, "validate_profile", return_value=contract), \
                    patch.object(prep, "load_profile_entries", return_value=entries), \
                    patch.object(prep, "code_hashes", return_value={"synthetic": "hash"}):
                prepared = prep.prepare_kit(directory)
                for mutation in ("code_sha256", "profile", "question_bundle"):
                    changed = deepcopy(prepared)
                    changed[mutation] = {}
                    with self.subTest(mutation=mutation), \
                            self.assertRaises(ValueError):
                        prep.verify_preparation(changed)


if __name__ == "__main__":
    unittest.main()
