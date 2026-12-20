"""Offline tests for v24 encrypted wording evidence and human review export."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V24_ROOT = HERE.parent
V23_ROOT = V24_ROOT.parent / "v23"
V22_ROOT = V24_ROOT.parent / "v22"
for directory in (V22_ROOT, V23_ROOT, V24_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import audited_execution  # noqa: E402
import development_cases  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_SCHEMA,
    empty_evidence_payload,
)
from fidelity_contract import canonical_sha256, case_frame  # noqa: E402
import offline_fixture_ports  # noqa: E402
from review_export import (  # noqa: E402
    EXPORT_CONFIRMATION,
    ReviewExportError,
    write_review_html,
)
import run_evidence_development as runner  # noqa: E402
import fidelity_adapters as adapters  # noqa: E402


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY
SECRET_TEXT = "只有本次本机复核才能看到的测试措辞。"
SECRET_RAW = '{"claims":[{"text":"只有本次本机复核才能看到的测试措辞。"}]}'
SECRET_REVIEW = '{"verdict":"faithful","note":"本机复核私有说明"}'


def _capture(raw: str) -> dict[str, object]:
    encoded = raw.encode("utf-8")
    return {
        "raw": raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": False,
    }


def _accepted_payload(
    *,
    run_id: str,
    freeze_sha256: str,
    frame_digest: str,
    candidate_text: str = SECRET_TEXT,
    generated_raw: str = SECRET_RAW,
    reviewed_raw: str = SECRET_REVIEW,
) -> dict[str, object]:
    payload = empty_evidence_payload(run_id, freeze_sha256)
    payload["cases"].append(
        {
            "case_id": "V22F01",
            "sequence": 1,
            "accepted": True,
            "result_code": "",
            "verdict": "faithful",
            "generation_calls_delta": 1,
            "review_calls_delta": 1,
            "frame_digest": frame_digest,
            "candidate_digest": "c" * 64,
            "candidate_text": candidate_text,
            "rendered_text": candidate_text,
            "generated": _capture(generated_raw),
            "reviewed": _capture(reviewed_raw),
            "captured_at": "2026-12-19T00:00:00Z",
        }
    )
    payload["updated_at"] = "2026-12-19T00:00:00Z"
    return payload


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v24 transport failure")


class VaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cases = development_cases.development_cases()
        self.frame_digest = case_frame(self.cases[0])["frame_digest"]

    def test_vault_roundtrip_hides_plaintext_and_detects_tamper(self):
        payload = _accepted_payload(
            run_id="1" * 32,
            freeze_sha256="d" * 64,
            frame_digest=self.frame_digest,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "evidence.dpapi"
            cipher = runner.ProcessLocalRehearsalCipher()
            vault = EvidenceVault(path, cipher=cipher)
            vault.save(payload)
            raw_file = path.read_bytes()
            self.assertNotIn(SECRET_TEXT.encode("utf-8"), raw_file)
            self.assertNotIn(SECRET_RAW.encode("utf-8"), raw_file)
            self.assertEqual(vault.load(), payload)
            path.write_bytes(b"tampered")
            with self.assertRaises(EvidenceVaultError) as caught:
                vault.load()
            self.assertNotEqual(caught.exception.code, "")

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
    def test_real_dpapi_roundtrip_does_not_store_plaintext(self):
        payload = _accepted_payload(
            run_id="2" * 32,
            freeze_sha256="e" * 64,
            frame_digest=self.frame_digest,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "real-evidence.dpapi"
            vault = EvidenceVault(path)
            vault.save(payload)
            protected = path.read_bytes()
            self.assertNotIn(SECRET_TEXT.encode("utf-8"), protected)
            self.assertNotIn(b"faithful", protected)
            self.assertEqual(vault.load(), payload)

    def test_empty_payload_is_strict_and_schema_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            cipher = runner.ProcessLocalRehearsalCipher()
            vault = EvidenceVault(Path(temporary) / "evidence.dpapi", cipher=cipher)
            payload = empty_evidence_payload("3" * 32, "f" * 64)
            vault.save(payload)
            self.assertEqual(vault.load()["schema"], VAULT_SCHEMA)
            broken = deepcopy(payload)
            broken["model_policy"]["review_model_independence"] = True
            with self.assertRaises(EvidenceVaultError):
                vault.save(broken)


class ExecutionAndPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()

    def test_plan_is_same_flash_model_on_two_ports_and_bounded(self):
        plan = runner.development_plan(self.cases)
        self.assertEqual(plan["format"], runner.PLAN_FORMAT)
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertNotEqual(
            plan["generator"]["provider_id"],
            plan["reviewer"]["reviewer_id"],
        )
        self.assertEqual(plan["max_external_model_calls"], 16)
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "1.440330",
        )
        self.assertLessEqual(
            Decimal(plan["combined_conservative_reservation_cny"]),
            runner.MAX_RUN_CAP_CNY,
        )

    def test_captured_case_keeps_wording_only_in_evidence_object(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generator = adapters.DeepSeekParaphraseGeneratorClient(
                root / "gen.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=runner.v23_runner.ScriptedGeneratorTransport(),
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "rev.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=runner.v23_runner.ScriptedReviewerTransport(),
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            row, evidence = audited_execution.execute_captured_case(
                self.cases[0],
                generator,
                reviewer,
                sequence=1,
            )
        self.assertTrue(row["accepted"])
        self.assertTrue(row["evidence_candidate_raw_saved"])
        self.assertTrue(row["evidence_review_raw_saved"])
        self.assertNotIn("candidate_text", row)
        self.assertNotIn("rendered_text", row)
        expected_text = offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"]
        self.assertEqual(evidence["candidate_text"], expected_text)
        self.assertIsInstance(evidence["generated"]["raw"], str)
        self.assertIn(expected_text, evidence["generated"]["raw"])
        self.assertIsNotNone(evidence["reviewed"]["raw"])

    def test_freeze_is_tamper_evident_and_binds_v23_v2(self):
        record = runner.create_freeze()
        runner.verify_freeze(record)
        self.assertEqual(record["real_model_calls_executed"], 0)
        self.assertFalse(record["real_profile_or_key_access"])
        self.assertTrue(record["live_requires_separate_authorization"])
        self.assertEqual(record["evidence_vault_schema"], VAULT_SCHEMA)
        self.assertEqual(
            record["upstream_v23_freeze_file_sha256"],
            hashlib.sha256(runner.V23_FREEZE_PATH.read_bytes()).hexdigest(),
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "freeze.json"
            runner.write_new(path, record)
            with self.assertRaises(FileExistsError):
                runner.write_new(path, record)
        tampered = deepcopy(record)
        tampered["cases"][0]["decision"]["public_intent"] += "篡改"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")
        drifted = deepcopy(record)
        drifted["plan"]["generator"]["model_id"] = "wrong-model"
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first = cls.cases[0]

    def test_offline_runner_captures_eight_in_temporary_vault_without_leak(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v24 离线运输不得创建套接字"),
        ):
            report = runner.run_offline(self.cases)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 8)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 8)
        self.assertEqual(report["evidence"]["record_count"], 8)
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
        self.assertEqual(report["evidence"]["review_raw_captured"], 8)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertFalse(report["evidence"]["plaintext_exported"])
        self.assertEqual(
            report["evidence"]["cipher"],
            "process_local_rehearsal_not_cryptography",
        )
        self.assertFalse(report["public_report_contains_candidate_text"])
        serialized = json.dumps(report, ensure_ascii=False, sort_keys=True)
        self.assertNotIn(SYNTHETIC_KEY, serialized)
        self.assertNotIn("Authorization", serialized)
        self.assertNotIn(self.first["decision"]["public_intent"], serialized)
        reference = offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"]
        self.assertNotIn(reference, serialized)

    def test_live_gates_precede_directory_key_budget_and_freeze(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=None,
                    credential_loader=lambda: self.fail("不得读取 Key"),
                    budget_reader=lambda _root: self.fail("不得读取预算"),
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")
            self.assertFalse(run_dir.exists())
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                )
            self.assertEqual(
                caught.exception.code,
                "CREDENTIAL_SOURCE_REQUIRED",
            )
            self.assertFalse(run_dir.exists())

    def test_live_fake_transports_create_encrypted_vault_and_sanitized_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            cipher = runner.ProcessLocalRehearsalCipher()
            with patch.object(
                socket,
                "socket",
                side_effect=AssertionError("v24 假运输不得创建套接字"),
            ):
                report = runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=lambda: SYNTHETIC_KEY,
                    generator_transport=runner.v23_runner.ScriptedGeneratorTransport(),
                    reviewer_transport=runner.v23_runner.ScriptedReviewerTransport(),
                    budget_reader=lambda _root: {"remaining_cny": "100"},
                    generation_ledger_path=root / "gen.json",
                    reviewer_ledger_path=root / "rev.json",
                    freeze_path=freeze,
                    cipher=cipher,
                )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 8)
            self.assertEqual(report["external_model_calls_reported"], 16)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
            self.assertEqual(report["evidence"]["review_raw_captured"], 8)
            self.assertFalse(report["evidence"]["plaintext_exported"])
            self.assertEqual(report["evidence"]["cipher"], "injected_test_cipher")
            self.assertTrue(report["same_flash_model_two_call_review"])
            self.assertFalse(report["review_model_independence"])

            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_path = run_dir / "wording-evidence-v1.dpapi"
            vault_bytes = vault_path.read_bytes()
            reference = offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"]
            for forbidden in (
                SYNTHETIC_KEY,
                "Authorization",
                self.first["decision"]["public_intent"],
                reference,
            ):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            encrypted = EvidenceVault(vault_path, cipher=cipher).load()
            self.assertEqual(len(encrypted["cases"]), 8)
            self.assertTrue(
                all(
                    item["generated"]["raw"] is not None
                    and item["reviewed"]["raw"] is not None
                    for item in encrypted["cases"]
                )
            )
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=lambda: self.fail("目录存在不得读 Key"),
                    freeze_path=freeze,
                )

    def test_live_stops_after_uncertain_transport_without_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            failed_generation = FailingGeneratorTransport()
            review_http = runner.v23_runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["processed"], 1)
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_http.posts, 0)
            self.assertEqual(report["generator_transport_attempts"], 1)
            self.assertEqual(report.get("reviewer_transport_attempts", 0), 0)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 0)
            self.assertEqual(report["evidence"]["review_raw_captured"], 0)
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )


class ReviewExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()

    def _vault_with_malicious_text(
        self,
        path: Path,
        freeze_sha256: str,
        cipher: object,
    ) -> None:
        frame_digest = case_frame(self.cases[0])["frame_digest"]
        payload = _accepted_payload(
            run_id="4" * 32,
            freeze_sha256=freeze_sha256,
            frame_digest=frame_digest,
            candidate_text="<script>alert(1)</script> 正常措辞",
            generated_raw='{"raw":"</script><script>alert(\'raw\')</script>"}',
            reviewed_raw='{"verdict":"faithful","note":"<img src=x onerror=1>"}',
        )
        EvidenceVault(path, cipher=cipher).save(payload)

    def test_export_requires_explicit_confirmation_and_escapes_model_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            record = runner.create_freeze()
            runner.write_new(freeze, record)
            cipher = runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            self._vault_with_malicious_text(
                vault_path,
                record["freeze_sha256"],
                cipher,
            )
            output = root / "review.html"
            with self.assertRaises(ReviewExportError) as caught:
                runner.export_review(
                    vault_path,
                    output,
                    confirmation=None,
                    freeze_path=freeze,
                    cipher=cipher,
                )
            self.assertEqual(
                caught.exception.code,
                "EXPORT_CONFIRMATION_REQUIRED",
            )
            self.assertFalse(output.exists())
            with self.assertRaises(ReviewExportError) as caught:
                runner.export_review(
                    vault_path,
                    root / "review.txt",
                    confirmation=EXPORT_CONFIRMATION,
                    freeze_path=freeze,
                    cipher=cipher,
                )
            self.assertEqual(caught.exception.code, "EXPORT_SUFFIX_INVALID")
            result = runner.export_review(
                vault_path,
                output,
                confirmation=EXPORT_CONFIRMATION,
                freeze_path=freeze,
                cipher=cipher,
            )
            self.assertTrue(result["plaintext_exported"])
            self.assertEqual(result["records"], 1)
            html_text = output.read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_text)
            self.assertNotIn("<script>alert(1)</script>", html_text)
            self.assertNotIn(
                "</script><script>alert('raw')</script>",
                html_text,
            )
            self.assertNotIn("<img src=x onerror=1>", html_text)
            self.assertIn("Content-Security-Policy", html_text)
            self.assertIn("connect-src 'none'", html_text)
            self.assertIn("下载评分 JSON", html_text)
            self.assertIn("data-run-id", html_text)
            self.assertIn("含义是否保留", html_text)
            self.assertIn("措辞是否自然", html_text)
            with self.assertRaises(FileExistsError):
                runner.export_review(
                    vault_path,
                    output,
                    confirmation=EXPORT_CONFIRMATION,
                    freeze_path=freeze,
                    cipher=cipher,
                )

    def test_export_rejects_vault_from_a_different_freeze(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            record = runner.create_freeze()
            runner.write_new(freeze, record)
            cipher = runner.ProcessLocalRehearsalCipher()
            vault_path = root / "evidence.dpapi"
            self._vault_with_malicious_text(vault_path, "e" * 64, cipher)
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.export_review(
                    vault_path,
                    root / "review.html",
                    confirmation=EXPORT_CONFIRMATION,
                    freeze_path=freeze,
                    cipher=cipher,
                )
            self.assertEqual(
                caught.exception.code,
                "EVIDENCE_FREEZE_MISMATCH",
            )

    def test_writer_requires_html_suffix_even_without_runner(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ReviewExportError) as caught:
                write_review_html(
                    Path(temporary) / "x.json",
                    "<html></html>",
                    confirmation=EXPORT_CONFIRMATION,
                )
            self.assertEqual(caught.exception.code, "EXPORT_SUFFIX_INVALID")


if __name__ == "__main__":
    unittest.main()
