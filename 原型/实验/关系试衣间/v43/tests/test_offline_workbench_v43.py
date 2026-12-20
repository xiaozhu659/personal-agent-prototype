"""Focused runtime and HTTP tests for the v43 offline workbench."""

from __future__ import annotations

from contextlib import closing
import http.client
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V43_ROOT = HERE.parent
if str(V43_ROOT) not in sys.path:
    sys.path.insert(0, str(V43_ROOT))

from local_server import make_server  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402


class WorkbenchRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="v43-runtime-")
        self.path = Path(self.temporary.name) / "archive.sqlite3"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_first_start_creates_three_cases_and_reopen_never_appends(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied  # type: ignore[method-assign]
        socket.create_connection = denied  # type: ignore[assignment]
        try:
            runtime = WorkbenchRuntime(self.path)
            self.assertEqual(runtime.state()["status"], "empty")
            first = runtime.start_or_restore()
            self.assertTrue(first["simulation_created"])
            self.assertEqual(first["case_count"], 3)
            self.assertEqual(
                [item["case_id"] for item in first["cases"]],
                ["V34LIFE-A", "V34LIFE-B", "V34LIFE-C"],
            )
            self.assertEqual(
                sum(
                    item["counts"]["timeline_entries"]
                    for item in first["cases"]
                ),
                38,
            )
            first_digests = [
                item["artifact_sha256"] for item in first["cases"]
            ]

            reopened = WorkbenchRuntime(self.path)
            second = reopened.start_or_restore()
            self.assertFalse(second["simulation_created"])
            self.assertTrue(second["restored_from_archive"])
            self.assertEqual(
                [item["artifact_sha256"] for item in second["cases"]],
                first_digests,
            )
            self.assertTrue(reopened.integrity()["ok"])
            health = reopened.health()
            self.assertEqual(health["external_model_calls"], 0)
            self.assertFalse(health["api_key_access"])
            self.assertFalse(health["real_model_output"])
            self.assertEqual(health["timeline_entry_count"], 38)
            self.assertEqual(health["dialogue_bubble_count"], 18)
            self.assertEqual(health["host_record_count"], 20)
            with closing(sqlite3.connect(self.path)) as connection:
                count = connection.execute(
                    "SELECT COUNT(*) FROM integrated_cases"
                ).fetchone()[0]
            self.assertEqual(count, 3)
        finally:
            socket.socket.connect = original_connect  # type: ignore[method-assign]
            socket.create_connection = original_create  # type: ignore[assignment]

    def test_case_replay_and_integrity_are_read_only_and_tamper_evident(self) -> None:
        runtime = WorkbenchRuntime(self.path)
        runtime.start_or_restore()
        case = runtime.case("V34LIFE-A")
        self.assertEqual(len(case["timeline"]), 16)
        self.assertTrue(
            all(
                entry["public_presentation"]["type"]
                in {"character_bubble", "host_record"}
                for entry in case["timeline"]
            )
        )
        replay = runtime.replay("V34LIFE-A")
        self.assertEqual(len(replay["replay"]["steps"]), 16)
        self.assertFalse(replay["executes_agents"])
        self.assertEqual(replay["external_model_calls"], 0)

        with closing(sqlite3.connect(self.path)) as connection:
            encoded = connection.execute(
                "SELECT artifact_json FROM integrated_cases "
                "WHERE case_id = 'V34LIFE-A'"
            ).fetchone()[0]
            connection.execute(
                "UPDATE integrated_cases SET artifact_json = ? "
                "WHERE case_id = 'V34LIFE-A'",
                (encoded.replace("林乔", "林侨", 1),),
            )
            connection.commit()
        with self.assertRaises(Exception) as caught:
            runtime.case("V34LIFE-A")
        self.assertEqual(
            getattr(caught.exception, "code", ""),
            "ARCHIVE_TAMPERED",
        )


class WorkbenchServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="v43-server-")
        cls.runtime = WorkbenchRuntime(
            Path(cls.temporary.name) / "server.sqlite3"
        )
        cls.server = make_server(0, runtime=cls.runtime)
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
        origin: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.port,
            timeout=20,
        )
        headers: dict[str, str] = {}
        if content_type:
            headers["Content-Type"] = content_type
        if method == "POST":
            headers["Origin"] = (
                origin or f"http://127.0.0.1:{self.port}"
            )
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        response_headers = {
            key.lower(): value for key, value in response.getheaders()
        }
        connection.close()
        return response.status, response_headers, payload

    def test_start_details_replay_and_security_headers(self) -> None:
        status, headers, body = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "empty")
        self.assertIn(
            "connect-src 'self'",
            headers["content-security-policy"],
        )
        self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])

        status, _headers, body = self.request(
            "POST",
            "/api/start",
            b"{}",
            content_type="application/json",
        )
        self.assertEqual(status, 200)
        state = json.loads(body)
        self.assertTrue(state["simulation_created"])
        self.assertEqual(state["case_count"], 3)

        status, _headers, body = self.request(
            "GET",
            "/api/cases/V34LIFE-A",
        )
        self.assertEqual(status, 200)
        case = json.loads(body)["case"]
        self.assertEqual(len(case["timeline"]), 16)
        status, _headers, body = self.request(
            "GET",
            "/api/cases/V34LIFE-A/replay",
        )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(len(payload["replay"]["steps"]), 16)
        self.assertFalse(payload["executes_agents"])
        status, _headers, body = self.request("GET", "/api/integrity")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, _headers, body = self.request(
            "POST",
            "/api/start",
            b'{"model":"deepseek-flash"}',
            content_type="application/json",
        )
        self.assertEqual(status, 400)
        self.assertEqual(
            json.loads(body)["error"]["code"],
            "START_FIELDS_NOT_ALLOWED",
        )
        self.assertEqual(self.runtime.state()["case_count"], 3)

    def test_origin_validation_rejects_cross_site_write(self) -> None:
        status, _headers, body = self.request(
            "POST",
            "/api/start",
            b"{}",
            content_type="application/json",
            origin="https://example.invalid",
        )
        self.assertEqual(status, 403)
        self.assertEqual(
            json.loads(body)["error"]["code"],
            "LOCAL_ORIGIN_REQUIRED",
        )

    def test_static_first_screen_states_offline_boundary(self) -> None:
        status, headers, body = self.request("GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("离线确定性演示", text)
        self.assertIn("不是真实模型输出", text)
        self.assertIn("开始离线模拟", text)
        self.assertIn("人物气泡", text)
        self.assertIn("主机记录", text)
        self.assertNotIn("真实 Flash 已审", text)
        self.assertIn("form-action 'none'", headers["content-security-policy"])


if __name__ == "__main__":
    unittest.main()
