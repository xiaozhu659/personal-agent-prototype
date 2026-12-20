"""Offline tests for the isolated v31 plaintext review exporter."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
REVIEW_ROOT = HERE.parent
RELATIONSHIP_ROOT = REVIEW_ROOT.parent
V31_ROOT = RELATIONSHIP_ROOT / "v31"
V24_ROOT = RELATIONSHIP_ROOT / "v24"
for directory in (REVIEW_ROOT, V31_ROOT, V24_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import export_review as exporter  # noqa: E402
from evidence_vault import EvidenceVault, EvidenceVaultError  # noqa: E402
import run_multitimed_development as v31_runner  # noqa: E402


class _ForbiddenCipher:
    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        raise AssertionError("confirmation and path gates must run before decrypt")

    def unprotect(self, protected: bytes, entropy: bytes) -> bytes:
        raise AssertionError("confirmation and path gates must run before decrypt")


def _capture(raw: str) -> dict[str, object]:
    encoded = raw.encode("utf-8")
    return {
        "raw": raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": False,
    }


class ReviewExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.record = v31_runner.load_freeze(exporter.FREEZE_PATH)
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        freeze_path = root / "freeze.json"
        v31_runner.write_new(freeze_path, cls.record)
        cls.cipher = v31_runner.ProcessLocalRehearsalCipher()
        cls.run_dir = root / "run"
        report = v31_runner.execute_live(
            cls.run_dir,
            authorization=v31_runner.AUTHORIZATION,
            credential_loader=lambda: v31_runner.OFFLINE_SYNTHETIC_KEY,
            generator_transport=v31_runner.ScriptedGeneratorTransport(),
            reviewer_transport=v31_runner.ScriptedReviewerTransport(),
            budget_reader=lambda _root: {"remaining_cny": "100.000000"},
            generation_ledger_path=root / "gen.json",
            reviewer_ledger_path=root / "rev.json",
            freeze_path=freeze_path,
            cipher=cls.cipher,
        )
        if (
            report["status"] != "completed"
            or report["accepted"] != 13
            or not report["trajectory_assembly_complete"]
        ):
            raise AssertionError("synthetic v31 evidence setup did not complete")
        cls.vault_paths = [
            cls.run_dir / name for name in v31_runner.EVIDENCE_FILE_NAMES
        ]
        cls.trajectories = v31_runner._build_trajectories()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    @classmethod
    def _load_payloads(cls) -> list[dict[str, object]]:
        return [
            EvidenceVault(path, cipher=cls.cipher).load()
            for path in cls.vault_paths
        ]

    @staticmethod
    def _vault_hashes(paths: list[Path]) -> dict[str, str]:
        return {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in paths
        }

    def test_export_requires_confirmation_before_reading_vault_or_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "review.html"
            missing_vault = root / "missing.dpapi"
            for confirmation in (
                None,
                "V31_EXPLICIT_PLAINTEXT_REVIEW_EXPORT_EXTRA",
                "V28_EXPLICIT_PLAINTEXT_REVIEW_EXPORT",
            ):
                with self.subTest(confirmation=confirmation):
                    with self.assertRaises(exporter.ReviewExportError) as caught:
                        exporter.export_review(
                            [missing_vault, missing_vault.with_name("second.dpapi")],
                            output,
                            confirmation=confirmation,
                            cipher=_ForbiddenCipher(),
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "EXPORT_CONFIRMATION_REQUIRED",
                    )
                    self.assertFalse(output.exists())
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

    def test_export_refuses_repository_output_and_invalid_suffix(self) -> None:
        repository_output = REVIEW_ROOT / "must-not-exist-v31-review.html"
        with self.assertRaises(exporter.ReviewExportError) as caught:
            exporter.write_review_html(
                repository_output,
                "<!doctype html>",
                confirmation=exporter.EXPORT_CONFIRMATION,
            )
        self.assertEqual(
            caught.exception.code,
            "EXPORT_INSIDE_REPOSITORY",
        )
        self.assertFalse(repository_output.exists())
        with tempfile.TemporaryDirectory() as temporary:
            invalid_suffix = Path(temporary) / "review.txt"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.write_review_html(
                    invalid_suffix,
                    "<!doctype html>",
                    confirmation=exporter.EXPORT_CONFIRMATION,
                )
            self.assertEqual(
                caught.exception.code,
                "EXPORT_SUFFIX_INVALID",
            )
            self.assertFalse(invalid_suffix.exists())

    def test_export_round_trip_reads_both_vaults_without_changing_them(self) -> None:
        before = self._vault_hashes(self.vault_paths)
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run-1-manual-review.html"
            result = exporter.export_review(
                self.vault_paths,
                output,
                confirmation=exporter.EXPORT_CONFIRMATION,
                cipher=self.cipher,
            )
            text = output.read_text(encoding="utf-8")
            self.assertTrue(result["vault_unchanged"])
            self.assertTrue(result["plaintext_exported"])
            self.assertEqual(result["real_model_calls"], 0)
            self.assertEqual(result["records"], 13)
            self.assertEqual(result["accepted"], 13)
            self.assertEqual(result["rejected"], 0)
            self.assertEqual(result["batches"], [8, 5])
            self.assertEqual(result["dialogue_positions_verified"], 27)
            self.assertEqual(result["vault_sha256_before"], before)
            self.assertEqual(result["vault_sha256_after"], before)
            self.assertEqual(
                result["sha256"],
                hashlib.sha256(output.read_bytes()).hexdigest(),
            )
            self.assertEqual(self._vault_hashes(self.vault_paths), before)
            for marker in (
                "v31 多轨迹气泡人工复核",
                "十三个真实气泡一览（对应 27 个对话位置）",
                "三条轨迹时间线对照（按模拟时间排列的人物气泡）",
                "出现位置（同一封存帧，共",
                "用户最终看到",
                "边界保留",
                "现实决定由本人确认",
                "主机尾句",
                "同 Flash 二次复核的逐原子理由（非独立裁判）",
                "行动者依据与私有理由",
                "封存台词帧（进入生成与复核的合同）",
                exporter.RATINGS_SCHEMA,
            ):
                self.assertIn(marker, text)
            self.assertNotIn("__CONFIRMATION__", text)

    def test_html_escapes_model_text_and_keeps_script_contract(self) -> None:
        payloads = self._load_payloads()
        evidence = payloads[0]["cases"][0]
        original_candidate = json.loads(evidence["generated"]["raw"])
        malicious = "<img src=x onerror=alert(1)>"
        candidate_raw = json.dumps(
            {
                "speaker_id": original_candidate["speaker_id"],
                "utterance_text": malicious,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        digest = exporter.timeline.canonical_sha256(
            {
                "schema": exporter.timeline.TIMELINE_SCHEMA,
                "frame_digest": evidence["frame_digest"],
                "speaker_id": original_candidate["speaker_id"],
                "utterance_text": malicious,
            }
        )
        review_raw = json.loads(evidence["reviewed"]["raw"])
        review_raw["candidate_digest"] = digest
        reviewed_raw = json.dumps(
            review_raw,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        evidence["candidate_text"] = malicious
        evidence["rendered_text"] = malicious
        evidence["candidate_digest"] = digest
        evidence["generated"] = _capture(candidate_raw)
        evidence["reviewed"] = _capture(reviewed_raw)
        text = exporter.render_review_html(
            payloads,
            self.record,
            trajectories=self.trajectories,
        )
        self.assertIn(
            "&lt;img src=x onerror=alert(1)&gt;",
            text,
        )
        self.assertNotIn(malicious, text)
        self.assertIn("connect-src 'none'", text)
        self.assertIn("img-src 'none'", text)
        self.assertIn(exporter.RATINGS_SCHEMA, text)
        self.assertIn('timeline_fit: answer("timeline_fit")', text)
        self.assertIn(
            "occurrence_count: Number(card.dataset.occurrenceCount)",
            text,
        )
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("fetch(", text)

    def test_batch_mismatch_and_output_overwrite_are_rejected(self) -> None:
        payloads = self._load_payloads()
        tampered = deepcopy(payloads)
        tampered[0]["cases"][0]["frame_digest"] = "0" * 64
        with self.assertRaises(EvidenceVaultError) as caught:
            exporter.render_review_html(
                tampered,
                self.record,
                trajectories=self.trajectories,
            )
        self.assertEqual(
            caught.exception.code,
            "EVIDENCE_FREEZE_MISMATCH",
        )
        html_text = exporter.render_review_html(
            payloads,
            self.record,
            trajectories=self.trajectories,
        )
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

    def test_wrong_vault_count_or_existing_output_fails_before_decrypt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "review.html"
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    [self.vault_paths[0]],
                    output,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=_ForbiddenCipher(),
                )
            self.assertEqual(caught.exception.code, "VAULT_COUNT_INVALID")
            self.assertFalse(output.exists())
            with self.assertRaises(exporter.ReviewExportError) as caught:
                exporter.export_review(
                    [
                        self.vault_paths[0],
                        self.vault_paths[0],
                    ],
                    output,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=_ForbiddenCipher(),
                )
            self.assertEqual(caught.exception.code, "VAULT_PATH_DUPLICATE")
            output.write_text("existing", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                exporter.export_review(
                    self.vault_paths,
                    output,
                    confirmation=exporter.EXPORT_CONFIRMATION,
                    cipher=_ForbiddenCipher(),
                )
            self.assertEqual(output.read_text(encoding="utf-8"), "existing")


if __name__ == "__main__":
    unittest.main()
