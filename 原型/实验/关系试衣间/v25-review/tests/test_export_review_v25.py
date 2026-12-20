"""Offline tests for the isolated v25 plaintext review exporter."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
REVIEW_ROOT = HERE.parent
if str(REVIEW_ROOT) not in sys.path:
    sys.path.insert(0, str(REVIEW_ROOT))

import export_review as exporter  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_SCHEMA,
)
from fidelity_contract import FIXED_UNCERTAINTY, case_frame  # noqa: E402
import run_revision_development as v25_runner  # noqa: E402


def _capture(raw: str) -> dict[str, object]:
    encoded = raw.encode("utf-8")
    return {
        "raw": raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": False,
    }


def _accepted_evidence(
    case: dict[str, object],
    *,
    sequence: int,
    candidate_text: str,
) -> dict[str, object]:
    generated_raw = '{"claims":[{"text":"</script><script>alert(\'raw\')</script>"}]}'
    reviewed_raw = '{"verdict":"faithful","note":"<img src=x onerror=1>"}'
    return {
        "case_id": case["case_id"],
        "sequence": sequence,
        "accepted": True,
        "result_code": "",
        "verdict": "faithful",
        "generation_calls_delta": 1,
        "review_calls_delta": 1,
        "frame_digest": case_frame(case)["frame_digest"],
        "candidate_digest": "a" * 64,
        "candidate_text": candidate_text,
        "rendered_text": candidate_text + " " + FIXED_UNCERTAINTY,
        "generated": _capture(generated_raw),
        "reviewed": _capture(reviewed_raw),
        "captured_at": "2026-12-19T12:00:00Z",
    }


def _payload(
    record: dict[str, object],
    *,
    run_id: str,
    case_count: int,
    candidate_text: str = "这是一条用于离线转义测试的候选。",
) -> dict[str, object]:
    cases = record["cases"]
    return {
        "schema": VAULT_SCHEMA,
        "run_id": run_id,
        "created_at": "2026-12-19T12:00:00Z",
        "updated_at": "2026-12-19T12:00:01Z",
        "freeze_sha256": record["freeze_sha256"],
        "model_policy": {
            "generator_model_id": "deepseek-flash",
            "reviewer_model_id": "deepseek-flash",
            "same_model_two_call_review": True,
            "review_model_independence": False,
        },
        "cases": [
            _accepted_evidence(
                cases[index],
                sequence=index + 1,
                candidate_text=candidate_text,
            )
            for index in range(case_count)
        ],
    }


class ReviewExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.record = v25_runner.load_freeze()

    def _vault(self, path: Path, payload: dict[str, object], cipher):
        EvidenceVault(path, cipher=cipher).save(payload)

    def test_export_requires_confirmation_and_refuses_repository_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cipher = v25_runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            self._vault(
                vault_path,
                _payload(self.record, run_id="1" * 32, case_count=1),
                cipher,
            )
            output = root / "review.html"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    vault_path,
                    output,
                    confirmation=None,
                    cipher=cipher,
                )
            self.assertEqual(caught.exception.code, "EXPORT_CONFIRMATION_REQUIRED")
            self.assertFalse(output.exists())
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    vault_path,
                    root / "review.txt",
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=cipher,
                )
            self.assertEqual(caught.exception.code, "EXPORT_SUFFIX_INVALID")
            forbidden = exporter.V25_ROOT / "forbidden-review-test.html"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    vault_path,
                    forbidden,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=cipher,
                )
            self.assertEqual(caught.exception.code, "EXPORT_INSIDE_REPOSITORY")
            self.assertFalse(forbidden.exists())

    def test_export_escapes_model_and_raw_text_without_mutating_vault(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cipher = v25_runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            payload = _payload(
                self.record,
                run_id="2" * 32,
                case_count=1,
                candidate_text="<script>alert(1)</script> 正常措辞",
            )
            self._vault(vault_path, payload, cipher)
            vault_hash = hashlib.sha256(vault_path.read_bytes()).hexdigest()
            output = root / "review.html"
            result = exporter.export_review(
                vault_path,
                output,
                confirmation=exporter.EXPORT_CONFIRMATION,
                cipher=cipher,
            )
            self.assertTrue(result["plaintext_exported"])
            self.assertTrue(result["vault_unchanged"])
            self.assertEqual(result["real_model_calls"], 0)
            self.assertEqual(result["records"], 1)
            self.assertEqual(result["accepted"], 1)
            self.assertEqual(result["rejected"], 0)
            self.assertEqual(
                hashlib.sha256(vault_path.read_bytes()).hexdigest(),
                vault_hash,
            )
            html_text = output.read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_text)
            self.assertNotIn("<script>alert(1)</script>", html_text)
            self.assertNotIn("</script><script>alert('raw')</script>", html_text)
            self.assertNotIn("<img src=x onerror=1>", html_text)
            self.assertIn("关系试衣间 v25 模型正文人工复核", html_text)
            self.assertIn("v25 专项复核重点", html_text)
            self.assertIn("relationship-fitting-room-v25-human-ratings-v1", html_text)
            self.assertIn("v25-human-ratings-", html_text)
            self.assertNotIn("relationship-fitting-room-v24-human-ratings-v1", html_text)
            self.assertIn("Content-Security-Policy", html_text)
            self.assertIn("connect-src 'none'", html_text)
            self.assertIn("object-src 'none'", html_text)
            self.assertIn("V25W01", html_text)
            self.assertIn("含义是否保留", html_text)
            self.assertIn("措辞是否自然", html_text)
            with self.assertRaises(FileExistsError):
                exporter.export_review(
                    vault_path,
                    output,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=cipher,
                )

    def test_all_eight_placeholder_cases_render_offline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cipher = v25_runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            self._vault(
                vault_path,
                _payload(self.record, run_id="3" * 32, case_count=8),
                cipher,
            )
            output = root / "all-eight.html"
            result = exporter.export_review(
                vault_path,
                output,
                confirmation=exporter.EXPORT_CONFIRMATION,
                cipher=cipher,
            )
            self.assertEqual(result["records"], 8)
            self.assertEqual(result["accepted"], 8)
            html_text = output.read_text(encoding="utf-8")
            for index in range(1, 9):
                self.assertIn(f"V25W{index:02d}", html_text)
            self.assertEqual(html_text.count('class="case" data-case-id='), 8)

    def test_vault_from_different_freeze_is_rejected_before_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cipher = v25_runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            payload = _payload(self.record, run_id="4" * 32, case_count=1)
            payload["freeze_sha256"] = "e" * 64
            self._vault(vault_path, payload, cipher)
            output = root / "review.html"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    vault_path,
                    output,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=cipher,
                )
            self.assertEqual(caught.exception.code, "EVIDENCE_FREEZE_MISMATCH")
            self.assertFalse(output.exists())

    def test_case_binding_mismatch_is_rejected(self):
        payload = _payload(self.record, run_id="5" * 32, case_count=1)
        bad = deepcopy(payload)
        bad["cases"][0]["case_id"] = "V25W08"
        with self.assertRaises(EvidenceVaultError) as caught:
            exporter.render_review_html(bad, self.record["cases"])
        self.assertEqual(caught.exception.code, "EVIDENCE_FREEZE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
