"""Tests for two-phase capability rotation and its loopback API."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
V7_ROOT = ROOT.parent / "v7"
V8_ROOT = ROOT.parent / "v8"
for path in (ROOT, V7_ROOT, V8_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_api import make_server  # noqa: E402
from credential_lifecycle import (  # noqa: E402
    CredentialLifecycleError,
    CredentialLifecycleService,
    CredentialRotationConflict,
)
from demo_v9 import run_scripted_demo  # noqa: E402
from development_fixture import (  # noqa: E402
    FIXTURE_KEY,
    ROOM_ID,
    LU,
    XU,
    build_durable_room,
)
from durable_backend import (  # noqa: E402
    ActorCapability,
    CapabilityError,
    DurableRelationshipBackend,
)


class CredentialLifecycleV9Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.database = Path(self._temp.name) / "credentials.sqlite3"
        self.fixtures = {FIXTURE_KEY: build_durable_room}
        self.backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.lifecycle = CredentialLifecycleService(self.backend)
        provisioned = self.backend.create_room("room-a", FIXTURE_KEY)
        self.credentials = {
            item.actor_id: item for item in provisioned.capabilities
        }
        self.provisioning_token = "p" * 48
        self.server = None
        self.thread = None

    def tearDown(self) -> None:
        self._stop()
        self._temp.cleanup()

    def _replacement(self, issue, actor_id: str = XU) -> ActorCapability:
        return ActorCapability("room-a", actor_id, issue.replacement_token)

    def _start(self) -> None:
        backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.server = make_server(backend, self.provisioning_token)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()

    def _stop(self) -> None:
        if self.server is None:
            return
        self.server.shutdown()
        self.server.server_close()
        if self.thread is not None:
            self.thread.join(timeout=5)
            self.assertFalse(self.thread.is_alive())
        self.server = None
        self.thread = None

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        room_id: str | None = None,
        actor_id: str | None = None,
        body: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object]]:
        headers = {"Accept": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if room_id is not None:
            headers["X-Room-Id"] = room_id
        if actor_id is not None:
            headers["X-Actor-Id"] = actor_id
        encoded = None
        if body is not None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.server.server_address[1],
            timeout=5,
        )
        try:
            connection.request(method, path, body=encoded, headers=headers)
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            return response.status, payload
        finally:
            connection.close()

    def _provision_api(self):
        status, response = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body={"room_id": "api-room", "fixture_key": FIXTURE_KEY},
        )
        self.assertEqual(status, 201, response)
        return {
            item["actor_id"]: item["token"]
            for item in response["provisioned"]["capabilities"]
        }

    def test_prepare_keeps_old_active_and_stores_no_plaintext(self):
        old = self.credentials[XU]
        issue = self.lifecycle.prepare(old)
        replacement = self._replacement(issue)
        self.assertEqual(self.backend.view(old)["actor_id"], XU)
        self.assertEqual(self.backend.view(replacement)["actor_id"], XU)
        self.assertNotIn(
            issue.replacement_token.encode("utf-8"),
            self.database.read_bytes(),
        )
        history = self.lifecycle.history(replacement)
        self.assertEqual(history[-1]["event_type"], "prepared")

    def test_finalize_revokes_old_and_retry_is_idempotent(self):
        old = self.credentials[XU]
        issue = self.lifecycle.prepare(old)
        replacement = self._replacement(issue)
        first = self.lifecycle.finalize(issue.rotation_id, replacement)
        self.assertEqual(first.status, "completed")
        self.assertTrue(first.old_revoked)
        with self.assertRaises(CapabilityError):
            self.backend.view(old)
        self.assertEqual(self.backend.view(replacement)["actor_id"], XU)
        retry = self.lifecycle.finalize(issue.rotation_id, replacement)
        self.assertTrue(retry.already_completed)
        self.assertEqual(
            [item["event_type"] for item in self.lifecycle.history(replacement)],
            ["prepared", "finalized"],
        )
        self.assertTrue(self.backend.verify_integrity("room-a").ok)

    def test_finalizing_latest_rotates_lost_replacement_siblings(self):
        old = self.credentials[XU]
        lost = self.lifecycle.prepare(old)
        kept = self.lifecycle.prepare(old)
        lost_capability = self._replacement(lost)
        kept_capability = self._replacement(kept)
        outcome = self.lifecycle.finalize(kept.rotation_id, kept_capability)
        self.assertEqual(outcome.superseded_count, 1)
        with self.assertRaises(CapabilityError):
            self.backend.view(lost_capability)
        with self.assertRaises(CapabilityError):
            self.backend.view(old)
        self.assertEqual(
            self.backend.view(kept_capability)["actor_id"],
            XU,
        )
        events = [
            item["event_type"]
            for item in self.lifecycle.history(kept_capability)
        ]
        self.assertEqual(
            events,
            ["prepared", "prepared", "superseded", "finalized"],
        )

    def test_abort_revokes_only_replacement_and_is_retryable(self):
        old = self.credentials[XU]
        issue = self.lifecycle.prepare(old)
        replacement = self._replacement(issue)
        first = self.lifecycle.abort(issue.rotation_id, replacement)
        self.assertEqual(first.status, "aborted")
        self.assertFalse(first.old_revoked)
        self.assertEqual(self.backend.view(old)["actor_id"], XU)
        with self.assertRaises(CapabilityError):
            self.backend.view(replacement)
        retry = self.lifecycle.abort(issue.rotation_id, replacement)
        self.assertTrue(retry.already_aborted)

    def test_mismatched_actor_and_terminal_transitions_fail_closed(self):
        old = self.credentials[XU]
        issue = self.lifecycle.prepare(old)
        wrong_actor = self._replacement(issue, LU)
        with self.assertRaises(CapabilityError):
            self.lifecycle.finalize(issue.rotation_id, wrong_actor)
        with self.assertRaises(CredentialLifecycleError):
            self.lifecycle.finalize("rotation-missing", self._replacement(issue))
        replacement = self._replacement(issue)
        self.lifecycle.finalize(issue.rotation_id, replacement)
        with self.assertRaises(CredentialRotationConflict):
            self.lifecycle.abort(issue.rotation_id, replacement)

    def test_http_prepare_and_finalize_switch_the_working_capability(self):
        self._start()
        credentials = self._provision_api()
        status, prepared = self._request(
            "POST",
            "/v1/capability/rotations/prepare",
            token=credentials[XU],
            room_id="api-room",
            actor_id=XU,
            body={},
        )
        self.assertEqual(status, 201, prepared)
        rotation = prepared["rotation"]
        self.assertTrue(rotation["old_token_still_active"])
        replacement = rotation["replacement_token"]
        status, finalized = self._request(
            "POST",
            "/v1/capability/rotations/finalize",
            token=replacement,
            room_id="api-room",
            actor_id=XU,
            body={"rotation_id": rotation["rotation_id"]},
        )
        self.assertEqual(status, 200, finalized)
        self.assertTrue(finalized["rotation"]["old_revoked"])
        status, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id="api-room",
            actor_id=XU,
        )
        self.assertEqual(status, 403)
        status, me = self._request(
            "GET",
            "/v1/me",
            token=replacement,
            room_id="api-room",
            actor_id=XU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(me["view"]["actor_id"], XU)
        status, command = self._request(
            "POST",
            "/v1/commands",
            token=replacement,
            room_id="api-room",
            actor_id=XU,
            body={
                "command_id": "rotated-activate",
                "expected_revision": 0,
                "action": "lifecycle.activate",
                "payload": {},
            },
        )
        self.assertEqual(status, 200, command)

    def test_http_abort_preserves_old_capability(self):
        self._start()
        credentials = self._provision_api()
        status, prepared = self._request(
            "POST",
            "/v1/capability/rotations/prepare",
            token=credentials[XU],
            room_id="api-room",
            actor_id=XU,
            body={},
        )
        rotation = prepared["rotation"]
        status, aborted = self._request(
            "POST",
            "/v1/capability/rotations/abort",
            token=rotation["replacement_token"],
            room_id="api-room",
            actor_id=XU,
            body={"rotation_id": rotation["rotation_id"]},
        )
        self.assertEqual(status, 200, aborted)
        self.assertEqual(aborted["rotation"]["status"], "aborted")
        status, me = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id="api-room",
            actor_id=XU,
        )
        self.assertEqual(status, 200, me)
        status, _ = self._request(
            "GET",
            "/v1/me",
            token=rotation["replacement_token"],
            room_id="api-room",
            actor_id=XU,
        )
        self.assertEqual(status, 403)

    def test_demo_rotates_restarts_and_writes_no_credentials(self):
        output = Path(self._temp.name) / "demo"
        real_create_connection = socket.create_connection

        def guarded_create_connection(address, *args, **kwargs):
            if address[0] not in {"127.0.0.1", "localhost"}:
                raise AssertionError(f"非回环连接：{address}")
            return real_create_connection(address, *args, **kwargs)

        with patch.object(socket, "create_connection", guarded_create_connection):
            demo, trace = run_scripted_demo(output)
        self.assertTrue(demo["reopened_service"])
        self.assertTrue(demo["replacement_survived_restart"])
        self.assertEqual(demo["old_xu_capability_status"], "capability_invalid")
        self.assertEqual(demo["final_revision"], 13)
        self.assertEqual(demo["lifecycle_state"], "archived")
        self.assertEqual(demo["credential_event_types"], ["prepared", "finalized"])
        self.assertTrue(demo["integrity"]["ok"])
        self.assertEqual(trace["command_count"], 13)
        self.assertEqual(trace["rotation_request_count"], 2)
        self.assertFalse(trace["credentials_in_trace"])
        delivered = "\n".join(
            path.read_text(encoding="utf-8")
            for path in output.glob("*.json")
        )
        self.assertNotIn("bearer ", delivered.casefold())


if __name__ == "__main__":
    unittest.main()
