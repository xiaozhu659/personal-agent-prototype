"""Offline tests for the isolated v27 plaintext review exporter."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
REVIEW_ROOT = HERE.parent
RELATIONSHIP_ROOT = REVIEW_ROOT.parent
V27_ROOT = RELATIONSHIP_ROOT / "v27"
for directory in (REVIEW_ROOT, V27_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import export_review as exporter  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    empty_evidence_payload,
)
import development_cases  # noqa: E402
from natural_execution import execute_captured_natural_case  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineFaithfulUtteranceReviewer,
    OfflineNaturalUtteranceGenerator,
)
import run_natural_development as runner  # noqa: E402


def _payload(freeze_sha: str) -> dict[str, object]:
    payload = empty_evidence_payload("a" * 32, freeze_sha)
    generator = OfflineNaturalUtteranceGenerator()
    reviewer = OfflineFaithfulUtteranceReviewer()
    for sequence, case in enumerate(
        development_cases.development_cases(), start=1
    ):
        _row, evidence = execute_captured_natural_case(
            case,
            generator,
            reviewer,
            sequence=sequence,
        )
        payload["cases"].append(evidence)
    return payload


class ReviewExportTests(unittest.TestCase):
    def test_export_requires_explicit_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "review.html"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.write_review_html(
                    output,
                    "<!doctype html>",
                    confirmation=None,
                )
            self.assertEqual(
                caught.exception.code,
                "EXPORT_CONFIRMATION_REQUIRED",
            )
            self.assertFalse(output.exists())

    def test_export_refuses_repository_output(self) -> None:
        output = REVIEW_ROOT / "must-not-exist.html"
        with self.assertRaises(exporter.ReviewExportError) as caught:
            exporter.write_review_html(
                output,
                "<!doctype html>",
                confirmation=exporter.EXPORT_CONFIRMATION,
            )
        self.assertEqual(
            caught.exception.code,
            "EXPORT_INSIDE_REPOSITORY",
        )
        self.assertFalse(output.exists())

    def test_export_round_trip_reads_vault_without_changing_it(self) -> None:
        record = runner.load_freeze(exporter.FREEZE_PATH)
        payload = _payload(record["freeze_sha256"])
        cipher = runner.ProcessLocalRehearsalCipher()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            vault_path = root / "wording-evidence-v1.dpapi"
            vault = EvidenceVault(vault_path, cipher=cipher)
            vault.save(payload)
            before = vault.sha256()
            output = root / "run-1-manual-review.html"
            result = exporter.export_review(
                vault_path,
                output,
                confirmation=exporter.EXPORT_CONFIRMATION,
                cipher=cipher,
            )
            text = output.read_text(encoding="utf-8")
            self.assertTrue(result["vault_unchanged"])
            self.assertEqual(result["records"], 8)
            self.assertEqual(result["accepted"], 8)
            self.assertEqual(result["rejected"], 0)
            self.assertEqual(vault.sha256(), before)
            self.assertEqual(
                result["sha256"],
                hashlib.sha256(output.read_bytes()).hexdigest(),
            )
            self.assertIn("v27 自然台词人工复核", text)
            self.assertIn("用户实际看到", text)
            self.assertIn("模拟内提议", text)
            self.assertIn("仅本次推演", text)
            self.assertIn("主机尾句", text)
            self.assertNotIn("__CONFIRMATION__", text)

    def test_html_escapes_model_text_and_keeps_script_contract(self) -> None:
        record = runner.load_freeze(exporter.FREEZE_PATH)
        payload = _payload(record["freeze_sha256"])
        payload["cases"][0]["candidate_text"] = (
            "<img src=x onerror=alert(1)>"
        )
        text = exporter.render_review_html(payload, record["cases"])
        self.assertIn(
            "&lt;img src=x onerror=alert(1)&gt;",
            text,
        )
        self.assertNotIn("<img src=x onerror=alert(1)>", text)
        self.assertIn("connect-src 'none'", text)
        self.assertIn(
            "relationship-fitting-room-v27-human-ratings-v1",
            text,
        )
        self.assertIn("meta_free: answer(\"meta_free\")", text)
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("fetch(", text)

    def test_frame_mismatch_and_output_overwrite_are_rejected(self) -> None:
        record = runner.load_freeze(exporter.FREEZE_PATH)
        payload = _payload(record["freeze_sha256"])
        tampered = deepcopy(payload)
        tampered["cases"][0]["frame_digest"] = "0" * 64
        with self.assertRaises(EvidenceVaultError) as caught:
            exporter.render_review_html(tampered, record["cases"])
        self.assertEqual(caught.exception.code, "EVIDENCE_FREEZE_MISMATCH")

        html_text = exporter.render_review_html(payload, record["cases"])
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "review.html"
            exporter.write_review_html(
                output,
                html_text,
                confirmation=exporter.EXPORT_CONFIRMATION,
            )
            original = output.read_bytes()
            with self.assertRaises(FileExistsError):
                exporter.write_review_html(
                    output,
                    html_text + "changed",
                    confirmation=exporter.EXPORT_CONFIRMATION,
                )
            self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
