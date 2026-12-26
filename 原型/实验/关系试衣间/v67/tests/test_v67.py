from __future__ import annotations

import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
V67 = HERE.parent
RELATIONSHIP = V67.parent
for directory in (RELATIONSHIP, RELATIONSHIP / "v65"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v65 import run_v65  # noqa: E402
from v65.live_archive import LiveArchive  # noqa: E402
from v67.branch_runtime import (  # noqa: E402
    BranchError,
    BranchRuntime,
    BranchStore,
    SAMPLE_CONDITION,
    validate_new_condition,
)
from v67.server import make_server  # noqa: E402


class BranchRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="v67-parent-")
        cls.parent_root = Path(cls._temp.name)
        cls.parent_db = cls.parent_root / "parent.sqlite3"
        result = run_v65.run_injected_rehearsal(
            cls.parent_root / "fixture-parent",
            database_path=cls.parent_db,
        )
        assert result.case is not None
        cls.parent_digest = result.case["artifact_sha256"]
        cls.parent_case = LiveArchive(cls.parent_db).load_case(
            "V65LIVE-COND"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def runtime(self, branch_db: Path) -> BranchRuntime:
        return BranchRuntime(
            branch_database_path=branch_db,
            parent_case=self.parent_case,
            expected_parent_artifact_sha256=self.parent_digest,
            require_real_parent=False,
        )

    def test_new_run_changes_only_public_condition_and_stays_offline(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v67-branch-") as temp:
            runtime = self.runtime(Path(temp) / "branches.sqlite3")
            result = runtime.create_branch(
                SAMPLE_CONDITION,
                user_supplied=True,
            )
        record = result["record"]
        self.assertEqual(record["parent"]["case_id"], "V65LIVE-COND")
        self.assertEqual(
            record["parent"]["artifact_sha256"],
            self.parent_digest,
        )
        self.assertEqual(
            record["parent"]["checkpoint"]["checkpoint_id"],
            "before:life-entry-0002",
        )
        self.assertEqual(
            record["change"]["before"],
            self.parent_case["outcomes"]["arrangements"][0]["terms"][
                "conditions"
            ][0],
        )
        self.assertEqual(record["change"]["after"], SAMPLE_CONDITION)
        self.assertTrue(record["change"]["user_supplied"])
        self.assertEqual(record["change"]["actor"], "human_operator")
        self.assertTrue(record["change"]["private_state_identical"])
        self.assertFalse(record["change"]["other_inputs_changed"])
        self.assertFalse(record["execution"]["real_model_output"])
        self.assertEqual(record["execution"]["real_model_calls"], 0)
        self.assertEqual(
            record["execution"]["fixture_requests_reported"],
            8,
        )
        self.assertEqual(record["execution"]["accepted_decisions"], 2)
        self.assertEqual(record["execution"]["accepted_expressions"], 2)
        self.assertEqual(
            record["actions"][0]["conditions"],
            [SAMPLE_CONDITION],
        )
        self.assertIn(SAMPLE_CONDITION, record["actions"][0]["text"])
        self.assertEqual(
            record["outcomes"]["arrangements"][0]["conditions"],
            [SAMPLE_CONDITION],
        )
        self.assertTrue(record["comparison"]["condition_changed"])
        self.assertTrue(record["comparison"]["first_bubble_changed"])
        self.assertTrue(record["comparison"]["accepted_terms_changed"])
        self.assertEqual(record["lineage"]["parent_case_id"], "V65LIVE-COND")
        self.assertEqual(record["lineage"]["child_branch_id"], record["branch_id"])
        self.assertTrue(record["simulation_only"])
        self.assertFalse(record["human_confirmed"])

    def test_parent_database_bytes_do_not_change(self) -> None:
        before = self.parent_db.read_bytes()
        with tempfile.TemporaryDirectory(prefix="v67-readonly-") as temp:
            runtime = BranchRuntime(
                self.parent_db,
                Path(temp) / "branches.sqlite3",
                expected_parent_artifact_sha256=self.parent_digest,
                require_real_parent=False,
            )
            runtime.create_branch(SAMPLE_CONDITION)
            integrity = runtime.integrity()
        self.assertEqual(self.parent_db.read_bytes(), before)
        self.assertTrue(integrity["ok"])
        self.assertFalse(
            integrity["integrity"]["parent_archive_writable"]
        )

    def test_rejects_unchanged_and_invalid_condition(self) -> None:
        with self.assertRaises(BranchError) as caught:
            validate_new_condition(
                self.parent_case["outcomes"]["arrangements"][0]["terms"][
                    "conditions"
                ][0]
            )
        self.assertEqual(caught.exception.code, "BRANCH_CONDITION_UNCHANGED")
        for value in ("短", "甲" * 241, None, "正常文字\x00非法"):
            with self.subTest(value=value):
                with self.assertRaises(BranchError):
                    validate_new_condition(value)

    def test_failed_run_writes_no_branch(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v67-fail-") as temp:
            runtime = self.runtime(Path(temp) / "branches.sqlite3")
            with mock.patch.object(
                run_v65,
                "run_injected_rehearsal",
                side_effect=RuntimeError("fixture stopped"),
            ):
                with self.assertRaises(BranchError) as caught:
                    runtime.create_branch(SAMPLE_CONDITION)
            self.assertEqual(caught.exception.code, "BRANCH_FIXTURE_RUN_FAILED")
            self.assertEqual(runtime.store.list(), [])

    def test_branch_store_persists_and_is_append_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v67-store-") as temp:
            path = Path(temp) / "branches.sqlite3"
            runtime = self.runtime(path)
            created = runtime.create_branch(SAMPLE_CONDITION)
            reloaded_runtime = self.runtime(path)
            reloaded = reloaded_runtime.branch(created["record"]["branch_id"])
            self.assertEqual(reloaded, created["record"])
            self.assertEqual(reloaded_runtime.store.integrity()["branch_count"], 1)
            state = reloaded_runtime.state()
            self.assertEqual(state["branch_count"], 1)
            self.assertEqual(
                state["branches"][0]["checkpoint_id"],
                "before:life-entry-0002",
            )
            connection = sqlite3.connect(path)
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "UPDATE v67_branches SET artifact_json = '{}'"
                    )
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("DELETE FROM v67_branches")
            finally:
                connection.close()

    def test_real_parent_gate_rejects_fixture_parent(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v67-gate-") as temp:
            with self.assertRaises(BranchError) as caught:
                BranchRuntime(
                    branch_database_path=Path(temp) / "branches.sqlite3",
                    parent_case=self.parent_case,
                    expected_parent_artifact_sha256=self.parent_digest,
                    require_real_parent=True,
                )
        self.assertEqual(caught.exception.code, "BRANCH_PARENT_NOT_REAL_MODEL")

    def test_web_surface_marks_fixture_and_has_no_live_command(self) -> None:
        index = (V67 / "web" / "index.html").read_text(encoding="utf-8")
        app = (V67 / "web" / "app.js").read_text(encoding="utf-8")
        styles = (V67 / "web" / "styles.css").read_text(encoding="utf-8")
        cli = (V67 / "run_v67.py").read_text(encoding="utf-8")
        self.assertIn("子分支为离线夹具", index)
        self.assertIn("真实模型调用 0", index)
        self.assertIn("V65LIVE-COND", index)
        self.assertIn("changedDialogueIndexes", app)
        self.assertIn("branch-view", app)
        self.assertIn("@media (max-width: 600px)", styles)
        self.assertNotIn("add_parser(\"live\")", cli)
        self.assertNotIn("use_saved_key", cli)


class BranchServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="v67-server-")
        root = Path(cls._temp.name)
        parent_db = root / "parent.sqlite3"
        result = run_v65.run_injected_rehearsal(
            root / "fixture-parent",
            database_path=parent_db,
        )
        assert result.case is not None
        parent = LiveArchive(parent_db).load_case("V65LIVE-COND")
        runtime = BranchRuntime(
            branch_database_path=root / "branches.sqlite3",
            parent_case=parent,
            expected_parent_artifact_sha256=result.case["artifact_sha256"],
            require_real_parent=False,
        )
        cls.server = make_server(0, runtime=runtime)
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
        cls.thread.join(timeout=3)
        cls._temp.cleanup()

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        origin: str | None = None,
    ) -> tuple[int, dict, dict]:
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.port,
            timeout=10,
        )
        headers = {}
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if origin is not None:
            headers["Origin"] = origin
        connection.request(method, path, body=raw, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        result = response.status, dict(response.getheaders()), payload
        connection.close()
        return result

    def test_health_and_state_are_local_fixture_only(self) -> None:
        status, headers, health = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["local_only"])
        self.assertTrue(health["parent_archive_read_only"])
        self.assertFalse(health["new_branch_real_model_output"])
        self.assertEqual(health["real_model_calls_this_operation"], 0)
        self.assertIn("Content-Security-Policy", headers)
        status, _, state = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["parent"]["case_id"], "V65LIVE-COND")
        self.assertEqual(state["parent"]["original_condition"], run_v65.PUBLIC_CONDITION)

    def test_same_origin_post_creates_and_get_reloads_branch(self) -> None:
        origin = f"http://127.0.0.1:{self.port}"
        payload = {
            "parent_case_id": "V65LIVE-COND",
            "checkpoint_id": "before:life-entry-0002",
            "condition": SAMPLE_CONDITION,
        }
        status, _, created = self.request(
            "POST",
            "/api/branches",
            body=payload,
            origin=origin,
        )
        self.assertEqual(status, 200, created)
        self.assertFalse(created["real_model_output"])
        self.assertFalse(created["parent_archive_changed"])
        self.assertTrue(created["record"]["change"]["user_supplied"])
        self.assertEqual(
            created["record"]["change"]["actor"],
            "human_operator",
        )
        branch_id = created["record"]["branch_id"]
        status, _, loaded = self.request(
            "GET",
            f"/api/branches/{branch_id}",
        )
        self.assertEqual(status, 200)
        self.assertEqual(loaded["branch"], created["record"])

    def test_cross_origin_and_field_smuggling_are_rejected(self) -> None:
        payload = {
            "parent_case_id": "V65LIVE-COND",
            "checkpoint_id": "before:life-entry-0002",
            "condition": SAMPLE_CONDITION,
        }
        status, _, denied = self.request(
            "POST",
            "/api/branches",
            body=payload,
            origin="http://example.invalid",
        )
        self.assertEqual(status, 403)
        self.assertEqual(denied["error"]["code"], "LOCAL_ORIGIN_REQUIRED")
        payload["model"] = "deepseek-flash"
        status, _, invalid = self.request(
            "POST",
            "/api/branches",
            body=payload,
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 400)
        self.assertEqual(invalid["error"]["code"], "BRANCH_FIELDS_INVALID")


if __name__ == "__main__":
    unittest.main()
