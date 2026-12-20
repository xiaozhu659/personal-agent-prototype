"""Focused tests for the default-closed v47 live entry and v43 handoff."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V47 = HERE.parent
V43 = HERE.parent.parent / "v43"
RELATIONSHIP = V47.parent
for directory in (RELATIONSHIP, V47, V43):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v47 import run_v47  # noqa: E402
from v47.fake_transport import FixtureHttpTransport  # noqa: E402
from v47.live_case import validate_live_case  # noqa: E402
from local_server import make_server  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402


class TestCipher:
    """Reversible test-only wrapper; live and CLI paths use Windows DPAPI."""

    def protect(self, plaintext: bytes, _entropy: bytes) -> bytes:
        return b"V47-TEST-" + bytes(value ^ 0x5A for value in plaintext)

    def unprotect(self, protected: bytes, _entropy: bytes) -> bytes:
        if not protected.startswith(b"V47-TEST-"):
            raise ValueError("wrong test cipher")
        return bytes(value ^ 0x5A for value in protected[9:])


class FailOnCall:
    def __init__(self, inner: FixtureHttpTransport, *, fail_on: int) -> None:
        self.inner = inner
        self.fail_on = fail_on
        self.calls = 0

    def post(self, *args: object, **kwargs: object) -> bytes:
        self.calls += 1
        if self.calls == self.fail_on:
            raise RuntimeError("v47 injected second-call failure")
        return self.inner.post(*args, **kwargs)


class InjectedClientPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(
            prefix="v47-client-path-"
        )
        cls.root = Path(cls.temporary.name)
        cls.result = run_v47.run_injected_rehearsal(
            cls.root / "execution",
            cipher=TestCipher(),
        )
        cls.database = cls.root / "execution" / "v43.sqlite3"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_injected_transport_runs_same_clients_ledgers_and_evidence(self) -> None:
        report = self.result.report
        self.assertEqual(report["status"], "archived")
        self.assertEqual(report["transport_mode"], "injected_test_transport")
        self.assertFalse(report["real_model_output"])
        self.assertFalse(report["real_authorization_granted"])
        self.assertEqual(report["accepted_decisions"], 7)
        self.assertEqual(report["accepted_expressions"], 7)
        self.assertEqual(report["underlying_external_model_calls"], 28)
        self.assertEqual(report["evidence"]["record_count"], 28)
        self.assertEqual(report["evidence"]["raw_response_count"], 28)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertEqual(
            report["evidence"]["stages"],
            {
                "decision_generation": 7,
                "decision_review": 7,
                "expression_generation": 7,
                "expression_review": 7,
            },
        )
        for port in report["ports"].values():
            self.assertEqual(port["external_model_calls"], 7)
            self.assertEqual(port["credential_source"], "injected_loader")
            self.assertEqual(port["ledger"]["status"], "ready")
            self.assertEqual(port["ledger"]["pending_requests"], 0)
        public_text = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("sk-v47-injected", public_text)
        self.assertNotIn("Authorization", public_text)
        self.assertNotIn("utterance_text", public_text)

    def test_case_opens_in_v43_with_distinct_injected_provenance(self) -> None:
        runtime = WorkbenchRuntime(self.database)
        state = runtime.state()
        self.assertEqual(state["case_count"], 1)
        self.assertEqual(state["live_case_count"], 1)
        self.assertEqual(state["cases"][0]["case_id"], "V47LIVE-A")
        self.assertEqual(
            state["cases"][0]["provenance"]["kind"],
            "v47_injected_transport_rehearsal",
        )
        case = runtime.case("V47LIVE-A")
        self.assertEqual(len(case["timeline"]), 16)
        self.assertFalse(case["real_model_output"])
        self.assertEqual(case["external_model_calls"], 28)
        dialogue = [
            entry for entry in case["timeline"]
            if entry["channel"] == "dialogue"
        ]
        self.assertEqual(len(dialogue), 7)
        for entry in dialogue:
            evidence = entry["public_presentation"]["expression_evidence"]
            self.assertEqual(
                evidence["kind"],
                "v47_injected_transport_rehearsal",
            )
            self.assertEqual(
                evidence["execution_mode"],
                "injected_test_transport",
            )
            self.assertFalse(evidence["real_model_output"])
            self.assertTrue(evidence["reviewed_by_scripted_fixture"])
        replay = runtime.replay("V47LIVE-A")
        self.assertTrue(replay["live_case"])
        self.assertEqual(len(replay["replay"]["steps"]), 16)
        self.assertFalse(replay["executes_agents"])
        integrity = runtime.integrity()
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["integrity"]["case_count"], 1)
        self.assertEqual(integrity["integrity"]["timeline_entry_count"], 16)
        self.assertEqual(
            integrity["integrity"]["external_model_calls"],
            28,
        )
        health = runtime.health()
        self.assertFalse(health["offline_deterministic_demo"])
        self.assertFalse(health["real_model_output"])
        self.assertEqual(health["external_model_calls"], 28)
        self.assertTrue(health["api_key_access"])
        self.assertFalse(health["network_access"])

    def test_resealed_bubble_cannot_claim_offline_source(self) -> None:
        case = deepcopy(self.result.case)
        assert case is not None
        entry = next(
            item for item in case["timeline"]
            if item["channel"] == "dialogue"
        )
        evidence = entry["public_presentation"]["expression_evidence"]
        evidence["kind"] = "offline_deterministic_contract_fixture"
        evidence["real_model_output"] = False
        evidence["reviewed_by_scripted_fixture"] = True
        entry.pop("entry_sha256")
        entry["entry_sha256"] = run_v47.v42_pipeline.canonical_sha256(entry)
        case.pop("artifact_sha256")
        case["artifact_sha256"] = run_v47.v42_pipeline.canonical_sha256(case)
        with self.assertRaises(Exception) as caught:
            validate_live_case(case)
        self.assertEqual(
            getattr(caught.exception, "code", ""),
            "V47_LIVE_CASE_PROVENANCE_INVALID",
        )

    def test_injected_case_coexists_with_offline_three_case_archive(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v47-coexist-") as temporary:
            root = Path(temporary)
            database = root / "shared.sqlite3"
            seeded = WorkbenchRuntime(database).start_or_restore()
            self.assertEqual(seeded["case_count"], 3)
            result = run_v47.run_injected_rehearsal(
                root / "execution",
                cipher=TestCipher(),
                database_path=database,
            )
            self.assertEqual(result.report["status"], "archived")
            runtime = WorkbenchRuntime(database)
            state = runtime.state()
            self.assertEqual(state["case_count"], 4)
            self.assertEqual(state["live_case_count"], 1)
            self.assertEqual(
                [item["case_id"] for item in state["cases"]],
                ["V34LIFE-A", "V34LIFE-B", "V34LIFE-C", "V47LIVE-A"],
            )
            self.assertTrue(runtime.integrity()["ok"])
            self.assertEqual(
                runtime.health()["timeline_entry_count"],
                54,
            )

    def test_live_archive_tamper_is_detected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v47-tamper-") as temporary:
            database = Path(temporary) / "copy.sqlite3"
            shutil.copy2(self.database, database)
            with closing(sqlite3.connect(database)) as connection:
                encoded = connection.execute(
                    "SELECT artifact_json FROM v47_live_cases "
                    "WHERE case_id = 'V47LIVE-A'"
                ).fetchone()[0]
                connection.execute(
                    "UPDATE v47_live_cases SET artifact_json = ? "
                    "WHERE case_id = 'V47LIVE-A'",
                    (encoded.replace("林乔", "林侨", 1),),
                )
                connection.commit()
            runtime = WorkbenchRuntime(database)
            with self.assertRaises(Exception) as caught:
                runtime.case("V47LIVE-A")
            self.assertEqual(
                getattr(caught.exception, "code", ""),
                "V47_ARCHIVE_TAMPERED",
            )


class GateAndFailureTests(unittest.TestCase):
    def test_mid_run_transport_failure_preserves_truthful_observations(self) -> None:
        transports = (
            FailOnCall(
                FixtureHttpTransport("decision_generation"),
                fail_on=2,
            ),
            FixtureHttpTransport("decision_review"),
            FixtureHttpTransport("expression_generation"),
            FixtureHttpTransport("expression_review"),
        )
        with tempfile.TemporaryDirectory(prefix="v47-failure-") as temporary:
            root = Path(temporary)
            result = run_v47.execute_gated(
                root / "run",
                authorization=run_v47.adapters.AUTHORIZATION,
                credential_loader=lambda: (
                    "sk-v47-injected-fixture-only-000000000000"
                ),
                transports=transports,
                freeze_record=run_v47.build_freeze(),
                ledger_paths=tuple(
                    root / f"ledger-{index}.json"
                    for index in range(1, 5)
                ),
                database_path=root / "archive.sqlite3",
                cipher=TestCipher(),
            )
            report = result.report
            self.assertIsNone(result.case)
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["decision_port_attempts"], 2)
            self.assertEqual(report["decision_model_review_accepted"], 1)
            self.assertEqual(report["decision_attempts"], 2)
            self.assertIsNone(report["host_committed_decisions"])
            self.assertIsNone(report["accepted_decisions"])
            self.assertEqual(report["underlying_external_model_calls"], 3)
            self.assertEqual(report["evidence"]["record_count"], 3)
            self.assertEqual(report["evidence"]["raw_response_count"], 2)
            self.assertEqual(len(report["decision_public_attempts"]), 2)
            self.assertTrue(
                report["decision_public_attempts"][0]["review_accepted"]
            )
            self.assertFalse(
                report["decision_public_attempts"][1]["review_accepted"]
            )
            self.assertEqual(
                report["decision_public_attempts"][1]["result_code"],
                "TRANSPORT_UNCERTAIN",
            )
            public = json.dumps(report, ensure_ascii=False)
            self.assertNotIn("sk-v47-injected", public)
            self.assertNotIn("Authorization", public)

    def test_wrong_authorization_or_missing_credential_stops_before_loader(self) -> None:
        freeze = run_v47.build_freeze()
        called = False

        def loader() -> str:
            nonlocal called
            called = True
            raise AssertionError("credential loader must not run")

        with tempfile.TemporaryDirectory(prefix="v47-gate-") as temporary:
            root = Path(temporary)
            with self.assertRaises(run_v47.RunError) as caught:
                run_v47.execute_gated(
                    root / "wrong-auth",
                    authorization="WRONG",
                    credential_loader=loader,
                    freeze_record=freeze,
                )
            self.assertEqual(caught.exception.code, "V47_AUTHORIZATION_REQUIRED")
            with self.assertRaises(run_v47.RunError) as caught:
                run_v47.execute_gated(
                    root / "missing-credential",
                    authorization=run_v47.adapters.AUTHORIZATION,
                    freeze_record=freeze,
                )
            self.assertEqual(
                caught.exception.code,
                "V47_CREDENTIAL_SOURCE_REQUIRED",
            )
            self.assertFalse(called)
            self.assertFalse((root / "wrong-auth").exists())
            self.assertFalse((root / "missing-credential").exists())

    def test_bad_candidate_persists_evidence_and_stops_before_review(self) -> None:
        def break_action(raw: str) -> str:
            candidate = json.loads(raw)
            candidate["action"] = "not_in_action_enum"
            return json.dumps(
                candidate,
                ensure_ascii=False,
                separators=(",", ":"),
            )

        transports = (
            FixtureHttpTransport(
                "decision_generation",
                transform=break_action,
            ),
            FixtureHttpTransport("decision_review"),
            FixtureHttpTransport("expression_generation"),
            FixtureHttpTransport("expression_review"),
        )
        with tempfile.TemporaryDirectory(prefix="v47-bad-candidate-") as temporary:
            root = Path(temporary)
            result = run_v47.execute_gated(
                root / "run",
                authorization=run_v47.adapters.AUTHORIZATION,
                credential_loader=lambda: "sk-v47-injected-fixture-only-000000000000",
                transports=transports,
                freeze_record=run_v47.build_freeze(),
                ledger_paths=tuple(
                    root / f"ledger-{index}.json"
                    for index in range(1, 5)
                ),
                database_path=root / "archive.sqlite3",
                cipher=TestCipher(),
            )
            report = result.report
            self.assertIsNone(result.case)
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(
                report["fatal_code"],
                "DECISION_SCHEMA_PREFLIGHT_FAILED",
            )
            self.assertIsNone(report["accepted_decisions"])
            self.assertEqual(report["decision_port_attempts"], 1)
            self.assertEqual(report["decision_model_review_accepted"], 0)
            self.assertIsNone(report["host_committed_decisions"])
            self.assertEqual(report["accepted_expressions"], 0)
            self.assertEqual(report["underlying_external_model_calls"], 1)
            self.assertEqual(
                report["ports"]["decision_generator"]["external_model_calls"],
                1,
            )
            self.assertEqual(
                report["ports"]["decision_reviewer"]["external_model_calls"],
                0,
            )
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertEqual(report["evidence"]["raw_response_count"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            public_file = (
                root / "run" / "live-report-v1.json"
            ).read_text(encoding="utf-8")
            self.assertNotIn("not_in_action_enum", public_file)
            self.assertNotIn("sk-v47-injected", public_file)
            database = root / "archive.sqlite3"
            if database.exists():
                with closing(sqlite3.connect(database)) as connection:
                    exists = connection.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name='v47_live_cases'"
                    ).fetchone()
                    if exists:
                        self.assertEqual(
                            connection.execute(
                                "SELECT COUNT(*) FROM v47_live_cases"
                            ).fetchone()[0],
                            0,
                        )

    def test_freeze_and_plan_drift_fail_closed(self) -> None:
        freeze = run_v47.build_freeze()
        verification = run_v47.verify_freeze(freeze)
        self.assertTrue(verification["ok"])
        self.assertEqual(
            freeze["plan"]["combined_conservative_reservation_cny"],
            "14.259456",
        )
        self.assertFalse(freeze["real_authorization_granted"])
        tampered = deepcopy(freeze)
        tampered["plan"]["program_hard_cap_cny"] = "99.00"
        with self.assertRaises(run_v47.RunError) as caught:
            run_v47.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "V47_FREEZE_DRIFT")
        self.assertFalse(run_v47.live_plan()["automatic_retry_allowed"])


class LauncherTests(unittest.TestCase):
    def test_launcher_detects_the_same_local_service(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v43-launcher-") as temporary:
            runtime = WorkbenchRuntime(Path(temporary) / "launcher.sqlite3")
            server = make_server(0, runtime=runtime)
            port = server.server_address[1]
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )
            thread.start()
            try:
                spec = importlib.util.spec_from_file_location(
                    "v43_start_workbench",
                    V43 / "start_workbench.pyw",
                )
                assert spec is not None and spec.loader is not None
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.assertTrue(module.existing_service(port))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
        self.assertTrue((V43 / "start_workbench.cmd").is_file())

    def test_launcher_refuses_to_share_a_port_with_another_service(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v43-launcher-busy-") as temporary:
            runtime = WorkbenchRuntime(Path(temporary) / "launcher.sqlite3")
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
                occupied.bind(("127.0.0.1", 0))
                occupied.listen(1)
                port = occupied.getsockname()[1]
                spec = importlib.util.spec_from_file_location(
                    "v43_start_workbench_busy",
                    V43 / "start_workbench.pyw",
                )
                assert spec is not None and spec.loader is not None
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                with self.assertRaises(OSError):
                    module.acquire_service(runtime, ports=(port,))


if __name__ == "__main__":
    unittest.main()
