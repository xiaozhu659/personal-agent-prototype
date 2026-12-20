"""Loopback transport tests for the v12 JSON backend."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V12_ROOT = HERE.parent
for path in (
    V12_ROOT,
    V12_ROOT.parent / "v7",
    V12_ROOT.parent / "v10",
    V12_ROOT.parent / "v11",
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from server import (  # noqa: E402
    V12Runtime,
    make_workbench_server,
)


class V12ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.database = root / "service.sqlite3"
        self.vault = root / "service.dpapi"
        self.token = secrets.token_urlsafe(32)
        self.runtime = V12Runtime(
            database=self.database,
            vault_path=self.vault,
            provisioning_token=self.token,
            room_id="v12-http-test",
        )
        self.server = make_workbench_server(self.runtime, 0)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.assertFalse(self.thread.is_alive())
        self.temp.cleanup()

    def _request(
        self,
        path: str,
        *,
        body: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, object]]:
        encoded = None
        request_headers = dict(headers or {})
        if body is not None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request = Request(
            self.base + path,
            data=encoded,
            headers=request_headers,
            method="POST" if body is not None else "GET",
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_health_state_action_and_persistence_without_credentials(self) -> None:
        status, health = self._request("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        self.assertTrue(health["persistent_api"])
        self.assertFalse(health["ui_connected"])
        self.assertEqual(health["external_model_calls"], 0)

        status, before = self._request(
            "/api/state?actor=synthetic-xu",
        )
        self.assertEqual(status, 200)
        self.assertEqual(before["view"]["stage"]["id"], "initiative")
        self.assertEqual(
            [role["name"] for role in before["view"]["roles"]],
            ["许（合成）", "陆（合成）"],
        )

        status, after = self._request(
            "/api/action",
            body={
                "actor": "synthetic-xu",
                "action": "decide_initiative",
                "payload": {"decision": "accept"},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            after["view"]["initiative"]["votes"][0]["actor"],
            "synthetic-xu",
        )
        self.assertEqual(after["view"]["revision"], 1)
        serialized = json.dumps(after, ensure_ascii=False)
        self.assertNotIn("Bearer", serialized)
        self.assertNotIn("participant-credentials", serialized)

        sample_vault_bytes = self.vault.read_bytes()
        self.assertNotIn(b"synthetic-xu", sample_vault_bytes)
        self.assertNotIn(b"synthetic-lu", sample_vault_bytes)

    def test_origin_actor_and_request_shape_boundaries(self) -> None:
        status, payload = self._request(
            "/api/state?actor=synthetic-lin",
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "ROLE_REQUIRED")

        status, payload = self._request(
            "/api/health",
            headers={"Origin": "http://127.0.0.1:9999"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "LOCAL_ORIGIN_REQUIRED")

        status, payload = self._request(
            "/api/action",
            body={
                "actor": "synthetic-xu",
                "action": "decide_initiative",
                "payload": {"decision": "accept"},
                "token": "must-not-be-accepted",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "REQUEST_ERROR")


if __name__ == "__main__":
    unittest.main()
