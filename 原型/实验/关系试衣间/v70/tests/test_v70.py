from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V70 = HERE.parent
RELATIONSHIP = V70.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v70 import read_runtime as reader  # noqa: E402
from v65 import live_case as v65_live_case  # noqa: E402


class V70ReadOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.archive_before = hashlib.sha256(
            reader.default_archive_path().read_bytes()
        ).hexdigest()
        cls.formal = (
            reader._local_root() / "relationship-fitting-room-v43.sqlite3"
        )
        cls.formal_before = hashlib.sha256(cls.formal.read_bytes()).hexdigest()
        cls.snapshot = reader.inspect_real_run()

    def test_independent_archive_reload_and_audit_chain(self) -> None:
        archive = self.snapshot["archive"]
        self.assertEqual(archive["integrity"]["status"], "ok")
        self.assertEqual(archive["integrity"]["case_count"], 1)
        self.assertEqual(archive["integrity"]["audit_chain_head"], reader.ARCHIVE_CHAIN_HEAD)
        self.assertEqual(archive["record_hash"], reader.ARCHIVE_RECORD_HASH)
        self.assertEqual(
            archive["case_artifact_sha256"],
            reader.CASE_ARTIFACT_SHA256,
        )

    def test_dpapi_evidence_reloads_eight_records(self) -> None:
        run = self.snapshot["run"]
        self.assertTrue(run["evidence_reloaded"])
        self.assertEqual(run["evidence_records"], 8)
        self.assertFalse(run["plaintext_exported"])
        self.assertEqual(
            run["files"]["live-evidence-v1.dpapi"],
            reader.EVIDENCE_FILE_SHA256,
        )

    def test_all_eight_calls_are_settled_and_actual_cost_matches(self) -> None:
        ledgers = self.snapshot["ledgers"]
        self.assertEqual(ledgers["external_model_calls"], 8)
        self.assertEqual(ledgers["actual_settled_cny"], "0.075321")
        self.assertEqual(ledgers["reserved_cny"], "0.000000")
        self.assertTrue(all(
            item["all_settled"]
            for item in ledgers["ledgers"].values()
        ))

    def test_real_dialogue_and_outcome_preserve_branch_condition(self) -> None:
        result = self.snapshot["result"]
        self.assertEqual(result["status"], "archived")
        self.assertTrue(result["real_model_output"])
        self.assertEqual(len(result["dialogue"]), 2)
        self.assertEqual(result["dialogue"][0]["speaker_name"], "林乔")
        self.assertIn(
            "共享提醒板只记录双方已经同意公开的复习备忘",
            result["dialogue"][0]["text"],
        )
        self.assertEqual(result["dialogue"][1]["speaker_name"], "闻舟")
        terms = result["arrangements"][0]["terms"]
        self.assertEqual(terms["effects"], ["simulation_reminder_board"])
        self.assertEqual(terms["scope"], "simulation_only")
        self.assertEqual(
            terms["conditions"],
            [
                "共享提醒板只记录双方已经同意公开的复习备忘，"
                "不把任何人的私人安排写上去。"
            ],
        )
        self.assertFalse(result["arrangements"][0]["human_confirmed"])
        self.assertEqual(result["open_items"], [])
        self.assertEqual(result["pending_human"], [])

    def test_reader_is_byte_read_only_and_restores_old_mapping(self) -> None:
        self.assertEqual(
            hashlib.sha256(reader.default_archive_path().read_bytes()).hexdigest(),
            self.archive_before,
        )
        self.assertEqual(
            hashlib.sha256(self.formal.read_bytes()).hexdigest(),
            self.formal_before,
        )
        self.assertEqual(
            v65_live_case.CASE_BINDINGS["V65COND"],
            "V65LIVE-COND",
        )

    def test_cli_has_no_live_offline_or_network_command(self) -> None:
        source = (V70 / "run_v70.py").read_text(encoding="utf-8")
        self.assertIn('choices=("status", "inspect")', source)
        self.assertNotIn('"live"', source)
        self.assertNotIn('"offline"', source)
        self.assertNotIn("urllib", source.lower())
        self.assertNotIn("credential", source.lower())

    def test_inspection_digest_is_valid_and_retry_is_not_offered(self) -> None:
        value = dict(self.snapshot)
        stored = value.pop("inspection_sha256")
        self.assertEqual(stored, reader.canonical_sha256(value))
        self.assertTrue(
            self.snapshot["result"]["authorization_consumed"]
        )
        self.assertFalse(
            self.snapshot["result"]["automatic_retry_or_rerun_in_this_reader"]
        )

    def test_v70_release_is_read_only(self) -> None:
        path = V70 / "artifacts" / "development-freeze-v1.json"
        freeze = json.loads(path.read_text(encoding="utf-8"))
        material = dict(freeze)
        stored = material.pop("freeze_sha256")
        self.assertEqual(stored, reader.canonical_sha256(material))
        self.assertEqual(
            freeze["execution_boundary"]["model_calls_executed_by_v70"],
            0,
        )
        self.assertTrue(freeze["execution_boundary"]["read_only"])


if __name__ == "__main__":
    unittest.main()
