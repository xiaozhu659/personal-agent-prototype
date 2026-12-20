"""Loopback transport tests for the v13 lifecycle backend."""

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
V13_ROOT = HERE.parent
V12_ROOT = V13_ROOT.parent / "v12"
for path in (
    V12_ROOT,
    V13_ROOT.parent / "v11",
    V13_ROOT.parent / "v10",
    V13_ROOT.parent / "v7",
    V13_ROOT,
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from server import V13Runtime, make_workbench_server  # noqa: E402


class V13ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.database = root / "service.sqlite3"
        self.vault = root / "service.dpapi"
        self.workspace = root / "workspace.json"
        self.token = secrets.token_urlsafe(32)
        self.runtime = V13Runtime(
            database=self.database,
            vault_path=self.vault,
            provisioning_token=self.token,
            workspace_state_path=self.workspace,
        )
        self.server = make_workbench_server(self.runtime, 0)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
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

    def _action(
        self,
        actor: str,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        status, response = self._request(
            "/api/action",
            body={
                "actor": actor,
                "action": action,
                "payload": payload or {},
            },
        )
        self.assertEqual(status, 200, response)
        return response["view"]

    def test_health_lifecycle_and_request_boundaries(self) -> None:
        status, health = self._request("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(
            health["service"],
            "relationship-fitting-room-v13-backend",
        )
        self.assertTrue(health["workspace_room_pointer"])
        self.assertTrue(health["lifecycle_controls"])
        self.assertFalse(health["ui_connected"])
        self.assertEqual(health["external_model_calls"], 0)
        self.assertEqual(health["room_selection"], "default")

        status, initial = self._request("/api/state?actor=synthetic-xu")
        self.assertEqual(status, 200)
        self.assertEqual(initial["view"]["stage"]["id"], "initiative")
        self._action("synthetic-xu", "decide_initiative", {"decision": "accept"})
        ready = self._action(
            "synthetic-lu",
            "decide_initiative",
            {"decision": "accept"},
        )
        self.assertEqual(ready["stage"]["id"], "ready_first")
        paused = self._action(
            "synthetic-xu",
            "pause_protocol",
            {"reason": "通过本机接口暂停"},
        )
        self.assertEqual(paused["stage"]["id"], "paused")
        self.assertEqual(self._action("synthetic-xu", "resume_protocol")["stage"]["id"], "paused")
        resumed = self._action("synthetic-lu", "resume_protocol")
        self.assertEqual(resumed["stage"]["id"], "ready_first")
        self.assertEqual(self._action("synthetic-lu", "complete_protocol")["stage"]["id"], "completing")
        self.assertEqual(self._action("synthetic-xu", "complete_protocol")["stage"]["id"], "completed")
        archived = self._action("synthetic-xu", "archive_protocol")
        self.assertEqual(archived["stage"]["id"], "archived")

        serialized = json.dumps(archived, ensure_ascii=False)
        self.assertNotIn("Bearer", serialized)
        self.assertNotIn("participant-credentials", serialized)

        status, payload = self._request(
            "/api/health",
            headers={"Origin": "http://127.0.0.1:9999"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "LOCAL_ORIGIN_REQUIRED")

        status, payload = self._request("/api/state?actor=synthetic-lin")
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "ROLE_REQUIRED")

        status, payload = self._request(
            "/api/action",
            body={
                "actor": "synthetic-xu",
                "action": "resume_protocol",
                "payload": {},
                "token": "must-not-be-accepted",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "REQUEST_ERROR")

        status, payload = self._request(
            "/api/action",
            body={
                "actor": "synthetic-xu",
                "action": "resume_protocol",
                "payload": {},
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "ACTION_REJECTED")


if __name__ == "__main__":
    unittest.main()
