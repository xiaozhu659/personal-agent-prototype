"""Offline and fake-transport tests for the one-attempt v39 smoke layer."""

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
V39_ROOT = HERE.parent
if str(V39_ROOT) not in sys.path:
    sys.path.insert(0, str(V39_ROOT))

import run_decision_smoke as runner  # noqa: E402
from offline_ports import OfflineDecisionGenerator  # noqa: E402


SYNTHETIC_KEY = "sk-v39-offline-fixture-00000001"


class LowercaseReasonGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        envelope = json.loads(body.decode("utf-8"))
        request = json.loads(envelope["messages"][1]["content"])
        candidate = json.loads(OfflineDecisionGenerator().generate(request))
        candidate["reason_code"] = "need_other_boundary_before_proposal"
        content = json.dumps(
            candidate,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        response = {
            "model": runner.v38_adapters.GENERATOR_MODEL_ID,
            "choices": [{
                "message": {"content": content},
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
            },
        }
        return json.dumps(response).encode("utf-8")


class SmokeV39Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def _write_freeze(self, root: Path) -> Path:
        path = root / "freeze-v1.json"
        runner.v38_runner.write_new(path, self.freeze)
        return path

    def test_plan_is_exactly_one_action_attempt_and_at_most_two_calls(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(self.freeze["authorization_marker"], runner.AUTHORIZATION)
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)
        self.assertEqual(plan["case_count"], 1)
        self.assertEqual(plan["case_id"], "V38D01")
        self.assertEqual(plan["smoke_limits"], {
            "max_rounds": 1,
            "max_decisions": 1,
        })
        self.assertEqual(plan["planned_max_decisions"], 1)
        self.assertEqual(plan["planned_max_generator_calls"], 1)
        self.assertEqual(plan["planned_max_reviewer_calls"], 1)
        self.assertEqual(plan["max_external_model_calls"], 2)
        self.assertEqual(plan["generator"]["max_calls"], 1)
        self.assertEqual(plan["reviewer"]["max_calls"], 1)
        self.assertEqual(
            plan["generator"]["conservative_reservation_cny"],
            "0.284088",
        )
        self.assertEqual(
            plan["reviewer"]["conservative_reservation_cny"],
            "0.329184",
        )
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "0.613272",
        )
        self.assertTrue(
            plan["reviewer"]["only_called_after_candidate_parse"]
        )
        self.assertFalse(plan["boundary"]["full_case_completion_claimed"])

    def test_offline_smoke_disables_sockets_and_stops_after_one_decision(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v39 offline smoke must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(self.freeze)
        self.assertEqual(report["status"], "accepted")
        self.assertTrue(report["offline"])
        self.assertEqual(report["decision_attempts"], 1)
        self.assertEqual(report["generator_attempts"], 1)
        self.assertEqual(report["reviewer_attempts"], 1)
        self.assertEqual(report["host_validated_action"], "ask")
        self.assertEqual(report["engine_completed_decisions"], 1)
        self.assertEqual(report["stop_reason"], "decision_budget_reached")
        self.assertEqual(
            report["underlying_external_model_calls_reported"],
            0,
        )
        self.assertEqual(report["evidence"]["batch_count"], 1)
        self.assertEqual(report["evidence"]["record_count"], 1)
        self.assertEqual(report["evidence"]["generated_raw_captured"], 1)
        self.assertEqual(report["evidence"]["reviewed_raw_captured"], 1)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertFalse(
            report["public_report_contains_candidate_text_or_raw_review"]
        )
        self.assertTrue(
            report["automatic_scripted_acceptance_is_not_semantic_quality"]
        )
        self.assertFalse(report["full_case_completion_claimed"])

    def test_wrong_authorization_or_missing_credential_stops_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0, "budget": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            def read_budget(_root):
                calls["budget"] += 1
                return {"remaining_cny": "100"}

            for authorization in (
                None,
                runner.v38_adapters.AUTHORIZATION,
                runner.AUTHORIZATION + "_EXTRA",
            ):
                with self.subTest(authorization=authorization):
                    run_dir = root / "wrong-auth"
                    with self.assertRaises(runner.SmokeError) as caught:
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

            run_dir = root / "no-credential"
            with self.assertRaises(runner.SmokeError) as caught:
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

    def test_existing_dir_ledger_short_budget_or_repo_dir_stops_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            existing = root / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    existing,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )
            self.assertEqual(calls["key"], 0)

            budgets = root / "budgets"
            budgets.mkdir()
            generation = budgets / "gen.json"
            reviewer = budgets / "rev.json"
            generation.write_text("{}", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    root / "ledger-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation,
                    reviewer_ledger_path=reviewer,
                )
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "ledger-run").exists())

            generation.unlink()
            with self.assertRaises(runner.SmokeError) as caught:
                runner.execute_live(
                    root / "short-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation,
                    reviewer_ledger_path=reviewer,
                    budget_reader=lambda _root: {
                        "remaining_cny": "0.613271"
                    },
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "short-run").exists())

            with self.assertRaises(runner.SmokeError) as caught:
                runner.execute_live(
                    runner.PROJECT / "forbidden-run-dir",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )
            self.assertEqual(caught.exception.code, "RUN_DIRECTORY_INVALID")
            self.assertEqual(calls["key"], 0)

    def test_fake_transport_live_calls_one_generator_and_one_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            cipher = runner.v38_runner.ProcessLocalRehearsalCipher()
            generator_transport = runner.v38_runner.ScriptedGeneratorTransport()
            reviewer_transport = runner.v38_runner.ScriptedReviewerTransport()
            run_dir = root / "run"
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=cipher,
            )
            self.assertEqual(report["status"], "accepted")
            self.assertEqual(report["fatal_code"], "")
            self.assertEqual(report["decision_attempts"], 1)
            self.assertEqual(report["generator_attempts"], 1)
            self.assertEqual(report["reviewer_attempts"], 1)
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                2,
            )
            self.assertEqual(generator_transport.posts, 1)
            self.assertEqual(reviewer_transport.posts, 1)
            self.assertEqual(report["host_validated_action"], "ask")
            self.assertEqual(report["stop_reason"], "decision_budget_reached")
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["generator_ledger"]["status"],
                "ready",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "ready",
            )
            self.assertFalse(
                report["public_report_contains_candidate_text_or_raw_review"]
            )
            self.assertTrue((run_dir / "live-report-v1.json").is_file())
            self.assertTrue(
                (run_dir / "decision-evidence-batch-01.dpapi").is_file()
            )
            self.assertTrue(report["same_flash_model_two_call_review"])

    def test_lowercase_candidate_stops_after_generation_without_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            generator_transport = LowercaseReasonGeneratorTransport()
            reviewer_transport = runner.v38_runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                root / "run",
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=runner.v38_runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(
                report["fatal_code"],
                "DECISION_REASON_CODE_INVALID",
            )
            self.assertEqual(generator_transport.posts, 1)
            self.assertEqual(reviewer_transport.posts, 0)
            self.assertEqual(report["generator_attempts"], 1)
            self.assertEqual(report["reviewer_attempts"], 0)
            self.assertEqual(report["decision_attempts"], 1)
            self.assertEqual(report["accepted_by_model_review"], 0)
            self.assertEqual(
                report["credential_sources"]["reviewer"],
                "not_loaded",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertEqual(
                report["evidence"]["generated_raw_captured"],
                1,
            )
            self.assertEqual(
                report["evidence"]["reviewed_raw_captured"],
                0,
            )
            self.assertTrue(report["evidence"]["reloaded_verified"])

    def test_freeze_detects_tamper_and_plan_drift(self) -> None:
        tampered = deepcopy(self.freeze)
        tampered["plan"]["case_count"] = 6
        with self.assertRaises(runner.SmokeError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

        drifted = deepcopy(self.freeze)
        drifted["plan"]["case_count"] = 6
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = runner.canonical_sha256(body)
        with self.assertRaises(runner.SmokeError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_previous_version_artifacts_remain_unchanged(self) -> None:
        relationship = V39_ROOT.parent
        expected = {
            relationship / "v38" / "artifacts" / "development-freeze-v1.json":
                "7ac9a198dd93a3f98e8814f6a7c7bea548ebbfcc25b2c2629e730e5b633a9b0c",
            relationship / "v38" / "artifacts" /
            "offline-development-rehearsal-v1.json":
                "f3497641ea32ec8fc14636c9feb85c125e40650f5107a02b826069dd3b8b03cc",
            relationship / "v37" / "artifacts" / "development-freeze-v1.json":
                "44b3c49d2fff74838d6dc468398063684c7d5c36a6cc504fc721887540061fad",
            relationship / "v37" / "artifacts" /
            "offline-development-rehearsal-v1.json":
                "f271865170f3ad7d526c53f9882e33e57edaed6abffe79bac9d78a16340b3239",
        }
        for path, digest in expected.items():
            with self.subTest(path=path.name):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    digest,
                )


if __name__ == "__main__":
    unittest.main()
