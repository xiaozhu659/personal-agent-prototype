from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V68 = HERE.parent
RELATIONSHIP = V68.parent
for directory in (RELATIONSHIP, RELATIONSHIP / "v65", RELATIONSHIP / "v67"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v65 import run_v65  # noqa: E402
from v65.evidence_vault import canonical_sha256  # noqa: E402
from v65.live_archive import LiveArchive  # noqa: E402
from v67.branch_runtime import (  # noqa: E402
    BranchRuntime,
    SAMPLE_CONDITION,
)
from v68.preparation import (  # noqa: E402
    AUTHORIZATION_MARKER_RESERVED,
    PreparationCompiler,
    PreparationError,
    verify_v67_release,
)
from v68.run_v68 import prepare  # noqa: E402


class PreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="v68-fixture-")
        cls.root = Path(cls._temp.name)
        parent_db = cls.root / "parent.sqlite3"
        result = run_v65.run_injected_rehearsal(
            cls.root / "fixture-parent",
            database_path=parent_db,
        )
        assert result.case is not None
        cls.parent_digest = result.case["artifact_sha256"]
        cls.parent_case = LiveArchive(parent_db).load_case("V65LIVE-COND")
        cls.branch_db = cls.root / "branches.sqlite3"
        runtime = BranchRuntime(
            branch_database_path=cls.branch_db,
            parent_case=cls.parent_case,
            expected_parent_artifact_sha256=cls.parent_digest,
            require_real_parent=False,
        )
        cls.example = runtime.create_branch(
            SAMPLE_CONDITION,
            user_supplied=False,
        )["record"]
        cls.human = runtime.create_branch(
            SAMPLE_CONDITION,
            user_supplied=True,
        )["record"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def compiler(self, *, strict_release: bool = False) -> PreparationCompiler:
        return PreparationCompiler(
            self.branch_db,
            verify_release=strict_release,
            expected_parent_artifact_sha256=self.parent_digest,
        )

    def test_only_human_supplied_branch_is_eligible(self) -> None:
        compiler = self.compiler()
        with self.assertRaises(PreparationError) as caught:
            compiler.prepare(self.example["branch_id"])
        self.assertEqual(
            caught.exception.code,
            "HUMAN_BRANCH_INPUT_REQUIRED",
        )
        proposal = compiler.prepare(self.human["branch_id"])
        self.assertEqual(
            proposal["source_branch"]["branch_id"],
            self.human["branch_id"],
        )
        self.assertTrue(proposal["human_choice"]["user_supplied"])
        self.assertEqual(
            proposal["human_choice"]["actor"],
            "human_operator",
        )
        self.assertEqual(
            proposal["human_choice"]["public_condition"],
            SAMPLE_CONDITION,
        )

    def test_proposal_binds_exact_parent_condition_limits_and_budget(self) -> None:
        proposal = self.compiler().prepare(self.human["branch_id"])
        self.assertEqual(
            proposal["parent"]["artifact_sha256"],
            self.parent_digest,
        )
        self.assertEqual(
            proposal["parent"]["checkpoint_id"],
            "before:life-entry-0002",
        )
        self.assertEqual(
            proposal["human_choice"]["public_condition_sha256"],
            canonical_sha256(SAMPLE_CONDITION),
        )
        plan = proposal["plan"]
        self.assertEqual(plan["model_id"], "deepseek-flash")
        self.assertEqual(plan["planned_max_decisions"], 4)
        self.assertEqual(plan["max_external_model_calls"], 16)
        self.assertEqual(
            plan["planned_max_calls_by_port"],
            {
                "decision_generation": 4,
                "decision_review": 4,
                "expression_generation": 4,
                "expression_review": 4,
            },
        )
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "7.129728",
        )
        self.assertEqual(plan["program_hard_cap_cny"], "8.00")
        self.assertTrue(plan["not_actual_bill"])
        self.assertFalse(plan["automatic_retry_allowed"])
        self.assertFalse(plan["repair_or_rewrite_allowed"])
        self.assertFalse(plan["scope_expansion_allowed"])
        self.assertTrue(plan["failure_closes_run"])
        self.assertEqual(
            proposal["authorization"]["marker_reserved"],
            AUTHORIZATION_MARKER_RESERVED,
        )
        self.assertFalse(
            proposal["authorization"]["real_authorization_granted"]
        )
        self.assertFalse(
            proposal["authorization"]["live_runner_available"]
        )
        self.assertFalse(proposal["authorization"]["execution_allowed"])
        self.assertTrue(
            proposal["release_binding"]["isolated_test_override"]
        )
        material = dict(proposal)
        stored = material.pop("proposal_sha256")
        self.assertEqual(stored, canonical_sha256(material))

    def test_strict_defaults_reject_fixture_parent_branch(self) -> None:
        compiler = PreparationCompiler(self.branch_db)
        with self.assertRaises(PreparationError) as caught:
            compiler.prepare(self.human["branch_id"])
        self.assertEqual(
            caught.exception.code,
            "BRANCH_PARENT_BINDING_INVALID",
        )

    def test_release_hash_is_bound_and_cannot_be_replaced(self) -> None:
        verified = verify_v67_release()
        self.assertTrue(verified["ok"])
        self.assertEqual(verified["source_file_count"], 8)
        self.assertEqual(
            verified["v65_dependency"]["file_sha256"],
            "eeb5cdef30a99b0e63a9498f669b281f47b85d59f083ecc20379d690e2bb3e7d",
        )
        with self.assertRaises(PreparationError) as caught:
            verify_v67_release(expected_file_sha256="0" * 64)
        self.assertEqual(caught.exception.code, "V67_RELEASE_DRIFT")
        with self.assertRaises(PreparationError) as caught:
            verify_v67_release(expected_v65_file_sha256="0" * 64)
        self.assertEqual(caught.exception.code, "V65_RELEASE_DRIFT")

    def test_prepare_requires_an_explicit_branch_id(self) -> None:
        with self.assertRaises(ValueError) as caught:
            prepare(
                branch_database=self.branch_db,
                branch_id=None,
                output=None,
            )
        self.assertEqual(str(caught.exception), "BRANCH_ID_REQUIRED")

    def test_status_is_read_only_and_never_authorizes(self) -> None:
        status = self.compiler().status()
        self.assertEqual(status["branch_count"], 2)
        self.assertEqual(status["sealed_offline_branch_count"], 2)
        self.assertTrue(status["explicit_human_branch_selection_required"])
        self.assertFalse(status["real_authorization_granted"])
        self.assertFalse(status["saved_key_read"])
        self.assertFalse(status["live_command_available"])

    def test_branch_store_tampering_is_rejected_before_preparation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v68-tamper-") as temp:
            path = Path(temp) / "branches.sqlite3"
            runtime = BranchRuntime(
                branch_database_path=path,
                parent_case=self.parent_case,
                expected_parent_artifact_sha256=self.parent_digest,
                require_real_parent=False,
            )
            record = runtime.create_branch(
                SAMPLE_CONDITION,
                user_supplied=True,
            )["record"]
            connection = sqlite3.connect(path)
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "UPDATE v67_branches SET artifact_json = '{}'"
                    )
            finally:
                connection.close()
            compiler = PreparationCompiler(
                path,
                verify_release=False,
                expected_parent_artifact_sha256=self.parent_digest,
            )
            self.assertEqual(compiler.status()["branch_count"], 1)
            self.assertEqual(
                compiler.prepare(record["branch_id"])["source_branch"][
                    "artifact_sha256"
                ],
                record["artifact_sha256"],
            )

    def test_preparation_layer_contains_no_live_or_credential_entry(self) -> None:
        source = (
            V68 / "preparation.py"
        ).read_text(encoding="utf-8")
        cli = (V68 / "run_v68.py").read_text(encoding="utf-8")
        self.assertIn("live_runner_available", source)
        self.assertIn("execution_allowed", source)
        self.assertNotIn("credential_loader", source)
        self.assertNotIn("use_saved_key", source)
        self.assertNotIn("add_parser(\"live\")", cli)
        self.assertNotIn("DormAgent/credentials", source)


if __name__ == "__main__":
    unittest.main()
