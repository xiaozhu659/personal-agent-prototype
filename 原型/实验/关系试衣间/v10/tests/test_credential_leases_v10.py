"""Tests for absolute participant-capability leases and their loopback API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
V7_ROOT = ROOT.parent / "v7"
V9_ROOT = ROOT.parent / "v9"
for path in (ROOT, V7_ROOT, V9_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_leases import (  # noqa: E402
    CredentialLeaseError,
    CredentialLeaseService,
    LeasePolicy,
)
from credential_lifecycle import CredentialLifecycleService  # noqa: E402
from demo_v10 import run_scripted_demo  # noqa: E402
from development_fixture import (  # noqa: E402
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import (  # noqa: E402
    ActorCapability,
    CapabilityError,
    DurableRelationshipBackend,
)
from lease_api import make_server  # noqa: E402


class ManualClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


class CredentialLeaseServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.database = Path(self._temp.name) / "leases.sqlite3"
        self.backend = DurableRelationshipBackend(
            self.database,
            {FIXTURE_KEY: build_durable_room},
        )
        provisioned = self.backend.create_room("room-a", FIXTURE_KEY)
        self.credentials = {
            item.actor_id: item for item in provisioned.capabilities
        }
        self.clock = ManualClock()
        self.policy = LeasePolicy(ttl_seconds=3_600, clock=self.clock)
        self.leases = CredentialLeaseService(self.backend, self.policy)
        self.lifecycle = CredentialLifecycleService(self.backend)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _query(self, sql: str, parameters: tuple[object, ...] = ()) -> list[sqlite3.Row]:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        try:
            return connection.execute(sql, parameters).fetchall()
        finally:
            connection.close()

    def _register_all(self):
        return self.leases.register_many(list(self.credentials.values()))

    def test_policy_rejects_invalid_ttl_and_naive_clock_results(self):
        for ttl in (0, -1, True, 2_592_001, "3600"):
            with self.subTest(ttl=ttl):
                with self.assertRaises(ValueError):
                    CredentialLeaseService(
                        self.backend,
                        LeasePolicy(ttl_seconds=ttl),  # type: ignore[arg-type]
                    )
        naive = LeasePolicy(
            clock=lambda: datetime(2026, 12, 19, 12, 0),  # type: ignore[arg-type]
        )
        service = CredentialLeaseService(self.backend, naive)
        with self.assertRaises(CredentialLeaseError) as raised:
            service.register(self.credentials[XU])
        self.assertIn("时区", str(raised.exception))

    def test_registration_sets_absolute_expiry_and_stores_no_plaintext(self):
        summaries = self._register_all()
        self.assertEqual(len(summaries), 2)
        self.assertEqual(
            {item.actor_id for item in summaries},
            {XU, LU},
        )
        self.assertTrue(
            all(
                item.issued_at == "2026-12-19T12:00:00.000000+00:00"
                and item.expires_at == "2026-12-19T13:00:00.000000+00:00"
                for item in summaries
            )
        )
        raw_database = self.database.read_bytes()
        for capability in self.credentials.values():
            self.assertNotIn(capability.token.encode("utf-8"), raw_database)
            digest = hashlib.sha256(capability.token.encode("utf-8")).hexdigest()
            row = self._query(
                "SELECT token_hash FROM credential_leases WHERE token_hash=?",
                (digest,),
            )
            self.assertEqual(len(row), 1)
        self.assertEqual(
            [row["event_type"] for row in self._query(
                "SELECT event_type FROM credential_lease_events ORDER BY event_seq"
            )],
            ["issued", "issued"],
        )

    def test_active_until_exact_expiry_then_auto_revokes_once(self):
        summaries = self._register_all()
        self.leases.require_active(self.credentials[XU])
        self.clock.advance(3_599)
        self.leases.require_active(self.credentials[XU])

        self.clock.advance(1)
        with self.assertRaises(CapabilityError):
            self.leases.require_active(self.credentials[XU])
        with self.assertRaises(CapabilityError):
            self.backend.view(self.credentials[XU])
        with self.assertRaises(CapabilityError):
            self.leases.require_active(self.credentials[XU])

        # Xu was already retired by the failed access; only Lu remains due.
        lu_lease = next(item for item in summaries if item.actor_id == LU)
        self.assertEqual(self.leases.cleanup_expired(), [lu_lease.lease_id])
        digest = hashlib.sha256(self.credentials[XU].token.encode("utf-8")).hexdigest()
        lease = self._query(
            """
            SELECT retired_at, retirement_reason
            FROM credential_leases WHERE token_hash=?
            """,
            (digest,),
        )[0]
        self.assertEqual(lease["retired_at"], "2026-12-19T13:00:00.000000+00:00")
        self.assertEqual(lease["retirement_reason"], "expired")
        expired_events = self._query(
            """
            SELECT e.event_type
            FROM credential_lease_events e
            JOIN credential_leases l ON l.lease_id=e.lease_id
            WHERE l.token_hash=? AND e.event_type='expired'
            """,
            (digest,),
        )
        self.assertEqual(len(expired_events), 1)

    def test_cleanup_expires_all_due_leases_and_is_idempotent(self):
        summaries = self._register_all()
        self.assertEqual(self.leases.cleanup_expired(), [])
        self.clock.advance(3_600)
        expired = self.leases.cleanup_expired()
        self.assertCountEqual(expired, [item.lease_id for item in summaries])
        self.assertEqual(self.leases.cleanup_expired(), [])
        for capability in self.credentials.values():
            with self.assertRaises(CapabilityError):
                self.backend.view(capability)
        reasons = self._query(
            "SELECT retirement_reason FROM credential_leases ORDER BY lease_id"
        )
        self.assertEqual(
            [row["retirement_reason"] for row in reasons],
            ["expired", "expired"],
        )
        self.assertEqual(
            self._query(
                """
                SELECT COUNT(*) AS count
                FROM credential_lease_events
                WHERE event_type='expired'
                """
            )[0]["count"],
            2,
        )

    def test_expiry_does_not_change_room_revision_or_hash_chain(self):
        self._register_all()
        before = self.backend.view(self.credentials[XU])
        integrity_before = self.backend.verify_integrity("room-a")
        self.clock.advance(3_600)
        self.assertEqual(len(self.leases.cleanup_expired()), 2)
        integrity_after = self.backend.verify_integrity("room-a")
        self.assertEqual(integrity_after, integrity_before)
        self.assertTrue(integrity_after.ok)
        self.assertEqual(integrity_after.checked_revisions, 1)
        self.assertEqual(integrity_after.checked_events, 0)
        self.assertEqual(before["revision"], 0)

    def test_rotation_replacement_receives_full_new_lease_term(self):
        self._register_all()
        old = self.credentials[XU]
        self.clock.advance(60)
        issue = self.lifecycle.prepare(old)
        replacement = ActorCapability("room-a", XU, issue.replacement_token)
        summary = self.leases.register(replacement)
        self.assertEqual(
            summary.expires_at,
            "2026-12-19T13:01:00.000000+00:00",
        )
        self.leases.require_active(old)
        self.leases.require_active(replacement)

        outcome = self.lifecycle.finalize(issue.rotation_id, replacement)
        self.assertTrue(outcome.old_revoked)
        retired = self.leases.reconcile_revoked()
        self.assertEqual(len(retired), 1)
        with self.assertRaises(CapabilityError):
            self.backend.view(old)
        self.leases.require_active(replacement)

        self.clock.advance(3_599)
        self.leases.require_active(replacement)
        self.clock.advance(1)
        with self.assertRaises(CapabilityError):
            self.leases.require_active(replacement)
        history = self._query(
            """
            SELECT retirement_reason, expires_at
            FROM credential_leases
            WHERE actor_id=? ORDER BY issued_at, lease_id
            """,
            (XU,),
        )
        self.assertEqual(len(history), 2)
        self.assertEqual(
            {row["retirement_reason"] for row in history},
            {"capability_revoked", "expired"},
        )

    def test_abort_retires_only_replacement_lease(self):
        self._register_all()
        old = self.credentials[XU]
        self.clock.advance(30)
        issue = self.lifecycle.prepare(old)
        replacement = ActorCapability("room-a", XU, issue.replacement_token)
        replacement_summary = self.leases.register(replacement)
        outcome = self.lifecycle.abort(issue.rotation_id, replacement)
        self.assertEqual(outcome.status, "aborted")
        retired = self.leases.reconcile_revoked()
        self.assertEqual(retired, [replacement_summary.lease_id])
        self.leases.require_active(old)
        with self.assertRaises(CapabilityError):
            self.backend.view(replacement)
        history = self.leases.history(old)
        replacement_row = next(
            item for item in history["leases"]
            if item["lease_id"] == replacement_summary.lease_id
        )
        self.assertEqual(
            replacement_row["retirement_reason"],
            "capability_revoked",
        )

    def test_reconcile_external_revocation_is_idempotent(self):
        summary = self.leases.register(self.credentials[XU])
        self.backend.revoke_capability(self.credentials[XU])
        self.assertEqual(self.leases.reconcile_revoked(), [summary.lease_id])
        self.assertEqual(self.leases.reconcile_revoked(), [])
        row = self._query(
            """
            SELECT retirement_reason, retired_at
            FROM credential_leases WHERE lease_id=?
            """,
            (summary.lease_id,),
        )[0]
        self.assertEqual(row["retirement_reason"], "capability_revoked")
        self.assertIsNotNone(row["retired_at"])


class LeaseApiV10Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.database = Path(self._temp.name) / "api.sqlite3"
        self.fixtures = {FIXTURE_KEY: build_durable_room}
        self.backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.provisioning_token = "p" * 48
        self.clock = ManualClock()
        self.server = None
        self.thread = None

    def tearDown(self) -> None:
        self._stop()
        self._temp.cleanup()

    def _start(self, ttl: int = 3_600) -> None:
        backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.server = make_server(
            backend,
            self.provisioning_token,
            lease_policy=LeasePolicy(ttl_seconds=ttl, clock=self.clock),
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

    def _provision(self, room_id: str = ROOM_ID):
        status, response = self._request(
            "POST",
            "/v1/rooms",
            token=self.provisioning_token,
            body={"room_id": room_id, "fixture_key": FIXTURE_KEY},
        )
        self.assertEqual(status, 201, response)
        provisioned = response["provisioned"]
        credentials = {
            item["actor_id"]: item["token"]
            for item in provisioned["capabilities"]
        }
        return provisioned, credentials

    def _cleanup(self):
        return self._request(
            "POST",
            "/v1/admin/credentials/expire",
            token=self.provisioning_token,
            body={},
        )

    def test_legacy_capability_without_lease_fails_closed(self):
        provisioned = self.backend.create_room(ROOM_ID, FIXTURE_KEY)
        credential = next(
            item for item in provisioned.capabilities
            if item.actor_id == XU
        )
        self._start()
        status, response = self._request(
            "GET",
            "/v1/me",
            token=credential.token,
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 403)
        self.assertEqual(response["error"]["code"], "capability_invalid")
        with self.assertRaises(CapabilityError):
            self.backend.view(credential)

    def test_provision_returns_both_leases_and_history_hides_tokens(self):
        self._start()
        provisioned, credentials = self._provision()
        self.assertEqual(provisioned["lease_ttl_seconds"], 3_600)
        self.assertEqual(len(provisioned["leases"]), 2)
        self.assertTrue(
            all(
                item["expires_at"] == "2026-12-19T13:00:00.000000+00:00"
                for item in provisioned["leases"]
            )
        )
        status, history = self._request(
            "GET",
            "/v1/capability/leases",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, history)
        self.assertEqual(history["ttl_seconds"], 3_600)
        self.assertEqual(len(history["leases"]), 1)
        self.assertEqual(
            [item["event_type"] for item in history["events"]],
            ["issued"],
        )
        delivered = json.dumps(history, ensure_ascii=False)
        for token in credentials.values():
            self.assertNotIn(token, delivered)

    def test_expired_access_is_rejected_and_cleanup_is_idempotent(self):
        self._start()
        _, credentials = self._provision()
        self.clock.advance(3_600)
        status, expired = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 403, expired)
        self.assertEqual(expired["error"]["code"], "capability_invalid")
        status, cleanup = self._cleanup()
        self.assertEqual(status, 200, cleanup)
        self.assertEqual(cleanup["expired_count"], 1)
        status, second = self._cleanup()
        self.assertEqual(status, 200, second)
        self.assertEqual(second["expired_count"], 0)
        status, expired_lu = self._request(
            "GET",
            "/v1/me",
            token=credentials[LU],
            room_id=ROOM_ID,
            actor_id=LU,
        )
        self.assertEqual(status, 403, expired_lu)

    def test_admin_cleanup_expires_all_due_leases_and_requires_provisioner(self):
        self._start()
        _, credentials = self._provision()
        status, forbidden = self._request(
            "POST",
            "/v1/admin/credentials/expire",
            token=credentials[XU],
            body={},
        )
        self.assertEqual(status, 403, forbidden)
        self.assertEqual(forbidden["error"]["code"], "provisioner_invalid")
        self.clock.advance(3_600)
        status, cleanup = self._cleanup()
        self.assertEqual(status, 200, cleanup)
        self.assertEqual(cleanup["expired_count"], 2)
        self.assertEqual(len(cleanup["expired_lease_ids"]), 2)
        status, second = self._cleanup()
        self.assertEqual(status, 200, second)
        self.assertEqual(second["expired_count"], 0)

    def test_http_rotation_extends_lease_and_retires_old_lease(self):
        self._start()
        provisioned, credentials = self._provision()
        initial = next(
            item for item in provisioned["leases"]
            if item["actor_id"] == XU
        )
        self.clock.advance(60)
        status, prepared = self._request(
            "POST",
            "/v1/capability/rotations/prepare",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
            body={},
        )
        self.assertEqual(status, 201, prepared)
        rotation = prepared["rotation"]
        self.assertEqual(
            rotation["lease"]["expires_at"],
            "2026-12-19T13:01:00.000000+00:00",
        )
        self.assertGreater(
            rotation["lease"]["expires_at"],
            initial["expires_at"],
        )
        replacement = rotation["replacement_token"]
        status, old_me = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, old_me)

        status, finalized = self._request(
            "POST",
            "/v1/capability/rotations/finalize",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
            body={"rotation_id": rotation["rotation_id"]},
        )
        self.assertEqual(status, 200, finalized)
        self.assertTrue(finalized["rotation"]["old_revoked"])
        status, old_after = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 403, old_after)
        status, history = self._request(
            "GET",
            "/v1/capability/leases",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, history)
        self.assertEqual(
            [item["event_type"] for item in history["events"]],
            ["issued", "issued", "retired"],
        )
        self.assertEqual(
            sorted(
                item["retirement_reason"] or ""
                for item in history["leases"]
            ),
            ["", "capability_revoked"],
        )
        self.clock.advance(3_599)
        status, still_active = self._request(
            "GET",
            "/v1/me",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, still_active)
        self.clock.advance(1)
        status, just_expired = self._request(
            "GET",
            "/v1/me",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 403, just_expired)

    def test_http_abort_retires_replacement_and_retry_is_idempotent(self):
        self._start()
        _, credentials = self._provision()
        status, prepared = self._request(
            "POST",
            "/v1/capability/rotations/prepare",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
            body={},
        )
        self.assertEqual(status, 201, prepared)
        rotation = prepared["rotation"]
        replacement = rotation["replacement_token"]
        status, aborted = self._request(
            "POST",
            "/v1/capability/rotations/abort",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
            body={"rotation_id": rotation["rotation_id"]},
        )
        self.assertEqual(status, 200, aborted)
        self.assertEqual(aborted["rotation"]["status"], "aborted")
        status, retried = self._request(
            "POST",
            "/v1/capability/rotations/abort",
            token=replacement,
            room_id=ROOM_ID,
            actor_id=XU,
            body={"rotation_id": rotation["rotation_id"]},
        )
        self.assertEqual(status, 200, retried)
        self.assertTrue(retried["rotation"]["already_aborted"])
        status, old_me = self._request(
            "GET",
            "/v1/me",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, old_me)
        status, history = self._request(
            "GET",
            "/v1/capability/leases",
            token=credentials[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        self.assertEqual(status, 200, history)
        replacement_lease = next(
            item for item in history["leases"]
            if item["lease_id"] == rotation["lease"]["lease_id"]
        )
        self.assertEqual(
            replacement_lease["retirement_reason"],
            "capability_revoked",
        )
        self.assertEqual(
            [item["event_type"] for item in history["events"]],
            ["issued", "issued", "retired"],
        )

    def test_demo_rotates_restarts_expires_and_writes_no_credentials(self):
        output = Path(self._temp.name) / "demo"
        real_create_connection = socket.create_connection

        def guarded_create_connection(address, *args, **kwargs):
            if address[0] not in {"127.0.0.1", "localhost"}:
                raise AssertionError(f"非回环连接：{address}")
            return real_create_connection(address, *args, **kwargs)

        with patch.object(socket, "create_connection", guarded_create_connection):
            demo, trace = run_scripted_demo(output)
        self.assertTrue(demo["reopened_service"])
        self.assertTrue(demo["rotation_extended_expiry"])
        self.assertEqual(demo["final_revision"], 13)
        self.assertEqual(demo["lifecycle_state"], "archived")
        self.assertEqual(demo["lease_count_for_xu"], 2)
        self.assertEqual(
            demo["lease_event_types"],
            ["issued", "issued", "retired"],
        )
        self.assertEqual(demo["expired_token_status"], "capability_invalid")
        self.assertEqual(demo["first_cleanup_count"], 0)
        self.assertEqual(demo["expired_cleanup_count"], 1)
        self.assertEqual(demo["second_cleanup_count"], 0)
        self.assertTrue(demo["integrity"]["ok"])
        self.assertEqual(trace["command_count"], 13)
        self.assertEqual(trace["rotation_request_count"], 2)
        self.assertEqual(trace["expiry_cleanup_requests"], 2)
        delivered = "\n".join(
            path.read_text(encoding="utf-8")
            for path in output.glob("*.json")
        )
        self.assertNotIn("bearer ", delivered.casefold())
        self.assertFalse(trace["credentials_in_trace"])


if __name__ == "__main__":
    unittest.main()
