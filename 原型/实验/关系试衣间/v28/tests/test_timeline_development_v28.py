"""Offline and fake-transport tests for the v28 development runner."""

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
V28_ROOT = HERE.parent
for directory in (V28_ROOT,):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import run_timeline_development as runner  # noqa: E402


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v28 transport failure")


class TimelineDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def test_plan_freezes_seven_bubbles_and_exact_conservative_budget(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(plan["source_action_count"], 20)
        self.assertEqual(plan["source_by_mode"], {"dialogue": 7, "host_record": 13})
        self.assertEqual(len(plan["actions"]), 7)
        self.assertEqual(plan["max_external_model_calls"], 14)
        self.assertEqual(plan["generator"]["conservative_reservation_cny"], "0.213444")
        self.assertEqual(plan["reviewer"]["conservative_reservation_cny"], "0.886242")
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "1.099686",
        )
        self.assertEqual(
            max(row["generation_request_bytes"] for row in plan["actions"]),
            2327,
        )
        self.assertEqual(
            max(
                row["reviewer_upper_bound_request_bytes"]
                for row in plan["actions"]
            ),
            4762,
        )
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)
        self.assertTrue(self.freeze["live_requires_separate_authorization"])

    def test_freeze_rebuilds_and_detects_input_or_source_drift(self) -> None:
        rebuilt = runner.create_freeze()
        self.assertEqual(rebuilt["source_trace_sha256"], self.freeze["source_trace_sha256"])
        self.assertEqual(
            runner.verify_freeze(self.freeze),
            self.freeze["dialogue_actions"],
        )

        tampered_input = deepcopy(self.freeze)
        tampered_input["dialogue_actions"][0]["structured_action"]["resource"] = (
            "tampered"
        )
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered_input)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

        drifted_source = deepcopy(self.freeze)
        first_source = next(iter(drifted_source["source_hashes"]))
        drifted_source["source_hashes"][first_source] = "0" * 64
        body = {
            key: value
            for key, value in drifted_source.items()
            if key != "freeze_sha256"
        }
        drifted_source["freeze_sha256"] = runner.timeline.canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted_source)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_host_records_are_in_inventory_but_not_generation_inputs(self) -> None:
        dialogue_ids = {
            action["id"] for action in self.freeze["dialogue_actions"]
        }
        host_ids = set(self.freeze["host_record_action_ids"])
        inventory = self.freeze["plan"]["action_inventory"]
        self.assertEqual(len(dialogue_ids), 7)
        self.assertEqual(len(host_ids), 13)
        self.assertTrue(dialogue_ids.isdisjoint(host_ids))
        self.assertEqual(
            {row["action_id"] for row in inventory if row["mode"] == "dialogue"},
            dialogue_ids,
        )
        self.assertEqual(
            {
                row["action_id"]
                for row in inventory
                if row["mode"] == "host_record"
            },
            host_ids,
        )
        self.assertEqual(
            {row["action_id"] for row in self.freeze["plan"]["actions"]},
            dialogue_ids,
        )

    def test_offline_rehearsal_runs_seven_pairs_without_sockets(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v28 offline rehearsal must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(self.freeze)
        self.assertTrue(report["offline"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 7)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 7)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 7)
        self.assertEqual(report["scripted_external_model_calls_reported"], 14)
        self.assertEqual(report["host_records_not_executed"], 13)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 7)
        self.assertEqual(report["evidence"]["review_raw_captured"], 7)
        self.assertFalse(report["evidence"]["host_suffix_appended"])
        self.assertFalse(report["public_report_contains_candidate_text"])
        self.assertEqual(report["generator_ledger"]["status"], "ready")
        self.assertEqual(report["reviewer_ledger"]["status"], "ready")
        encoded = json.dumps(report, ensure_ascii=False)
        self.assertNotIn(SYNTHETIC_KEY, encoded)
        self.assertNotIn("Authorization", encoded)
        for action in self.freeze["dialogue_actions"]:
            meaning = runner.timeline.utterance_atoms(action)[0]["meaning"]
            self.assertNotIn(meaning, encoded)

    def test_live_gate_rejects_missing_or_old_authorization_before_key_or_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            runner.write_new(freeze, self.freeze)
            run_dir = root / "run"
            calls = {"key": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            for authorization in (
                None,
                "V27_CONTROLLED_NATURAL_UTTERANCE",
            ):
                with self.subTest(authorization=authorization):
                    with self.assertRaises(runner.DevelopmentError) as caught:
                        runner.execute_live(
                            run_dir,
                            authorization=authorization,
                            credential_loader=load_key,
                            freeze_path=freeze,
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "AUTHORIZATION_REQUIRED",
                    )
                    self.assertFalse(run_dir.exists())
                    self.assertEqual(calls["key"], 0)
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

    def test_existing_dir_ledger_or_short_budget_fails_before_key_or_run(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            runner.write_new(freeze, self.freeze)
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
                    budget_reader=lambda _root: {"remaining_cny": "1.00"},
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "short-budget-run").exists())

    def test_fake_transport_live_completes_and_keeps_text_out_of_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, self.freeze)
            generation_transport = runner.ScriptedGeneratorTransport()
            reviewer_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generation_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100.000000"},
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 7)
            self.assertTrue(report["timeline_complete"])
            self.assertEqual(report["external_model_calls_reported"], 14)
            self.assertEqual(generation_transport.posts, 7)
            self.assertEqual(reviewer_transport.posts, 7)
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 7)
            self.assertEqual(report["evidence"]["review_raw_captured"], 7)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["credential_sources"],
                {
                    "generator": "injected_loader",
                    "reviewer": "injected_loader",
                },
            )
            self.assertFalse(report["real_profile_access"])
            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_bytes = (run_dir / "wording-evidence-v1.dpapi").read_bytes()
            for forbidden in (SYNTHETIC_KEY, "Authorization"):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            for action in self.freeze["dialogue_actions"]:
                meaning = runner.timeline.utterance_atoms(action)[0]["meaning"]
                self.assertNotIn(meaning, report_text)
                self.assertNotIn(meaning.encode("utf-8"), vault_bytes)
            for row in report["rows"]:
                self.assertTrue(row["accepted"])
                self.assertEqual(row["mode"], "dialogue")
                self.assertFalse(row["host_suffix_appended"])
                self.assertTrue(row["same_model_two_call_review"])
                self.assertFalse(row["review_model_independence"])
                self.assertIn("label_codes", row)
                self.assertNotIn("text", row)

    def test_uncertain_transport_stops_after_one_attempt_without_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, self.freeze)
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
            self.assertFalse(report["timeline_complete"])
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_transport.posts, 0)
            self.assertEqual(report["external_model_calls_reported"], 1)
            self.assertEqual(report["rows"][0]["external_model_calls_delta"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )

    def test_existing_v28_offline_artifact_keeps_recorded_hash(self) -> None:
        artifact = (
            V28_ROOT / "artifacts" / "offline-timeline-rehearsal-v1.json"
        )
        self.assertEqual(
            hashlib.sha256(artifact.read_bytes()).hexdigest().upper(),
            "1F429B26B9E9F2AA278F5FD5A59875B0F34246F1031C29EA6F5E4F3999BED6EF",
        )


if __name__ == "__main__":
    unittest.main()
