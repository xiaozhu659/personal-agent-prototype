"""Integration tests for the controlled v8 loopback protocol API."""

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
for path in (ROOT, V7_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from demo_v8 import run_scripted_demo  # noqa: E402
from development_fixture import (  # noqa: E402
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import DurableRelationshipBackend  # noqa: E402
from local_api import ApiSettings, make_server  # noqa: E402


class LocalApiV8Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.database = Path(self._temp.name) / "api.sqlite3"
        self.provisioning_token = "p" * 48
        self.server = None
        self.thread = None
        self._start()

    def tearDown(self) -> None:
        self._stop()
        self._temp.cleanup()

    def _start(self) -> None:
        backend = DurableRelationshipBackend(
            self.database,
            {FIXTURE_KEY: build_durable_room},
        )
        self.server = make_server(
            backend,
            self.provisioning_token,
            settings=ApiSettings(port=0),
        )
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
        body: object | None = None,
        body_bytes: bytes | None = None,
        raw_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, object], dict[str, str]]:
        headers = {"Accept": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if room_id is not None:
            headers["X-Room-Id"] = room_id
        if actor_id is not None:
            headers["X-Actor-Id"] = actor_id
        encoded = body_bytes
        if body is not None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if raw_headers:
            headers.update(raw_headers)
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.server.server_address[1],
            timeout=5,
        )
        try:
            connection.request(method, path, body=encoded, headers=headers)
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            return (
                response.status,
                payload,
                {key.lower(): value for key, value in response.getheaders()},
            )
        finally:
            connection.close()

    def _provision(self, room_id: str = ROOM_ID):
        status, response, _ = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body={"room_id": room_id, "fixture_key": FIXTURE_KEY},
        )
        self.assertEqual(status, 201, response)
        provisioned = response["provisioned"]
        return provisioned, {
            item["actor_id"]: item["token"]
            for item in provisioned["capabilities"]
        }

    def _command(
        self,
        token: str,
        actor_id: str,
        command_id: str,
        expected_revision: int,
        action: str,
        payload: dict[str, object] | None = None,
        *,
        room_id: str = ROOM_ID,
        raw_headers: dict[str, str] | None = None,
    ):
        return self._request(
            "POST",
            "/v1/commands",
            token=token,
            room_id=room_id,
            actor_id=actor_id,
            body={
                "command_id": command_id,
                "expected_revision": expected_revision,
                "action": action,
                "payload": payload or {},
            },
            raw_headers=raw_headers,
        )

    def _activate(self, credentials, room_id: str = ROOM_ID):
        status, first, _ = self._command(
            credentials[XU],
            XU,
            "activate-xu",
            0,
            "lifecycle.activate",
            room_id=room_id,
        )
        self.assertEqual(status, 200, first)
        status, second, _ = self._command(
            credentials[LU],
            LU,
            "activate-lu",
            first["result"]["revision"],
            "lifecycle.activate",
            room_id=room_id,
        )
        self.assertEqual(status, 200, second)
        self.assertEqual(second["result"]["lifecycle_state"], "active")
        return second["result"]

    def test_server_refuses_non_loopback_bind_settings(self):
        backend = DurableRelationshipBackend(
            self.database,
            {FIXTURE_KEY: build_durable_room},
        )
        for host in ("0.0.0.0", "192.168.1.10", "localhost"):
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    make_server(
                        backend,
                        self.provisioning_token,
                        settings=ApiSettings(bind_host=host),
                    )

    def test_health_and_security_headers_are_bounded_to_loopback(self):
        status, payload, headers = self._request("GET", "/v1/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["local_only"])
        self.assertEqual(headers["cache-control"], "no-store")
        self.assertEqual(headers["x-frame-options"], "DENY")
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        self.assertNotIn("access-control-allow-origin", headers)

        status, payload, _ = self._request(
            "GET",
            "/v1/health",
            raw_headers={"Host": "evil.example"},
        )
        self.assertEqual(status, 421)
        self.assertEqual(payload["error"]["code"], "host_not_allowed")

        status, payload, _ = self._request(
            "GET",
            "/v1/health",
            raw_headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "origin_not_allowed")

    def test_room_provisioning_requires_configuration_capability(self):
        body = {"room_id": "room-a", "fixture_key": FIXTURE_KEY}
        status, payload, _ = self._request("POST", "/v1/rooms", body=body)
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "authorization_missing")
        status, payload, _ = self._request(
            "POST",
            "/v1/rooms",
            token="wrong-token",
            body=body,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "provisioner_invalid")
        status, payload, _ = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body={**body, "unexpected": True},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "unknown_fields")

        provisioned, credentials = self._provision("room-a")
        self.assertEqual(set(credentials), {XU, LU})
        self.assertEqual(provisioned["revision"], 0)
        self.assertEqual(provisioned["lifecycle_state"], "draft")

    def test_actor_capability_is_room_and_role_scoped(self):
        _, credentials = self._provision("room-a")
        status, payload, _ = self._request("GET", "/v1/me")
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "authorization_missing")

        status, payload, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id="room-b",
            actor_id=XU,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "capability_invalid")
        status, payload, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id="room-a",
            actor_id=LU,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "capability_invalid")

        status, payload, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id="room-a",
            actor_id=XU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["view"]["actor_id"], XU)
        self.assertTrue(payload["view"]["local_synthetic_only"])

    def test_integrity_is_configuration_scoped_not_participant_scoped(self):
        _, credentials = self._provision("room-a")
        status, payload, _ = self._request(
            "GET",
            "/v1/admin/rooms/room-a/integrity",
        )
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "authorization_missing")
        status, payload, _ = self._request(
            "GET",
            "/v1/admin/rooms/room-a/integrity",
            token=credentials[XU],
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "provisioner_invalid")
        status, payload, _ = self._request(
            "GET",
            "/v1/admin/rooms/room-a/integrity",
            token=self.provisioning_token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["integrity"]["ok"])
        self.assertEqual(payload["integrity"]["checked_revisions"], 1)

    def test_command_validation_idempotency_and_stale_revision(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        body = {
            "initiative_id": "initiative-001",
            "decision": "accept",
        }
        status, first, _ = self._command(
            credentials[XU],
            XU,
            "shared-command",
            active["revision"],
            "initiative.decide",
            body,
        )
        self.assertEqual(status, 200)
        self.assertFalse(first["result"]["replayed"])

        status, replay, _ = self._command(
            credentials[XU],
            XU,
            "shared-command",
            active["revision"],
            "initiative.decide",
            body,
        )
        self.assertEqual(status, 200)
        self.assertTrue(replay["result"]["replayed"])
        self.assertEqual(replay["result"]["revision"], first["result"]["revision"])

        status, conflict, _ = self._command(
            credentials[XU],
            XU,
            "shared-command",
            active["revision"],
            "initiative.decide",
            {"initiative_id": "initiative-001", "decision": "decline"},
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict["error"]["code"], "idempotency_conflict")

        status, stale, _ = self._command(
            credentials[LU],
            LU,
            "stale-lu",
            active["revision"],
            "initiative.decide",
            body,
        )
        self.assertEqual(status, 412)
        self.assertEqual(stale["error"]["code"], "stale_revision")
        self.assertEqual(stale["error"]["details"]["current_revision"], 3)

        status, invalid, _ = self._request(
            "POST",
            "/v1/commands",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
            body={
                "command_id": "bad-type",
                "expected_revision": True,
                "action": "initiative.decide",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(invalid["error"]["code"], "expected_revision_invalid")

    def test_request_limits_content_type_and_method_are_explicit(self):
        status, payload, _ = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body_bytes=b"{}",
        )
        self.assertEqual(status, 415)
        self.assertEqual(payload["error"]["code"], "content_type_required")
        status, payload, _ = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body_bytes=b"x" * 70_000,
            raw_headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 413)
        self.assertEqual(payload["error"]["code"], "body_too_large")
        status, payload, headers = self._request("PUT", "/v1/rooms")
        self.assertEqual(status, 405)
        self.assertEqual(payload["error"]["code"], "method_not_allowed")
        self.assertEqual(headers["allow"], "GET, POST")

    def test_revoked_capability_is_immediately_rejected(self):
        _, credentials = self._provision()
        status, payload, _ = self._request(
            "POST",
            "/v1/capability/revoke",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
            body={},
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["revoked"])
        status, payload, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "capability_invalid")
        status, payload, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[LU],
            room_id=ROOM_ID,
            actor_id=LU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["view"]["actor_id"], LU)

    def test_full_flow_and_capabilities_survive_service_restart(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        revision = active["revision"]
        self._stop()
        self._start()

        operations = [
            (XU, "initiative.decide", {
                "initiative_id": "initiative-001",
                "decision": "accept",
            }, False),
            (LU, "initiative.decide", {
                "initiative_id": "initiative-001",
                "decision": "accept",
            }, True),
            (XU, "event.run", {"event_id": EVENT_ID}, False),
            (XU, "negotiation.run", {
                "event_id": EVENT_ID,
                "max_turns": 8,
            }, False),
            (XU, "rules.propose", {"event_id": EVENT_ID}, False),
            (XU, "rule.approve", {"rule_id": "rule-001"}, False),
            (LU, "rule.approve", {"rule_id": "rule-001"}, True),
            (LU, "reenact", {"event_id": EVENT_ID}, True),
            (XU, "lifecycle.complete", {}, False),
            (LU, "lifecycle.complete", {}, True),
            (XU, "lifecycle.archive", {}, False),
        ]
        for index, (actor, action, payload, _) in enumerate(operations, start=1):
            status, response, _ = self._command(
                credentials[actor],
                actor,
                f"flow-{index}",
                revision,
                action,
                payload,
            )
            self.assertEqual(status, 200, response)
            revision = response["result"]["revision"]

        self.assertEqual(revision, 13)
        status, me, _ = self._request(
            "GET",
            "/v1/me",
            token=credentials[LU],
            room_id=ROOM_ID,
            actor_id=LU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(me["view"]["protocol"]["lifecycle_state"], "archived")
        self.assertEqual(me["view"]["room"]["rules"][0]["status"], "confirmed")

        status, history, _ = self._request(
            "GET",
            "/v1/history",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(history["events"]), 13)
        status, snapshot, _ = self._request(
            "GET",
            "/v1/snapshots/9",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            snapshot["snapshot"]["room"]["rules"][0]["status"],
            "confirmed",
        )

        status, admin, _ = self._request(
            "GET",
            f"/v1/admin/rooms/{ROOM_ID}/integrity",
            token=self.provisioning_token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(admin["integrity"]["ok"])
        self.assertEqual(admin["integrity"]["checked_revisions"], 14)

    def test_demo_uses_only_loopback_and_artifacts_contain_no_tokens(self):
        output = Path(self._temp.name) / "demo"
        real_create_connection = socket.create_connection

        def guarded_create_connection(address, *args, **kwargs):
            if address[0] not in {"127.0.0.1", "localhost"}:
                raise AssertionError(f"非回环连接：{address}")
            return real_create_connection(address, *args, **kwargs)

        with patch.object(socket, "create_connection", guarded_create_connection):
            demo, trace = run_scripted_demo(output)
        self.assertTrue(demo["reopened_service"])
        self.assertEqual(demo["external_model_calls"], 0)
        self.assertEqual(demo["final_revision"], 13)
        self.assertEqual(demo["lifecycle_state"], "archived")
        self.assertEqual(demo["rule_status"], "confirmed")
        self.assertEqual(demo["persisted_commands"], 13)
        self.assertTrue(demo["integrity"]["ok"])
        self.assertEqual(trace["command_count"], 13)
        delivered = "\n".join(
            path.read_text(encoding="utf-8")
            for path in output.glob("*.json")
        )
        self.assertNotIn("bearer ", delivered.casefold())
        self.assertFalse(trace["credentials_in_trace"])


if __name__ == "__main__":
    unittest.main()
