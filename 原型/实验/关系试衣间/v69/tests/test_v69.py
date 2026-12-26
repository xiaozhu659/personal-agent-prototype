from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V69 = HERE.parent
RELATIONSHIP = V69.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v69 import runner  # noqa: E402
from v65 import adapters_v65 as adapters  # noqa: E402
from v65 import live_case as v65_live_case  # noqa: E402
from v65 import run_v65  # noqa: E402


class V69RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="v69-fixture-")
        cls.root = Path(cls._temp.name)
        cls.formal_database = (
            Path.home()
            / "AppData"
            / "Local"
            / "DormAgent"
            / "relationship-fitting-room-v43.sqlite3"
        )
        cls.formal_hash_before = (
            hashlib.sha256(cls.formal_database.read_bytes()).hexdigest()
            if cls.formal_database.exists()
            else None
        )
        cls.proposal_hash_before = runner._file_sha256(
            RELATIONSHIP / "v68" / runner.PROPOSAL_RELATIVE
        )
        cls.review_hash_before = runner._file_sha256(
            RELATIONSHIP / "v68" / runner.REVIEW_RELATIVE
        )
        cls.result = runner.run_injected_rehearsal(
            cls.root,
            verify_release=False,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def test_all_releases_and_review_bindings_are_valid(self) -> None:
        context = runner.verify_context(verify_release=True)
        self.assertEqual(context["branch"]["branch_id"], runner.BRANCH_ID)
        self.assertEqual(
            context["proposal"]["proposal_sha256"],
            runner.PROPOSAL_INTERNAL_SHA256,
        )
        self.assertEqual(context["review"]["owner_statement"], "符合预期")
        self.assertFalse(context["real_authorization_granted"])
        self.assertFalse(context["saved_key_read"])

    def test_plan_is_exactly_one_branch_and_fixed_limits(self) -> None:
        value = runner.plan()
        self.assertEqual(value["case_count"], 1)
        self.assertEqual(value["source_branch_id"], runner.BRANCH_ID)
        self.assertEqual(
            value["source_branch_artifact_sha256"],
            runner.BRANCH_ARTIFACT_SHA256,
        )
        self.assertEqual(value["archived_case_id"], runner.LIVE_CASE_ID)
        self.assertEqual(value["public_condition"], runner.PUBLIC_CONDITION)
        self.assertEqual(value["planned_max_decisions"], 4)
        self.assertEqual(value["max_external_model_calls"], 16)
        self.assertEqual(value["combined_conservative_reservation_cny"], "7.129728")
        self.assertEqual(value["program_hard_cap_cny"], "8.00")
        self.assertFalse(value["automatic_retry_allowed"])
        self.assertFalse(value["repair_or_rewrite_allowed"])
        self.assertFalse(value["scope_expansion_allowed"])
        self.assertFalse(value["outcome_prescribed"])

    def test_live_gate_rejects_before_creating_run_or_loading_key(self) -> None:
        run_dir = self.root / "must-not-exist-wrong-marker"
        with self.assertRaises(runner.RunError) as caught:
            runner.execute_live(
                run_dir,
                authorization="WRONG",
                use_saved_key=True,
            )
        self.assertEqual(caught.exception.code, "V69_AUTHORIZATION_REQUIRED")
        self.assertFalse(run_dir.exists())

        run_dir = self.root / "must-not-exist-no-key-choice"
        with self.assertRaises(runner.RunError) as caught:
            runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION_MARKER,
                use_saved_key=False,
            )
        self.assertEqual(caught.exception.code, "V69_CREDENTIAL_SOURCE_REQUIRED")
        self.assertFalse(run_dir.exists())

    def test_offline_rehearsal_uses_new_case_and_never_real_network(self) -> None:
        report = self.result.report
        self.assertEqual(report["status"], "archived")
        self.assertEqual(report["fatal_code"], "")
        self.assertEqual(report["transport_mode"], "injected_test_transport")
        self.assertFalse(report["real_model_output"])
        self.assertFalse(report["real_authorization_granted"])
        self.assertFalse(report["saved_key_read"])
        self.assertFalse(report["authorization_marker_used"])
        self.assertTrue(report["internal_pipeline_capability_marker_used"])
        self.assertEqual(report["underlying_v65_report"]["external_model_calls"], 8)
        self.assertEqual(report["underlying_v65_report"]["accepted_decisions"], 2)
        self.assertEqual(report["underlying_v65_report"]["accepted_expressions"], 2)
        self.assertIsNotNone(self.result.case)
        self.assertEqual(self.result.case["case_id"], runner.LIVE_CASE_ID)
        self.assertEqual(
            self.result.case["source_case_id"],
            runner.SOURCE_CASE_ID,
        )

    def test_new_condition_enters_dialogue_and_final_terms(self) -> None:
        case = self.result.case
        dialogue = [
            entry["public_presentation"]["text"]
            for entry in case["timeline"]
            if entry["channel"] == "dialogue"
        ]
        self.assertEqual(len(dialogue), 2)
        self.assertIn(runner.PUBLIC_CONDITION, dialogue[0])
        self.assertEqual(
            case["outcomes"]["arrangements"][0]["terms"]["conditions"],
            [runner.PUBLIC_CONDITION],
        )
        self.assertFalse(case["real_model_output"])

    def test_report_and_file_hashes_are_created_without_overwrite(self) -> None:
        run_dir = self.root / "run"
        report = self.result.report
        self.assertEqual(
            report["proposal"]["file_sha256"],
            runner.PROPOSAL_FILE_SHA256,
        )
        self.assertEqual(
            report["review"]["owner_statement"],
            "符合预期",
        )
        self.assertFalse(report["review"]["live_authorization_granted_by_review"])
        self.assertEqual(
            report["proposal"]["proposal_sha256"],
            runner.canonical_sha256({
                key: value
                for key, value in json.loads(
                    (
                        RELATIONSHIP
                        / "v68"
                        / runner.PROPOSAL_RELATIVE
                    ).read_text(encoding="utf-8")
                ).items()
                if key != "proposal_sha256"
            }),
        )
        v69_report = json.loads(
            (run_dir / "v69-report-v1.json").read_text(encoding="utf-8")
        )
        self.assertEqual(v69_report["report_sha256"], report["report_sha256"])
        derived_hash = runner._file_sha256(
            run_dir / "v69-derived-v65-freeze-v1.json"
        )
        self.assertEqual(
            report["derived_v65_freeze"]["file_sha256"],
            derived_hash,
        )
        with self.assertRaises(FileExistsError):
            runner._write_new(run_dir / "v69-report-v1.json", {})

    def test_v65_globals_restored_and_formal_archive_unchanged(self) -> None:
        self.assertEqual(
            adapters.AUTHORIZATION,
            "V65_ESSENTIAL_PUBLIC_CONDITION_ONE_CASE",
        )
        self.assertIn("V65COND", run_v65.ARCHIVED_CASE_IDS)
        self.assertIn("V65COND", v65_live_case.CASE_BINDINGS)
        if self.formal_hash_before is not None:
            self.assertEqual(
                hashlib.sha256(self.formal_database.read_bytes()).hexdigest(),
                self.formal_hash_before,
            )
        self.assertEqual(
            runner._file_sha256(RELATIONSHIP / "v68" / runner.PROPOSAL_RELATIVE),
            self.proposal_hash_before,
        )
        self.assertEqual(
            runner._file_sha256(RELATIONSHIP / "v68" / runner.REVIEW_RELATIVE),
            self.review_hash_before,
        )

    def test_ledgers_and_archive_are_separate_from_consumed_v65_paths(self) -> None:
        ledgers = runner.default_ledger_paths()
        self.assertEqual(len(set(ledgers)), 4)
        self.assertTrue(all(path.name.startswith("v69_") for path in ledgers))
        database = runner.default_database_path()
        self.assertEqual(
            database.name,
            "relationship-fitting-room-v69-live-branches.sqlite3",
        )
        self.assertNotEqual(
            database.name,
            "relationship-fitting-room-v43.sqlite3",
        )

    def test_cli_has_only_saved_key_choice_and_no_raw_key_argument(self) -> None:
        source = (V69 / "run_v69.py").read_text(encoding="utf-8")
        self.assertIn('live.add_argument("--use-saved-key"', source)
        self.assertIn('live.add_argument("--authorization")', source)
        self.assertNotIn('add_argument("--api-key"', source)
        self.assertNotIn('add_argument("--credential"', source)
        self.assertNotIn("print(key", source.lower())

    def test_v69_release_is_frozen_without_real_authorization(self) -> None:
        path = V69 / "artifacts" / "development-freeze-v1.json"
        freeze = json.loads(path.read_text(encoding="utf-8"))
        verified = runner.verify_v69_release(freeze)
        self.assertTrue(verified["ok"])
        self.assertFalse(freeze["real_authorization_granted"])
        self.assertEqual(freeze["real_model_calls"], 0)
        self.assertFalse(freeze["saved_key_read"])
        self.assertGreaterEqual(verified["source_file_count"], 4)


if __name__ == "__main__":
    unittest.main()
