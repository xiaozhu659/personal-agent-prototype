"""Fake-transport and gate tests for the v35 Flash expression runner."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V35_ROOT = HERE.parent
if str(V35_ROOT) not in sys.path:
    sys.path.insert(0, str(V35_ROOT))

import natural_adapters  # noqa: E402
import run_expression_development as runner  # noqa: E402
from expression_contract import (  # noqa: E402
    canonical_sha256,
    generation_request,
)
from evidence_vault import EvidenceVault  # noqa: E402


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v35 transport failure")


class InvalidGeneratorEnvelopeTransport:
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        response = {
            "model": natural_adapters.GENERATOR_MODEL_ID,
            "choices": [{
                "message": {"content": "{}"},
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
            },
        }
        if self.kind == "malformed_usage":
            response["usage"]["prompt_tokens"] = "not-an-integer"
        elif self.kind == "wrong_model":
            response["model"] = "not-deepseek-flash"
        else:
            raise AssertionError("unknown invalid envelope fixture")
        return json.dumps(response).encode("utf-8")


class FlashExpressionDevelopmentV35Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def _write_freeze(self, root: Path) -> Path:
        path = root / "freeze-v2.json"
        runner.write_new(path, self.freeze)
        return path

    def test_plan_has_eighteen_cases_exact_budget_and_flash_only_ports(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(plan["case_count"], 18)
        self.assertEqual(len(plan["cases"]), 18)
        self.assertEqual(plan["max_external_model_calls"], 36)
        self.assertEqual(plan["generator"]["max_calls"], 18)
        self.assertEqual(plan["reviewer"]["max_calls"], 18)
        self.assertEqual(
            plan["generator"]["provider_id"],
            "v35-decision-expression-deepseek-flash-generator",
        )
        self.assertEqual(
            plan["reviewer"]["reviewer_id"],
            "v35-decision-expression-deepseek-flash-reviewer",
        )
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertEqual(
            plan["generator"]["conservative_reservation_cny"],
            "0.568152",
        )
        self.assertEqual(
            plan["reviewer"]["conservative_reservation_cny"],
            "2.276784",
        )
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "2.844936",
        )
        self.assertEqual(plan["combined_run_cap_cny"], "3.00")
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)
        self.assertFalse(self.freeze["real_profile_or_key_access"])
        self.assertTrue(self.freeze["live_requires_separate_authorization"])
        self.assertEqual(
            self.freeze["authorization_marker"],
            "V35_CONTROLLED_DECISION_EXPRESSION",
        )
        boundary = self.freeze["plan"]["boundary"]
        self.assertTrue(boundary["same_flash_model_two_call_review"])
        self.assertFalse(boundary["review_model_independence"])
        self.assertFalse(boundary["model_text_used_to_choose_labels"])
        self.assertFalse(boundary["host_suffix_appended"])

    def test_wire_generation_request_keeps_private_structure_out(self) -> None:
        for case in self.freeze["cases"]:
            body = natural_adapters.generator_request_body(
                generation_request(case)
            )
            envelope = json.loads(body.decode("utf-8"))
            self.assertEqual(
                envelope["model"],
                natural_adapters.GENERATOR_MODEL_ID,
            )
            request = json.loads(envelope["messages"][1]["content"])
            serialized = json.dumps(request, ensure_ascii=False)
            for forbidden in (
                '"basis"',
                '"conditions"',
                '"scope"',
                '"labels"',
                '"boundary"',
                '"blocked_effect"',
                '"reason_code"',
                '"source_decision_digest"',
            ):
                self.assertNotIn(forbidden, serialized)
            self.assertEqual(
                request["output_contract"]["top_level_keys"],
                ["speaker_id", "utterance_text"],
            )
            self.assertTrue(
                request["output_contract"][
                    "do_not_verbalize_host_labels_or_conditions"
                ]
            )
            self.assertEqual(
                request["task"],
                "natural_utterance_for_fixed_decision_only",
            )

    def test_freeze_rebuilds_and_detects_tamper_source_drift_and_old_v1(self) -> None:
        rebuilt = runner.create_freeze()
        self.assertEqual(
            rebuilt["freeze_sha256"],
            self.freeze["freeze_sha256"],
        )
        self.assertEqual(
            runner.verify_freeze(self.freeze),
            self.freeze["cases"],
        )
        tampered = deepcopy(self.freeze)
        tampered["cases"][0]["utterance_atoms"][0]["meaning"] = "篡改"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

        drifted = deepcopy(self.freeze)
        first_source = next(iter(drifted["source_hashes"]))
        drifted["source_hashes"][first_source] = "0" * 64
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.load_freeze(
                V35_ROOT / "artifacts" / "development-freeze-v1.json"
            )
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_offline_rehearsal_uses_no_socket_and_reloads_three_batches(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v35 offline rehearsal must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(self.freeze)
        self.assertTrue(report["offline"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["fatal_code"], "")
        self.assertEqual(report["accepted"], 18)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["processed"], 18)
        self.assertEqual(report["total"], 18)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 18)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 18)
        self.assertEqual(report["scripted_external_model_calls_reported"], 36)
        self.assertEqual(report["generator_ledger"]["status"], "ready")
        self.assertEqual(report["reviewer_ledger"]["status"], "ready")
        self.assertEqual(report["evidence"]["batch_count"], 3)
        self.assertEqual(report["evidence"]["record_count"], 18)
        self.assertEqual(
            [item["record_count"] for item in report["evidence"]["batches"]],
            [8, 8, 2],
        )
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 18)
        self.assertEqual(report["evidence"]["review_raw_captured"], 18)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertTrue(
            report["evidence_vaults_are_temporary_and_deleted"]
        )
        self.assertFalse(report["public_report_contains_candidate_text"])
        encoded = json.dumps(report, ensure_ascii=False)
        self.assertNotIn(SYNTHETIC_KEY, encoded)
        self.assertNotIn("Authorization", encoded)
        for case in self.freeze["cases"]:
            for atom in case["utterance_atoms"]:
                self.assertNotIn(atom["meaning"], encoded)
        for row in report["rows"]:
            self.assertTrue(row["accepted"])
            self.assertEqual(row["mode"], "dialogue")
            self.assertFalse(row["host_suffix_appended"])
            self.assertFalse(row["model_text_used_to_choose_labels"])
            self.assertTrue(row["same_model_two_call_review"])
            self.assertFalse(row["review_model_independence"])
            self.assertEqual(row["generation_calls_delta"], 1)
            self.assertEqual(row["review_calls_delta"], 1)
            self.assertEqual(row["external_model_calls_delta"], 2)
            self.assertNotIn("bubble_text", row)
            self.assertNotIn("utterance_text", row)

    def test_clients_are_default_closed_with_independent_flash_port_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = self.freeze["plan"]
            calls = {"credential": 0}

            def load_key():
                calls["credential"] += 1
                return SYNTHETIC_KEY

            generator = (
                natural_adapters.DeepSeekDecisionExpressionGeneratorClient(
                    root / "gen.json",
                    authorization=None,
                    max_calls=18,
                    run_cap=Decimal(
                        plan["generator"]["run_cap_cny"]
                    ),
                    credential_loader=load_key,
                )
            )
            reviewer = (
                natural_adapters.DeepSeekDecisionExpressionReviewerClient(
                    root / "rev.json",
                    authorization=None,
                    max_calls=18,
                    run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
                    credential_loader=load_key,
                )
            )
            self.assertNotEqual(generator.provider_id, reviewer.reviewer_id)
            self.assertEqual(generator.model_id, "deepseek-flash")
            self.assertEqual(reviewer.model_id, "deepseek-flash")
            self.assertFalse(generator.live_enabled)
            self.assertFalse(reviewer.live_enabled)
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                generator.generate(generation_request(self.freeze["cases"][0]))
            self.assertEqual(
                caught.exception.code,
                "LIVE_AUTHORIZATION_REQUIRED",
            )
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                reviewer.review({})
            self.assertEqual(
                caught.exception.code,
                "LIVE_AUTHORIZATION_REQUIRED",
            )
            self.assertEqual(calls["credential"], 0)
            self.assertEqual(generator.external_model_calls, 0)
            self.assertEqual(reviewer.external_model_calls, 0)
            self.assertEqual(generator.ledger.summary()["status"], "not_created")
            self.assertEqual(reviewer.ledger.summary()["status"], "not_created")
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                natural_adapters.DeepSeekDecisionExpressionGeneratorClient(
                    root / "bad.json",
                    authorization="V28_CONTROLLED_TIMELINE_UTTERANCE",
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_INVALID")

    def test_live_rejects_wrong_authorization_before_key_freeze_or_run_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            run_dir = root / "run"
            calls = {"key": 0, "budget": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            def read_budget(_root):
                calls["budget"] += 1
                return {"remaining_cny": "100"}

            for authorization in (
                None,
                "V28_CONTROLLED_TIMELINE_UTTERANCE",
                "V35_CONTROLLED_DECISION_EXPRESSION_EXTRA",
            ):
                with self.subTest(authorization=authorization):
                    with self.assertRaises(runner.DevelopmentError) as caught:
                        runner.execute_live(
                            run_dir,
                            authorization=authorization,
                            credential_loader=load_key,
                            budget_reader=read_budget,
                            freeze_path=freeze,
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "AUTHORIZATION_REQUIRED",
                    )
                    self.assertFalse(run_dir.exists())
                    self.assertEqual(calls["key"], 0)
                    self.assertEqual(calls["budget"], 0)
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    freeze_path=freeze,
                )
            self.assertEqual(
                caught.exception.code,
                "CREDENTIAL_SOURCE_REQUIRED",
            )
            self.assertFalse(run_dir.exists())
            self.assertEqual(calls["key"], 0)

    def test_existing_directory_ledger_or_short_budget_stops_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            existing_run = root / "existing-run"
            existing_run.mkdir()
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    existing_run,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )
            self.assertEqual(calls["key"], 0)

            generation_ledger = root / "budgets" / "gen.json"
            reviewer_ledger = generation_ledger.with_name("rev.json")
            generation_ledger.parent.mkdir()
            generation_ledger.write_text("{}", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    root / "ledger-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation_ledger,
                    reviewer_ledger_path=reviewer_ledger,
                )
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "ledger-run").exists())

            generation_ledger.unlink()
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    root / "short-budget-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation_ledger,
                    reviewer_ledger_path=reviewer_ledger,
                    budget_reader=lambda _root: {"remaining_cny": "2.844935"},
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "short-budget-run").exists())

    def test_fake_transport_live_captures_three_batches_without_public_plaintext(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = self._write_freeze(root)
            cipher = runner.ProcessLocalRehearsalCipher()
            generation_transport = runner.ScriptedGeneratorTransport()
            reviewer_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generation_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {
                    "remaining_cny": "100.000000"
                },
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=cipher,
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["fatal_code"], "")
            self.assertEqual(report["accepted"], 18)
            self.assertEqual(report["rejected"], 0)
            self.assertTrue(report["expression_complete"])
            self.assertEqual(report["external_model_calls_reported"], 36)
            self.assertEqual(generation_transport.posts, 18)
            self.assertEqual(reviewer_transport.posts, 18)
            self.assertEqual(report["evidence"]["batch_count"], 3)
            self.assertEqual(
                [
                    item["record_count"]
                    for item in report["evidence"]["batches"]
                ],
                [8, 8, 2],
            )
            self.assertEqual(
                report["evidence"]["candidate_raw_captured"],
                18,
            )
            self.assertEqual(report["evidence"]["review_raw_captured"], 18)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["credential_sources"],
                {
                    "generator": "injected_loader",
                    "reviewer": "injected_loader",
                },
            )
            self.assertEqual(report["generator_ledger"]["status"], "ready")
            self.assertEqual(report["reviewer_ledger"]["status"], "ready")
            self.assertFalse(report["real_profile_access"])
            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_bytes = b"".join(
                (run_dir / name).read_bytes()
                for name in runner.EVIDENCE_FILE_NAMES
            )
            for forbidden in (SYNTHETIC_KEY, "Authorization"):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            for case in self.freeze["cases"]:
                for atom in case["utterance_atoms"]:
                    self.assertNotIn(atom["meaning"], report_text)
                    self.assertNotIn(
                        atom["meaning"].encode("utf-8"),
                        vault_bytes,
                    )
            reloaded_cases = [
                case
                for name in runner.EVIDENCE_FILE_NAMES
                for case in EvidenceVault(
                    run_dir / name,
                    cipher=cipher,
                ).load()["cases"]
            ]
            self.assertEqual(len(reloaded_cases), 18)
            self.assertEqual(
                [case["sequence"] for case in reloaded_cases],
                [
                    (index - 1) % runner.EVIDENCE_BATCH_SIZE + 1
                    for index in range(1, 19)
                ],
            )
            self.assertTrue(all(
                case["generated"]["raw"] is not None
                and case["reviewed"]["raw"] is not None
                for case in reloaded_cases
            ))
            for row in report["rows"]:
                self.assertTrue(row["accepted"])
                self.assertFalse(row["host_suffix_appended"])
                self.assertFalse(row["model_text_used_to_choose_labels"])
                self.assertTrue(row["same_model_two_call_review"])
                self.assertFalse(row["review_model_independence"])
                self.assertNotIn("bubble_text", row)
                self.assertNotIn("utterance_text", row)

    def test_uncertain_transport_stops_after_one_attempt_without_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = self._write_freeze(root)
            failed_generation = FailingGeneratorTransport()
            review_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["processed"], 1)
            self.assertFalse(report["expression_complete"])
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_transport.posts, 0)
            self.assertEqual(report["external_model_calls_reported"], 1)
            self.assertEqual(
                report["rows"][0]["external_model_calls_delta"],
                1,
            )
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )

    def test_malformed_usage_and_wrong_model_fail_closed_without_reviewer(self) -> None:
        cases = (
            (
                "malformed_usage",
                "RESPONSE_UNVERIFIED",
                "pending_reconciliation",
            ),
            ("wrong_model", "MODEL_USAGE_UNVERIFIED", "blocked"),
        )
        for index, (kind, expected_code, ledger_status) in enumerate(cases):
            with self.subTest(kind=kind):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    run_dir = root / f"run-{index}"
                    freeze = self._write_freeze(root)
                    bad_generation = InvalidGeneratorEnvelopeTransport(kind)
                    review_transport = runner.ScriptedReviewerTransport()
                    report = runner.execute_live(
                        run_dir,
                        authorization=runner.AUTHORIZATION,
                        credential_loader=lambda: SYNTHETIC_KEY,
                        generator_transport=bad_generation,
                        reviewer_transport=review_transport,
                        budget_reader=lambda _root: {
                            "remaining_cny": "100"
                        },
                        generation_ledger_path=root / "gen.json",
                        reviewer_ledger_path=root / "rev.json",
                        freeze_path=freeze,
                        cipher=runner.ProcessLocalRehearsalCipher(),
                    )
                    self.assertEqual(report["status"], "stopped")
                    self.assertEqual(report["fatal_code"], expected_code)
                    self.assertEqual(report["processed"], 1)
                    self.assertFalse(report["expression_complete"])
                    self.assertEqual(bad_generation.posts, 1)
                    self.assertEqual(review_transport.posts, 0)
                    self.assertEqual(
                        report["generator_ledger"]["status"],
                        ledger_status,
                    )
                    self.assertEqual(
                        report["reviewer_ledger"]["status"],
                        "not_created",
                    )

    def test_previous_v35_artifacts_remain_unchanged(self) -> None:
        expected = {
            "development-run-v35.json": (
                "1eb6209867d3dd4476b835039cf943a8e4701dedc442349c8bb29afafa8cb1a5"
            ),
            "demo-summary-v35.json": (
                "0ec360187fd2fc9c3dbd96883a58779ce3d69b065dd980579e56d53124775cc1"
            ),
            "development-freeze-v1.json": (
                "a93de5211bbd4a70d6d6539b0d241dd710e77924f99e47807332fb7308bf8cd6"
            ),
        }
        for name, digest in expected.items():
            with self.subTest(name=name):
                self.assertEqual(
                    hashlib.sha256(
                        (V35_ROOT / "artifacts" / name).read_bytes()
                    ).hexdigest(),
                    digest,
                )


if __name__ == "__main__":
    unittest.main()
