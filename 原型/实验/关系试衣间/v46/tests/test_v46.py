"""Focused offline tests for v46 bounded life and truthful failure reporting."""

from __future__ import annotations

from contextlib import redirect_stderr
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V46 = HERE.parent
V43 = HERE.parent.parent / "v43"
for directory in (V46, V43):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import rehearsal  # noqa: E402
import run_v46  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402


class TestCipher:
    """Reversible fixture-only cipher; no saved credential uses this class."""

    def protect(self, plaintext: bytes, _entropy: bytes) -> bytes:
        return b"V46-TEST-" + bytes(value ^ 0x5A for value in plaintext)

    def unprotect(self, protected: bytes, _entropy: bytes) -> bytes:
        if not protected.startswith(b"V46-TEST-"):
            raise ValueError("wrong test cipher")
        return bytes(value ^ 0x5A for value in protected[9:])


def _resign(freeze: dict[str, object]) -> None:
    material = deepcopy(freeze)
    material.pop("freeze_sha256", None)
    freeze["freeze_sha256"] = run_v46.canonical_sha256(material)


class BoundedRehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(
            prefix="v46-bounded-tests-"
        )
        cls.root = Path(cls.temporary.name)
        cls.capped = rehearsal.run_bounded_rehearsal(
            cls.root / "capped",
            cipher=TestCipher(),
            max_decisions=3,
        )
        cls.normal = rehearsal.run_bounded_rehearsal(
            cls.root / "normal",
            cipher=TestCipher(),
            max_decisions=8,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_three_decision_cap_archives_completed_prefix_and_host_stop(self) -> None:
        self.assertEqual(self.capped["status"], "archived")
        self.assertEqual(self.capped["accepted_decisions"], 3)
        self.assertEqual(self.capped["accepted_expressions"], 3)
        self.assertEqual(self.capped["external_model_calls_reported"], 12)
        self.assertTrue(self.capped["decision_cap_hit"])
        self.assertFalse(self.capped["completed_planned_period"])
        self.assertEqual(
            self.capped["stop_kind"],
            "simulation_stopped_case_decision_budget",
        )
        counts = self.capped["source_counts"]
        self.assertEqual(counts["decision_cap"], 3)
        self.assertEqual(counts["budget_stopped"], 1)
        self.assertEqual(counts["decisions"], 3)

        runtime = WorkbenchRuntime(
            self.root / "capped" / "bounded" / "v43.sqlite3"
        )
        case = runtime.case("V45LIVE-A")
        self.assertFalse(case["real_model_output"])
        self.assertEqual(
            case["provenance"]["execution_mode"],
            "injected_test_transport",
        )
        self.assertEqual(case["counts"]["dialogue_bubbles"], 3)
        stop = case["timeline"][-1]
        self.assertEqual(
            stop["source_kind"],
            "simulation_stopped_case_decision_budget",
        )
        self.assertEqual(stop["channel"], "host_record")
        self.assertEqual(stop["entry_id"], self.capped["stop_entry_id"])
        self.assertEqual(
            case["completion"]["stopped_at_entry_id"],
            stop["entry_id"],
        )
        self.assertIn(
            "整案决策上限",
            stop["public_presentation"]["labels"],
        )
        self.assertEqual(
            case["outcomes"]["source_counts"]["budget_stopped"],
            1,
        )
        self.assertTrue(
            all(
                item["status"] != "scheduled_in_simulation"
                for item in case["outcomes"]["arrangements"]
            )
        )
        replay = runtime.replay("V45LIVE-A")
        self.assertEqual(
            len(replay["replay"]["steps"]),
            len(case["timeline"]),
        )
        self.assertFalse(replay["replay"]["executes_agents"])
        integrity = runtime.integrity()
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["integrity"]["case_count"], 1)

    def test_normal_eight_decision_budget_does_not_truncate_existing_case(self) -> None:
        self.assertEqual(self.normal["status"], "archived")
        self.assertEqual(self.normal["accepted_decisions"], 7)
        self.assertEqual(self.normal["accepted_expressions"], 7)
        self.assertEqual(self.normal["external_model_calls_reported"], 28)
        self.assertFalse(self.normal["decision_cap_hit"])
        self.assertTrue(self.normal["completed_planned_period"])
        self.assertIsNone(self.normal["stop_kind"])
        self.assertEqual(self.normal["source_counts"]["decision_cap"], 8)
        self.assertEqual(self.normal["source_counts"]["budget_stopped"], 0)

        runtime = WorkbenchRuntime(
            self.root / "normal" / "bounded" / "v43.sqlite3"
        )
        case = runtime.case("V45LIVE-A")
        self.assertTrue(case["completion"]["completed_planned_period"])
        self.assertEqual(
            case["timeline"][-1]["source_kind"],
            "simulation_period_complete",
        )
        self.assertFalse(
            any(
                item["source_kind"]
                == "simulation_stopped_case_decision_budget"
                for item in case["timeline"]
            )
        )
        self.assertTrue(runtime.integrity()["ok"])


class FailureReportingTests(unittest.TestCase):
    def test_failed_second_attempt_reports_observed_work_not_initial_zeros(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v46-failure-test-") as temporary:
            report = rehearsal.run_failure_reporting_rehearsal(
                Path(temporary),
                cipher=TestCipher(),
            )
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
        self.assertEqual(report["decision_port_attempts"], 2)
        self.assertEqual(report["decision_model_review_accepted"], 1)
        self.assertIsNone(report["host_committed_decisions"])
        self.assertEqual(
            report["reported_by_legacy_initialisers"],
            {"decision_attempts": 0, "accepted_decisions": 0},
        )
        self.assertTrue(report["archive_is_null"])
        self.assertFalse(report["real_model_output"])
        self.assertEqual(report["external_model_calls_reported"], 3)
        self.assertEqual(len(report["attempts"]), 2)
        first, second = report["attempts"]
        self.assertTrue(first["review_accepted"])
        self.assertEqual(first["stage"], "review_parse")
        self.assertEqual(first["generation_calls_delta"], 1)
        self.assertEqual(first["review_calls_delta"], 1)
        self.assertEqual(first["external_model_calls_delta"], 2)
        self.assertFalse(second["review_accepted"])
        self.assertEqual(second["stage"], "generation")
        self.assertEqual(second["result_code"], "TRANSPORT_UNCERTAIN")
        self.assertEqual(second["generation_calls_delta"], 1)
        self.assertEqual(second["review_calls_delta"], 0)
        public = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("sk-v46-injected", public)
        self.assertNotIn("Authorization", public)
        self.assertNotIn("utterance_text", public)


class FreezeAndEntryTests(unittest.TestCase):
    def test_freeze_binds_offline_sources_and_fails_closed_on_drift(self) -> None:
        freeze = run_v46.build_freeze()
        verification = run_v46.verify_freeze(freeze)
        self.assertTrue(verification["ok"])
        self.assertEqual(
            verification["source_file_count"],
            len(run_v46.source_hashes()),
        )
        self.assertFalse(freeze["real_live_entry_enabled"])
        self.assertEqual(freeze["real_model_calls"], 0)
        self.assertFalse(freeze["saved_key_access"])

        tampered = deepcopy(freeze)
        tampered["real_model_calls"] = 1
        with self.assertRaises(RuntimeError) as caught:
            run_v46.verify_freeze(tampered)
        self.assertEqual(str(caught.exception), "V46_FREEZE_TAMPERED")

        expanded = deepcopy(freeze)
        expanded["real_live_entry_enabled"] = True
        _resign(expanded)
        with self.assertRaises(RuntimeError) as caught:
            run_v46.verify_freeze(expanded)
        self.assertEqual(str(caught.exception), "V46_BOUNDARY_INVALID")

        drifted = deepcopy(freeze)
        first = next(iter(drifted["source_hashes"]))
        drifted["source_hashes"][first] = "0" * 64
        _resign(drifted)
        with self.assertRaises(RuntimeError) as caught:
            run_v46.verify_freeze(drifted)
        self.assertEqual(str(caught.exception), "V46_FREEZE_DRIFT")

    def test_cli_has_no_real_live_command_and_artifacts_are_offline(self) -> None:
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                run_v46.main(["live"])
        self.assertEqual(caught.exception.code, 2)

        with tempfile.TemporaryDirectory(prefix="v46-artifact-test-") as temporary:
            output = Path(temporary) / "artifacts"
            summary = run_v46.write_artifacts(output)
            names = sorted(path.name for path in output.iterdir())
            self.assertEqual(
                names,
                [
                    "bounded-rehearsal-v1.json",
                    "development-freeze-v1.json",
                    "failure-reporting-rehearsal-v1.json",
                ],
            )
            frozen = json.loads(
                (output / "development-freeze-v1.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(run_v46.verify_freeze(frozen)["ok"])
            bounded = json.loads(
                (output / "bounded-rehearsal-v1.json").read_text(
                    encoding="utf-8"
                )
            )
            failure = json.loads(
                (output / "failure-reporting-rehearsal-v1.json").read_text(
                    encoding="utf-8"
                )
            )
            public = json.dumps(
                {"summary": summary, "bounded": bounded, "failure": failure},
                ensure_ascii=False,
            )
        self.assertEqual(summary["status"], "offline_only")
        self.assertEqual(summary["real_model_calls"], 0)
        self.assertFalse(bounded["normal_gate"]["decision_cap_hit"])
        self.assertTrue(bounded["cap_gate"]["decision_cap_hit"])
        self.assertEqual(failure["report"]["decision_port_attempts"], 2)
        self.assertEqual(
            failure["report"]["decision_model_review_accepted"],
            1,
        )
        self.assertNotIn("sk-v46-injected", public)
        self.assertNotIn("Authorization", public)
        self.assertNotIn("utterance_text", public)


if __name__ == "__main__":
    unittest.main()
