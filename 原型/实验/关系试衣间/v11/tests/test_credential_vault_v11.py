"""Tests for the v11 encrypted vault and v10 participant client."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
V7_ROOT = ROOT.parent / "v7"
V10_ROOT = ROOT.parent / "v10"
for path in (ROOT, V7_ROOT, V10_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_leases import LeasePolicy  # noqa: E402
from development_fixture import (  # noqa: E402
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import DurableRelationshipBackend  # noqa: E402
from demo_v11 import run_scripted_demo  # noqa: E402
from lease_api import ApiSettings, make_server  # noqa: E402
from v10_client import (  # noqa: E402
    V10AdminClient,
    V10ClientError,
    V10ParticipantClient,
    V10TransportError,
)
from vault import (  # noqa: E402
    CredentialKey,
    CredentialVaultError,
    LeaseWindow,
    LocalCredentialVault,
    StoredCredential,
    default_vault_path,
    normalize_loopback_url,
)


def token(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()[:43]


class FakeCipher:
    """Reversible test cipher whose output never contains the plaintext."""

    def __init__(self, key: bytes = b"test-key") -> None:
        self.key = key

    def _crypt(self, data: bytes, entropy: bytes) -> bytes:
        output = bytearray()
        counter = 0
        while len(output) < len(data):
            output.extend(
                hashlib.sha256(
                    self.key + entropy + counter.to_bytes(4, "big")
                ).digest()
            )
            counter += 1
        return bytes(left ^ right for left, right in zip(data, output))

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        return b"FAKE" + self._crypt(plaintext, entropy)

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if not ciphertext.startswith(b"FAKE"):
            raise ValueError("bad ciphertext")
        return self._crypt(ciphertext[4:], entropy)


def lease(label: str, expires_at: str = "2026-12-19T13:00:00.000000+00:00") -> LeaseWindow:
    return LeaseWindow(
        f"lease-{hashlib.sha256(label.encode()).hexdigest()[:32]}",
        "2026-12-19T12:00:00.000000+00:00",
        expires_at,
    )


class ManualClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


class CredentialVaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.path = Path(self._temp.name) / "participants.dpapi"
        self.cipher = FakeCipher()
        self.vault = LocalCredentialVault(self.path, cipher=self.cipher)
        self.base_url = "http://127.0.0.1:8772"

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _record(self, actor: str, label: str) -> StoredCredential:
        return StoredCredential(
            CredentialKey(self.base_url, "room-v11", actor),
            token(label),
            lease(f"{label}-lease"),
        )

    def test_url_normalization_accepts_only_explicit_loopback_http(self):
        self.assertEqual(
            normalize_loopback_url("http://127.0.0.1:8772/"),
            "http://127.0.0.1:8772",
        )
        invalid = [
            "https://127.0.0.1:8772",
            "http://localhost:8772",
            "http://192.168.1.7:8772",
            "http://127.0.0.1",
            "http://127.0.0.1:0",
            "http://127.0.0.1:8772/path",
            "http://127.0.0.1:8772/?x=1",
            "http://user:pass@127.0.0.1:8772",
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(CredentialVaultError):
                    normalize_loopback_url(value)

    def test_default_path_is_outside_repository_under_localappdata(self):
        path = default_vault_path({"LOCALAPPDATA": "C:/ExampleLocal"})
        self.assertEqual(
            path,
            Path("C:/ExampleLocal").resolve()
            / "DormAgent"
            / "relationship-fitting-room"
            / "participant-credentials-v1.dpapi",
        )
        with self.assertRaises(CredentialVaultError):
            default_vault_path({})

    def test_store_many_roundtrip_is_atomic_and_hides_plaintext(self):
        first = self._record(XU, "xu-current")
        second = self._record(LU, "lu-current")
        self.vault.store_many([first, second])
        raw = self.path.read_bytes()
        for token_value in (first.token, second.token):
            self.assertNotIn(token_value.encode("utf-8"), raw)
        self.assertNotIn(b"room-v11", raw)
        self.assertEqual(self.vault.read(first.key), first)
        self.assertEqual(self.vault.read(second.key), second)
        self.assertEqual(
            self.vault.list_credentials(),
            [second.key, first.key],
        )
        with self.assertRaises(CredentialVaultError) as duplicate:
            self.vault.store(first)
        self.assertEqual(duplicate.exception.code, "CREDENTIAL_ALREADY_EXISTS")

    def test_rotation_pending_abort_and_promote_are_explicit(self):
        current = self._record(XU, "xu-current")
        self.vault.store(current)
        replacement = token("xu-replacement")
        new_lease = lease(
            "xu-replacement-lease",
            "2026-12-19T13:01:00.000000+00:00",
        )
        pending = self.vault.begin_rotation(
            current.key,
            "rotation-001",
            replacement,
            new_lease,
        )
        self.assertEqual(pending.token, current.token)
        self.assertEqual(pending.pending.intent, "finalize")
        self.assertNotIn(replacement, repr(pending))
        self.assertEqual(
            self.vault.begin_rotation(
                current.key,
                "rotation-001",
                replacement,
                new_lease,
            ),
            pending,
        )
        with self.assertRaises(CredentialVaultError) as second:
            self.vault.begin_rotation(
                current.key,
                "rotation-002",
                token("other"),
                new_lease,
            )
        self.assertEqual(second.exception.code, "ROTATION_PENDING")

        aborting = self.vault.mark_abort(current.key, "rotation-001")
        self.assertEqual(aborting.pending.intent, "abort")
        with self.assertRaises(CredentialVaultError) as conflict:
            self.vault.promote_rotation(current.key, "rotation-001")
        self.assertEqual(conflict.exception.code, "ROTATION_INTENT_CONFLICT")
        cleared = self.vault.clear_pending(
            current.key,
            "rotation-001",
            intent="abort",
        )
        self.assertIsNone(cleared.pending)
        self.assertEqual(cleared.token, current.token)

        self.vault.begin_rotation(
            current.key,
            "rotation-002",
            replacement,
            new_lease,
        )
        promoted = self.vault.promote_rotation(current.key, "rotation-002")
        self.assertEqual(promoted.token, replacement)
        self.assertEqual(promoted.lease, new_lease)
        self.assertIsNone(promoted.pending)

    def test_corruption_wrong_cipher_and_remove_fail_closed(self):
        self.path.write_bytes(b"not-a-dpapi-blob")
        with self.assertRaises(CredentialVaultError):
            self.vault.list_credentials()
        self.path.unlink()
        current = self._record(XU, "xu-current")
        self.vault.store(current)
        wrong = LocalCredentialVault(
            self.path,
            cipher=FakeCipher(b"different-key"),
        )
        with self.assertRaises(CredentialVaultError):
            wrong.read(current.key)
        self.assertTrue(self.vault.remove(current.key))
        self.assertFalse(self.vault.remove(current.key))
        with self.assertRaises(CredentialVaultError) as missing:
            self.vault.read(current.key)
        self.assertEqual(missing.exception.code, "CREDENTIAL_MISSING")

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
    def test_real_windows_dpapi_roundtrip(self):
        real_path = Path(self._temp.name) / "real.dpapi"
        vault = LocalCredentialVault(real_path)
        record = self._record(XU, "real-dpapi")
        vault.store(record)
        raw = real_path.read_bytes()
        self.assertNotIn(record.token.encode("utf-8"), raw)
        reopened = LocalCredentialVault(real_path)
        self.assertEqual(reopened.read(record.key), record)


class V10ClientIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.directory = Path(self._temp.name)
        self.database = self.directory / "api.sqlite3"
        self.vault_path = self.directory / "participants.dpapi"
        self.fixtures = {FIXTURE_KEY: build_durable_room}
        self.provisioning_token = "p" * 48
        self.clock = ManualClock()
        self.server = None
        self.thread = None
        self.port = 0
        self._start()
        self.vault = LocalCredentialVault(
            self.vault_path,
            cipher=FakeCipher(),
        )
        self.admin = V10AdminClient(self._base_url(), self.provisioning_token)
        self.provisioned = self.admin.provision(
            self.vault,
            room_id=ROOM_ID,
            fixture_key=FIXTURE_KEY,
        )

    def tearDown(self) -> None:
        self._stop()
        self._temp.cleanup()

    def _start(self, ttl: int = 3_600) -> None:
        backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.server = make_server(
            backend,
            self.provisioning_token,
            settings=ApiSettings(port=self.port),
            lease_policy=LeasePolicy(ttl_seconds=ttl, clock=self.clock),
        )
        self.port = self.server.server_address[1]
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

    def _base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def _client(self, actor_id: str) -> V10ParticipantClient:
        return V10ParticipantClient(
            self._base_url(),
            ROOM_ID,
            actor_id,
            self.vault,
        )

    def _raw_get_me(
        self,
        credential: StoredCredential,
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.server.server_address[1],
            timeout=5,
        )
        try:
            connection.request(
                "GET",
                "/v1/me",
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {credential.token}",
                    "X-Room-Id": ROOM_ID,
                    "X-Actor-Id": credential.key.actor_id,
                },
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode("utf-8"))
        finally:
            connection.close()

    def _activate(self, clients, revision: int) -> int:
        for index, actor_id in enumerate((XU, LU), start=revision + 1):
            result = clients[actor_id].execute(
                command_id=f"activate-{actor_id}",
                expected_revision=revision,
                action="lifecycle.activate",
            )
            revision = result["revision"]
            self.assertEqual(revision, index)
        return revision

    def test_admin_provision_saves_two_encrypted_credentials(self):
        self.assertEqual(self.provisioned["saved_to_vault"], 2)
        self.assertEqual(self.provisioned["participants"], sorted([XU, LU]))
        raw = self.vault_path.read_bytes()
        for actor_id in (XU, LU):
            record = self.vault.read(
                CredentialKey(self.admin.base_url, ROOM_ID, actor_id)
            )
            self.assertNotIn(record.token.encode("utf-8"), raw)
            client = self._client(actor_id)
            view = client.view()
            self.assertEqual(view["actor_id"], actor_id)
            self.assertEqual(view["revision"], 0)
            lease_history = client.leases()
            self.assertEqual(lease_history["ttl_seconds"], 3_600)
            self.assertEqual(len(lease_history["leases"]), 1)

    def test_prepare_then_reopen_vault_recovers_rotation_and_server_restart(self):
        xu = self._client(XU)
        old = self.vault.read(xu.key)
        prepared = xu.prepare_rotation()
        self.assertTrue(prepared["pending_saved"])
        pending_record = self.vault.read(xu.key)
        self.assertIsNotNone(pending_record.pending)
        self.assertNotIn(
            pending_record.pending.replacement_token.encode("utf-8"),
            self.vault_path.read_bytes(),
        )
        self.assertEqual(xu.view()["actor_id"], XU)

        reopened_vault = LocalCredentialVault(
            self.vault_path,
            cipher=FakeCipher(),
        )
        recovered_client = V10ParticipantClient(
            self._base_url(),
            ROOM_ID,
            XU,
            reopened_vault,
        )
        recovered = recovered_client.recover()
        self.assertTrue(recovered["recovered"])
        self.assertTrue(recovered["old_revoked"])
        self.assertIsNone(
            reopened_vault.read(recovered_client.key).pending
        )
        self.assertNotEqual(
            reopened_vault.read(recovered_client.key).token,
            old.token,
        )
        status, rejected = self._raw_get_me(old)
        self.assertEqual(status, 403, rejected)

        self._stop()
        self._start()
        reopened_again = LocalCredentialVault(
            self.vault_path,
            cipher=FakeCipher(),
        )
        after_restart = V10ParticipantClient(
            self._base_url(),
            ROOM_ID,
            XU,
            reopened_again,
        )
        self.assertEqual(after_restart.view()["actor_id"], XU)

    def test_rotate_method_rotates_and_exposes_sanitized_lease_history(self):
        xu = self._client(XU)
        self.clock.advance(60)
        outcome = xu.rotate()
        self.assertEqual(outcome["status"], "completed")
        self.assertTrue(outcome["old_revoked"])
        self.assertGreater(
            outcome["lease"]["expires_at"],
            "2026-12-19T13:00:00.000000+00:00",
        )
        status = xu.credential_status()
        self.assertIsNone(status["pending_rotation"])
        lease_history = xu.leases()
        self.assertEqual(
            [item["event_type"] for item in lease_history["events"]],
            ["issued", "issued", "retired"],
        )
        delivered = json.dumps(lease_history, ensure_ascii=False)
        record = self.vault.read(xu.key)
        self.assertNotIn(record.token, delivered)

    def test_finalize_response_loss_is_recovered_as_already_completed(self):
        xu = self._client(XU)
        old = self.vault.read(xu.key)
        xu.prepare_rotation()
        original_request = xu._transport.request

        def lose_finalize_response(method, path, **kwargs):
            result = original_request(method, path, **kwargs)
            if path.endswith("/finalize"):
                raise V10TransportError("模拟确认响应丢失")
            return result

        with patch.object(
            xu._transport,
            "request",
            side_effect=lose_finalize_response,
        ):
            with self.assertRaises(V10TransportError):
                xu.finalize_pending()
        self.assertIsNotNone(self.vault.read(xu.key).pending)
        recovered = xu.recover()
        self.assertTrue(recovered["recovered"])
        self.assertTrue(recovered["already_completed"])
        self.assertIsNone(self.vault.read(xu.key).pending)
        status, rejected = self._raw_get_me(old)
        self.assertEqual(status, 403, rejected)
        self.assertEqual(xu.view()["actor_id"], XU)

    def test_abort_response_loss_recovers_and_keeps_old_capability(self):
        xu = self._client(XU)
        old = self.vault.read(xu.key)
        xu.prepare_rotation()
        original_request = xu._transport.request

        def lose_abort_response(method, path, **kwargs):
            result = original_request(method, path, **kwargs)
            if path.endswith("/abort"):
                raise V10TransportError("模拟放弃响应丢失")
            return result

        with patch.object(
            xu._transport,
            "request",
            side_effect=lose_abort_response,
        ):
            with self.assertRaises(V10TransportError):
                xu.request_abort()
        pending = self.vault.read(xu.key).pending
        self.assertIsNotNone(pending)
        self.assertEqual(pending.intent, "abort")
        recovered = xu.recover()
        self.assertTrue(recovered["recovered"])
        self.assertTrue(recovered["already_aborted"])
        self.assertIsNone(self.vault.read(xu.key).pending)
        self.assertEqual(self.vault.read(xu.key).token, old.token)
        self.assertEqual(xu.view()["actor_id"], XU)

    def test_expired_client_error_is_structured_and_cleanup_counts_match(self):
        xu = self._client(XU)
        lu = self._client(LU)
        self.clock.advance(3_600)
        with self.assertRaises(V10ClientError) as expired:
            xu.view()
        self.assertEqual(expired.exception.status, 403)
        self.assertEqual(expired.exception.code, "capability_invalid")
        self.assertIsNotNone(xu.credential_status()["current_lease"])
        self.assertEqual(self.admin.expire_credentials()["expired_count"], 1)
        with self.assertRaises(V10ClientError):
            lu.view()
        self.assertEqual(self.admin.expire_credentials()["expired_count"], 0)

    def test_rotated_clients_complete_protocol_after_service_restart(self):
        clients = {actor_id: self._client(actor_id) for actor_id in (XU, LU)}
        revision = self._activate(clients, 0)
        self.assertEqual(revision, 2)
        rotated = clients[XU].rotate()
        self.assertTrue(rotated["old_revoked"])
        self._stop()
        self._start()
        reopened_vault = LocalCredentialVault(
            self.vault_path,
            cipher=FakeCipher(),
        )
        clients = {
            actor_id: V10ParticipantClient(
                self._base_url(),
                ROOM_ID,
                actor_id,
                reopened_vault,
            )
            for actor_id in (XU, LU)
        }
        operations = [
            (XU, "initiative.decide", {
                "initiative_id": "initiative-001",
                "decision": "accept",
            }),
            (LU, "initiative.decide", {
                "initiative_id": "initiative-001",
                "decision": "accept",
            }),
            (XU, "event.run", {"event_id": EVENT_ID}),
            (XU, "negotiation.run", {
                "event_id": EVENT_ID,
                "max_turns": 8,
            }),
            (XU, "rules.propose", {"event_id": EVENT_ID}),
            (XU, "rule.approve", {"rule_id": "rule-001"}),
            (LU, "rule.approve", {"rule_id": "rule-001"}),
            (LU, "reenact", {"event_id": EVENT_ID}),
            (XU, "lifecycle.complete", {}),
            (LU, "lifecycle.complete", {}),
            (XU, "lifecycle.archive", {}),
        ]
        for index, (actor_id, action, payload) in enumerate(operations, start=1):
            result = clients[actor_id].execute(
                command_id=f"v11-flow-{index}",
                expected_revision=revision,
                action=action,
                payload=payload,
            )
            revision = result["revision"]
        self.assertEqual(revision, 13)
        final_view = clients[LU].view()
        self.assertEqual(final_view["protocol"]["lifecycle_state"], "archived")
        integrity = self.admin.integrity(ROOM_ID)
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["checked_revisions"], 14)
        self.assertEqual(integrity["checked_events"], 13)

    def test_client_rejects_non_loopback_before_reading_a_secret(self):
        with self.assertRaises(CredentialVaultError):
            V10ParticipantClient(
                "http://192.168.1.7:8772",
                ROOM_ID,
                XU,
                self.vault,
            )

    def test_demo_uses_dpapi_recovery_and_removes_vault_file(self):
        output = Path(self._temp.name) / "demo"
        real_create_connection = socket.create_connection

        def guarded_create_connection(address, *args, **kwargs):
            if address[0] not in {"127.0.0.1", "localhost"}:
                raise AssertionError(f"非回环连接：{address}")
            return real_create_connection(address, *args, **kwargs)

        with patch.object(socket, "create_connection", guarded_create_connection):
            demo, trace = run_scripted_demo(output)
        self.assertTrue(demo["dpapi_current_user"])
        self.assertFalse(demo["vault_plaintext_tokens_present"])
        self.assertTrue(demo["vault_deleted_after_demo"])
        self.assertTrue(demo["rotation_recovered_after_vault_reopen"])
        self.assertTrue(demo["rotation_old_revoked"])
        self.assertTrue(demo["reopened_service"])
        self.assertIsNone(demo["pending_rotation_after_recovery"])
        self.assertEqual(demo["lease_count_for_xu"], 2)
        self.assertEqual(
            demo["lease_event_types"],
            ["issued", "issued", "retired"],
        )
        self.assertEqual(demo["final_revision"], 13)
        self.assertEqual(demo["lifecycle_state"], "archived")
        self.assertTrue(demo["integrity"]["ok"])
        self.assertEqual(trace["command_count"], 13)
        self.assertEqual(trace["credential_operations"], 2)
        self.assertFalse(trace["credentials_in_trace"])
        self.assertEqual(list(output.glob("*.dpapi")), [])
        delivered = "\n".join(
            path.read_text(encoding="utf-8")
            for path in output.glob("*.json")
        )
        self.assertNotIn("bearer ", delivered.casefold())


if __name__ == "__main__":
    unittest.main()
