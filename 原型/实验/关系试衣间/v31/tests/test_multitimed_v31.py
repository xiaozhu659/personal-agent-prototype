"""Offline and fake-transport tests for the v31 multi-trajectory runner."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V31_ROOT = HERE.parent
if str(V31_ROOT) not in sys.path:
    sys.path.insert(0, str(V31_ROOT))

import run_multitimed_development as runner  # noqa: E402


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v31 transport failure")


class MultiTrajectoryDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def test_plan_deduplicates_thirteen_cases_with_exact_conservative_budget(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(plan["source_action_positions"], 68)
        self.assertEqual(
            plan["source_positions_by_mode"],
            {"dialogue": 27, "host_record": 41},
        )
        self.assertEqual(plan["dialogue_positions"], 27)
        self.assertEqual(plan["host_record_positions_not_executed"], 41)
        self.assertEqual(plan["unique_dialogue_cases"], 13)
        self.assertEqual(plan["deduplicated_dialogue_positions_saved"], 14)
        self.assertEqual(len(plan["cases"]), 13)
        self.assertEqual(plan["max_external_model_calls"], 26)
        self.assertEqual(
            [row["source_by_mode"] for row in plan["trajectory_inventory"]],
            [
                {"dialogue": 7, "host_record": 13},
                {"dialogue": 9, "host_record": 15},
                {"dialogue": 11, "host_record": 13},
            ],
        )
        self.assertEqual(
            plan["generator"]["provider_id"],
            "v31-multitimed-deepseek-flash-generator",
        )
        self.assertEqual(
            plan["reviewer"]["reviewer_id"],
            "v31-multitimed-deepseek-flash-reviewer",
        )
        self.assertEqual(plan["generator"]["max_calls"], 13)
        self.assertEqual(plan["reviewer"]["max_calls"], 13)
        self.assertEqual(plan["generator"]["conservative_reservation_cny"], "0.398166")
        self.assertEqual(plan["reviewer"]["conservative_reservation_cny"], "1.649286")
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "2.047452",
        )
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)
        self.assertTrue(self.freeze["live_requires_separate_authorization"])

    def test_occurrences_cover_all_positions_and_host_records_never_enter_cases(self) -> None:
        plan = self.freeze["plan"]
        occurrences = [
            (item["trajectory"], item["action_id"])
            for case in plan["cases"]
            for item in case["occurrences"]
        ]
        self.assertEqual(len(occurrences), 27)
        self.assertEqual(len(set(occurrences)), 27)
        self.assertEqual(len({case["frame_digest"] for case in plan["cases"]}), 13)
        self.assertEqual(
            sorted(len(item["occurrences"]) for item in plan["cases"]),
            [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3],
        )
        host_records = [
            row
            for trajectory in plan["trajectory_inventory"]
            for row in trajectory["actions"]
            if row["mode"] == "host_record"
        ]
        self.assertEqual(len(host_records), 41)
        self.assertTrue(all("case_id" not in row for row in host_records))
        dialogue_case_ids = {
            row["case_id"]
            for trajectory in plan["trajectory_inventory"]
            for row in trajectory["actions"]
            if row["mode"] == "dialogue"
        }
        self.assertEqual(
            dialogue_case_ids,
            {case["case_id"] for case in plan["cases"]},
        )
        grounded = [case for case in self.freeze["dialogue_cases"] if case["case_id"] == "V31C0013"]
        self.assertEqual(len(grounded), 1)
        self.assertEqual(grounded[0]["representative_action_id"], "A-019")
        self.assertEqual(grounded[0]["representative_trajectory"], "nested_branch")

    def test_freeze_rebuilds_and_detects_input_or_source_drift(self) -> None:
        rebuilt = runner.create_freeze()
        self.assertEqual(rebuilt["freeze_sha256"], self.freeze["freeze_sha256"])
        self.assertEqual(
            runner.verify_freeze(self.freeze),
            self.freeze["dialogue_cases"],
        )
        tampered = deepcopy(self.freeze)
        action = tampered["dialogue_cases"][0]["action"]
        action["structured_action"]["resource"] = "tampered"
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
        drifted["freeze_sha256"] = runner.timeline.canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_offline_rehearsal_deduplicates_calls_and_rebuilds_all_trajectories_without_sockets(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v31 offline rehearsal must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(self.freeze)
        self.assertTrue(report["offline"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 13)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["processed"], 13)
        self.assertEqual(report["total"], 13)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 13)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 13)
        self.assertEqual(report["scripted_external_model_calls_reported"], 26)
        self.assertEqual(report["plan"]["host_record_positions_not_executed"], 41)
        self.assertTrue(report["trajectory_assembly_complete"])
        self.assertEqual(report["dialogue_positions_verified"], 27)
        self.assertEqual(report["unique_cases_reused"], 13)
        self.assertEqual(report["replayed_generation_calls_without_network"], 27)
        self.assertEqual(report["replayed_review_calls_without_network"], 27)
        self.assertEqual(report["replay_external_model_calls"], 0)
        self.assertEqual(
            [
                (
                    item["trajectory"],
                    item["verified_bubbles"],
                    item["summary"]["nodes"],
                    item["summary"]["actions"],
                    item["summary"]["open_items"],
                    item["summary"]["simulated_arrangements"],
                )
                for item in report["assembled_trajectories"]
            ],
            [
                ("root", 7, 12, 20, 2, 0),
                ("first_branch", 9, 14, 24, 4, 0),
                ("nested_branch", 11, 14, 24, 2, 2),
            ],
        )
        self.assertTrue(
            all(item["complete_time_labels"] for item in report["assembled_trajectories"])
        )
        self.assertEqual(report["evidence"]["batch_count"], 2)
        self.assertEqual(report["evidence"]["record_count"], 13)
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 13)
        self.assertEqual(report["evidence"]["review_raw_captured"], 13)
        self.assertEqual(
            [item["record_count"] for item in report["evidence"]["batches"]],
            [8, 5],
        )
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertEqual(report["generator_ledger"]["status"], "ready")
        self.assertEqual(report["reviewer_ledger"]["status"], "ready")
        self.assertFalse(report["public_report_contains_candidate_text"])
        encoded = json.dumps(report, ensure_ascii=False)
        self.assertNotIn(SYNTHETIC_KEY, encoded)
        self.assertNotIn("Authorization", encoded)
        for case in self.freeze["dialogue_cases"]:
            for atom in runner.timeline.utterance_atoms(case["action"]):
                self.assertNotIn(atom["meaning"], encoded)

    def test_live_gate_rejects_missing_or_wrong_authorization_before_key_or_dir(self) -> None:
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
                "V28_CONTROLLED_TIMELINE_UTTERANCE",
                "V31_CONTROLLED_MULTITRAJECTORY_UTTERANCE_EXTRA",
            ):
                with self.subTest(authorization=authorization):
                    with self.assertRaises(runner.DevelopmentError) as caught:
                        runner.execute_live(
                            run_dir,
                            authorization=authorization,
                            credential_loader=load_key,
                            freeze_path=freeze,
                        )
                    self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")
                    self.assertFalse(run_dir.exists())
                    self.assertEqual(calls["key"], 0)
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    freeze_path=freeze,
                )
            self.assertEqual(caught.exception.code, "CREDENTIAL_SOURCE_REQUIRED")
            self.assertFalse(run_dir.exists())
            self.assertEqual(calls["key"], 0)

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
                    budget_reader=lambda _root: {"remaining_cny": "2.00"},
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "short-budget-run").exists())

    def test_fake_transport_live_completes_all_trajectories_without_plaintext_in_report(self) -> None:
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
            self.assertEqual(report["accepted"], 13)
            self.assertEqual(report["rejected"], 0)
            self.assertTrue(report["trajectory_assembly_complete"])
            self.assertEqual(report["dialogue_positions_verified"], 27)
            self.assertEqual(report["external_model_calls_reported"], 26)
            self.assertEqual(generation_transport.posts, 13)
            self.assertEqual(reviewer_transport.posts, 13)
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 13)
            self.assertEqual(report["evidence"]["review_raw_captured"], 13)
            self.assertEqual(report["evidence"]["batch_count"], 2)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["credential_sources"],
                {"generator": "injected_loader", "reviewer": "injected_loader"},
            )
            self.assertFalse(report["real_profile_access"])
            report_text = (run_dir / "live-report-v1.json").read_text(encoding="utf-8")
            vault_bytes = b"".join(
                (run_dir / name).read_bytes()
                for name in runner.EVIDENCE_FILE_NAMES
            )
            for forbidden in (SYNTHETIC_KEY, "Authorization"):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            for case in self.freeze["dialogue_cases"]:
                for atom in runner.timeline.utterance_atoms(case["action"]):
                    self.assertNotIn(atom["meaning"], report_text)
                    self.assertNotIn(atom["meaning"].encode("utf-8"), vault_bytes)
            for row in report["rows"]:
                self.assertTrue(row["accepted"])
                self.assertEqual(row["mode"], "dialogue")
                self.assertFalse(row["host_suffix_appended"])
                self.assertTrue(row["same_model_two_call_review"])
                self.assertFalse(row["review_model_independence"])
                self.assertIn("label_codes", row)
                self.assertNotIn("bubble_text", row)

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
            self.assertFalse(report["trajectory_assembly_complete"])
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_transport.posts, 0)
            self.assertEqual(report["external_model_calls_reported"], 1)
            self.assertEqual(report["rows"][0]["external_model_calls_delta"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(report["reviewer_ledger"]["status"], "not_created")


if __name__ == "__main__":
    unittest.main()
