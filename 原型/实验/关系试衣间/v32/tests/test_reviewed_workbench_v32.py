"""Focused offline tests for the v32 reviewed-expression workbench."""

from contextlib import closing
from copy import deepcopy
import hashlib
import http.client
import importlib.util
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V32_ROOT = HERE.parent
V24_ROOT = HERE.parent.parent / "v24"
V31_ROOT = HERE.parent.parent / "v31"
for directory in (V32_ROOT, V24_ROOT, V31_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import evidence_runtime  # noqa: E402
from evidence_runtime import EvidenceTimelineStore  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    empty_evidence_payload,
    new_run_id,
    utc_now,
)
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
import run_multitimed_development as v31_runner  # noqa: E402
import trajectory_execution  # noqa: E402


def _load_v32_server_module():
    name = "relationship_v32_local_server_test"
    spec = importlib.util.spec_from_file_location(
        name,
        V32_ROOT / "local_server.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load v32 local server")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_v32_server = _load_v32_server_module()
make_server = _v32_server.make_server


class StableTestCipher:
    """Deterministic non-cryptographic cipher for isolated unit fixtures."""

    prefix = b"V32-TEST-SEALED-EVIDENCE\0"

    def _mask(self, data: bytes, entropy: bytes) -> bytes:
        output = bytearray()
        counter = 0
        seed = hashlib.sha256(b"v32-test-cipher" + entropy).digest()
        while len(output) < len(data):
            output.extend(
                hashlib.sha256(
                    seed + counter.to_bytes(4, "big")
                ).digest()
            )
            counter += 1
        return bytes(value ^ output[index] for index, value in enumerate(data))

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        return self.prefix + self._mask(bytes(plaintext), entropy)

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if not ciphertext.startswith(self.prefix):
            raise ValueError("test cipher header missing")
        return self._mask(ciphertext[len(self.prefix):], entropy)


def build_scripted_v31_evidence(directory: Path) -> list[Path]:
    record = v31_runner.load_freeze()
    run_id = new_run_id()
    payloads = [
        empty_evidence_payload(run_id, record["freeze_sha256"])
        for _ in range(2)
    ]
    generator = OfflineAtomEchoUtteranceGenerator()
    reviewer = OfflineFaithfulUtteranceReviewer()
    for index, frozen in enumerate(record["dialogue_cases"], start=1):
        _row, evidence = trajectory_execution.execute_captured_dialogue_action(
            deepcopy(frozen["action"]),
            generator,
            reviewer,
            sequence=(index - 1) % 8 + 1,
            case_id=frozen["case_id"],
        )
        if not evidence["accepted"]:
            raise AssertionError("scripted v31 evidence was not accepted")
        batch = (index - 1) // 8
        payloads[batch]["cases"].append(evidence)
        payloads[batch]["updated_at"] = utc_now()
    cipher = StableTestCipher()
    paths = [
        directory / name for name in v31_runner.EVIDENCE_FILE_NAMES
    ]
    for path, payload in zip(paths, payloads):
        EvidenceVault(path, cipher=cipher).save(payload)
    return paths


class WorkbenchStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="v32-fixture-")
        cls.root = Path(cls.temporary.name)
        cls.evidence_dir = cls.root / "evidence"
        cls.evidence_dir.mkdir()
        cls.paths = build_scripted_v31_evidence(cls.evidence_dir)
        cls.cipher = StableTestCipher()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def new_store(self, name: str = "workbench.sqlite3") -> EvidenceTimelineStore:
        return EvidenceTimelineStore(
            archive_path=self.root / name,
            evidence_directory=self.evidence_dir,
            cipher=self.cipher,
        )

    def test_import_reconstructs_three_runs_and_all_27_positions_without_network(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied  # type: ignore[method-assign]
        socket.create_connection = denied  # type: ignore[assignment]
        try:
            store = self.new_store("offline.sqlite3")
            runs = store.list_runs()
            self.assertEqual(
                [
                    (
                        item["run_id"],
                        item["trajectory_label"],
                        item["actions"],
                        item["bubbles"],
                        item["host_records"],
                        item["open_items"],
                        item["pending_human"],
                        item["simulated_arrangements"],
                    )
                    for item in runs
                ],
                [
                    (
                        "run-0000000030",
                        "默认根",
                        20,
                        7,
                        13,
                        2,
                        1,
                        0,
                    ),
                    (
                        "branch-0000000001",
                        "一级分支",
                        24,
                        9,
                        15,
                        4,
                        1,
                        0,
                    ),
                    (
                        "branch-8000000001",
                        "二级分支",
                        24,
                        11,
                        13,
                        2,
                        1,
                        2,
                    ),
                ],
            )
            positions = 0
            for summary in runs:
                run = store.get(summary["run_id"])
                presentation = run["evidence_presentation"]
                self.assertEqual(
                    presentation["dialogue_text_source"],
                    "saved_real_deepseek_flash_evidence",
                )
                self.assertEqual(
                    presentation["human_outcome"]["kind"],
                    "owner_overall_manual_approval",
                )
                self.assertEqual(
                    presentation["external_model_calls_during_workbench_read"],
                    0,
                )
                positions += sum(
                    1
                    for node in run["nodes"]
                    for action in node["actions"]
                    if action.get("evidence_review", {}).get("accepted") is True
                )
            self.assertEqual(positions, 27)
            health = store.summary()
            self.assertEqual(health["reviewed_unique_case_count"], 13)
            self.assertEqual(health["dialogue_position_count"], 27)
            self.assertEqual(health["external_model_calls"], 0)
            self.assertFalse(health["host_records_are_model_generated"])
            self.assertFalse(
                health["mechanism_is_model_autonomous_negotiation"]
            )
            self.assertTrue(store.verify_integrity()["ok"])
        finally:
            socket.socket.connect = original_connect  # type: ignore[method-assign]
            socket.create_connection = original_create  # type: ignore[assignment]

    def test_sqlite_persists_only_sealed_blobs_not_candidate_plaintext(self) -> None:
        path = self.root / "sealed-only.sqlite3"
        EvidenceTimelineStore(
            archive_path=path,
            evidence_directory=self.evidence_dir,
            cipher=self.cipher,
        )
        record = v31_runner.load_freeze()
        vaults = [
            EvidenceVault(item, cipher=self.cipher).load()
            for item in self.paths
        ]
        candidates = [
            case["candidate_text"]
            for payload in vaults
            for case in payload["cases"]
        ]
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("PRAGMA wal_checkpoint(FULL)")
        raw = path.read_bytes()
        self.assertTrue(candidates)
        for text in candidates:
            self.assertNotIn(text.encode("utf-8"), raw)
        self.assertNotIn(b"deep_flow_phrase", raw)
        with closing(sqlite3.connect(path)) as connection:
            blobs = connection.execute(
                "SELECT COUNT(*), SUM(ciphertext_bytes) "
                "FROM sealed_evidence_blobs"
            ).fetchone()
        self.assertEqual(blobs[0], 2)
        self.assertGreater(blobs[1], 0)
        self.assertEqual(len(record["dialogue_cases"]), 13)

    def test_reopen_restores_same_three_runs_without_appending_events(self) -> None:
        path = self.root / "reopen.sqlite3"
        first = EvidenceTimelineStore(
            archive_path=path,
            evidence_directory=self.evidence_dir,
            cipher=self.cipher,
        )
        before = {
            item["run_id"]: first.get(item["run_id"])
            for item in first.list_runs()
        }
        reopened = EvidenceTimelineStore(
            archive_path=path,
            evidence_directory=self.evidence_dir,
            cipher=self.cipher,
        )
        after = {
            item["run_id"]: reopened.get(item["run_id"])
            for item in reopened.list_runs()
        }
        self.assertEqual(after, before)
        report = reopened.verify_integrity()
        self.assertTrue(report["ok"])
        self.assertEqual(report["archive"]["checked_events"], 1)
        self.assertEqual(report["checked_dialogue_positions"], 27)

    def test_tampered_ciphertext_is_detected_before_plaintext_use(self) -> None:
        path = self.root / "tampered.sqlite3"
        store = EvidenceTimelineStore(
            archive_path=path,
            evidence_directory=self.evidence_dir,
            cipher=self.cipher,
        )
        with closing(sqlite3.connect(path)) as connection:
            row = connection.execute(
                "SELECT ciphertext FROM sealed_evidence_blobs "
                "WHERE batch_index = 1"
            ).fetchone()
            tampered = bytearray(row[0])
            tampered[-1] ^= 1
            connection.execute(
                "UPDATE sealed_evidence_blobs SET ciphertext = ? "
                "WHERE batch_index = 1",
                (sqlite3.Binary(bytes(tampered)),),
            )
            connection.commit()
        report = store.verify_integrity()
        self.assertFalse(report["ok"])
        self.assertTrue(
            any("sealed blob integrity mismatch" in item for item in report["errors"])
        )
        with self.assertRaises(evidence_runtime.StoreIntegrityError):
            EvidenceTimelineStore(
                archive_path=path,
                evidence_directory=self.evidence_dir,
                cipher=self.cipher,
            )


class WorkbenchServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="v32-server-")
        cls.root = Path(cls.temporary.name)
        evidence_dir = cls.root / "evidence"
        evidence_dir.mkdir()
        build_scripted_v31_evidence(evidence_dir)
        cls.store = EvidenceTimelineStore(
            archive_path=cls.root / "server.sqlite3",
            evidence_directory=evidence_dir,
            cipher=StableTestCipher(),
        )
        cls.server = make_server(0, store=cls.store)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True,
        )
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.temporary.cleanup()

    def request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        *,
        content_type: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.port,
            timeout=10,
        )
        headers: dict[str, str] = {}
        if content_type:
            headers["Content-Type"] = content_type
        if method == "POST":
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        response_headers = {
            key.lower(): value for key, value in response.getheaders()
        }
        connection.close()
        return response.status, response_headers, payload

    def test_health_and_runs_expose_provenance_without_network_or_key_claims(self) -> None:
        status, headers, body = self.request("GET", "/api/health")
        payload = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(payload["external_model_calls"], 0)
        self.assertFalse(payload["api_key_access"])
        self.assertTrue(payload["read_only"])
        self.assertFalse(payload["plaintext_persisted_in_sqlite"])
        self.assertEqual(payload["dialogue_position_count"], 27)
        self.assertIn("connect-src 'self'", headers["content-security-policy"])
        status, _headers, body = self.request("GET", "/api/runs")
        self.assertEqual(status, 200)
        runs = json.loads(body)["runs"]
        self.assertEqual(
            [item["trajectory_label"] for item in runs],
            ["默认根", "一级分支", "二级分支"],
        )
        self.assertTrue(
            all(
                item["dialogue_text_source"]
                == "saved_real_deepseek_flash_evidence"
                for item in runs
            )
        )

    def test_run_response_has_review_details_and_is_read_only(self) -> None:
        status, _headers, body = self.request(
            "GET",
            "/api/runs/run-0000000030",
        )
        self.assertEqual(status, 200)
        run = json.loads(body)["run"]
        reviews = [
            action["evidence_review"]
            for node in run["nodes"]
            for action in node["actions"]
            if "evidence_review" in action
        ]
        self.assertEqual(len(reviews), 7)
        self.assertTrue(
            all(
                item["auto_review"]["atom_assessments"]
                and item["human_outcome"]["individual_ratings_json_present"]
                is False
                for item in reviews
            )
        )
        status, _headers, body = self.request(
            "POST",
            "/api/runs",
            b"{}",
            content_type="application/json",
        )
        self.assertEqual(status, 405)
        self.assertEqual(
            json.loads(body)["error"]["code"],
            "READ_ONLY_WORKBENCH",
        )

    def test_static_page_names_real_evidence_and_hides_new_run_actions(self) -> None:
        status, headers, body = self.request("GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("已审真实表达工作台", text)
        self.assertIn("真实 Flash · 已审", text)
        self.assertIn("负责人已整体人工通过十三个真实气泡", text)
        self.assertNotIn("开始模拟", text)
        self.assertNotIn("生成新分支", text)
        self.assertIn("form-action 'none'", headers["content-security-policy"])


if __name__ == "__main__":
    unittest.main()
