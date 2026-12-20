"""Integration tests for the v12 API-backed v3 session adapter."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V12_ROOT = HERE.parent
PROJECT_ROOT = V12_ROOT.parents[3]
for path in (
    V12_ROOT,
    V12_ROOT.parent / "v10",
    V12_ROOT.parent / "v11",
    V12_ROOT.parent / "v7",
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_leases import LeasePolicy  # noqa: E402
from development_fixture import FIXTURE_KEY, build_durable_room  # noqa: E402
from durable_backend import DurableRelationshipBackend  # noqa: E402
from lease_api import ApiSettings, make_server  # noqa: E402
from session_adapter import (  # noqa: E402
    ACTORS,
    ApiRehearsalSession,
    ApiSessionError,
)
from v10_client import V10AdminClient, V10TransportError  # noqa: E402
from vault import LocalCredentialVault  # noqa: E402


XU, LU = ACTORS


class ManualClock:
    def __init__(self) -> None:
        from datetime import datetime, timezone

        self.current = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.current


class ApiSessionAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "v12.sqlite3"
        self.vault_path = self.root / "v12.dpapi"
        self.token = secrets.token_urlsafe(32)
        self.clock = ManualClock()
        self.server = None
        self.thread = None
        self.port = 0
        self._start_api(0)
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.vault = LocalCredentialVault(self.vault_path)

    def tearDown(self) -> None:
        self._stop_api()
        self.temp.cleanup()

    def _start_api(self, port: int) -> None:
        backend = DurableRelationshipBackend(
            self.database,
            {FIXTURE_KEY: build_durable_room},
        )
        server = make_server(
            backend,
            self.token,
            settings=ApiSettings(port=port),
            lease_policy=LeasePolicy(ttl_seconds=3_600, clock=self.clock),
        )
        actual_port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.server = server
        self.thread = thread
        self.port = actual_port

    def _stop_api(self) -> None:
        if self.server is None:
            return
        self.server.shutdown()
        self.server.server_close()
        assert self.thread is not None
        self.thread.join(timeout=5)
        self.assertFalse(self.thread.is_alive())
        self.server = None
        self.thread = None

    def _session(
        self,
        room_id: str,
        *,
        auto_provision: bool,
    ) -> ApiRehearsalSession:
        admin = V10AdminClient(self.base_url, self.token)
        return ApiRehearsalSession(
            base_url=self.base_url,
            room_id=room_id,
            vault=self.vault,
            admin=admin,
            fixture_key=FIXTURE_KEY,
            auto_provision=auto_provision,
        )

    def test_full_persistent_flow_and_service_restart(self) -> None:
        room_id = "v12-full-flow"
        session = self._session(room_id, auto_provision=True)
        initial = session.view(XU)
        self.assertEqual(initial["stage"]["id"], "initiative")
        self.assertEqual([role["id"] for role in initial["roles"]], list(ACTORS))
        self.assertEqual(
            [role["name"] for role in initial["roles"]],
            ["许（合成）", "陆（合成）"],
        )
        self.assertEqual(initial["events"], [
            {
                "event_id": "v6-common-power-strip",
                "title": "工作日晚间公共插线板",
                "description": initial["events"][0]["description"],
                "participants": [XU, LU],
            }
        ])

        after_xu = session.perform(XU, "decide_initiative", {"decision": "accept"})
        self.assertEqual(after_xu["stage"]["id"], "initiative")
        self.assertEqual(
            [(vote["actor"], vote["decision"]) for vote in after_xu["initiative"]["votes"]],
            [(XU, "accept")],
        )
        after_lu = session.perform(
            LU,
            "decide_initiative",
            {"decision": "accept", "note": "同意只在合成环境里演练"},
        )
        self.assertEqual(after_lu["stage"]["id"], "ready_first")
        self.assertEqual(after_lu["initiative"]["status"], "accepted")
        self.assertEqual(
            {vote["actor"] for vote in after_lu["initiative"]["votes"]},
            set(ACTORS),
        )

        event_id = after_lu["events"][0]["event_id"]
        after_event = session.perform(XU, "run_event", {"event_id": event_id})
        self.assertEqual(after_event["stage"]["id"], "ready_negotiation")
        after_negotiation = session.perform(
            XU,
            "run_negotiation",
            {"event_id": event_id},
        )
        self.assertEqual(after_negotiation["stage"]["id"], "ready_rules")
        self.assertTrue(after_negotiation["messages"])

        after_rules = session.perform(XU, "propose_rules")
        self.assertEqual(after_rules["stage"]["id"], "rule_review")
        self.assertEqual(after_rules["counts"]["rules_total"], 1)
        rule_id = after_rules["rules"][0]["rule_id"]
        session.perform(XU, "approve_rule", {"rule_id": rule_id, "note": "许确认"})
        confirmed = session.perform(
            LU,
            "approve_rule",
            {"rule_id": rule_id, "note": "陆确认"},
        )
        self.assertEqual(confirmed["stage"]["id"], "ready_reenact")
        self.assertEqual(confirmed["counts"]["confirmed_rules"], 1)
        final = session.perform(LU, "re_enact", {"event_id": event_id})
        self.assertEqual(final["stage"]["id"], "manual")
        self.assertEqual(final["status"], "active")
        self.assertEqual(len(final["manual"]["confirmed_rules"]), 1)
        self.assertEqual(final["core"]["external_model_calls"], 0)

        serialized = json.dumps(final, ensure_ascii=False)
        self.assertNotIn("Bearer", serialized)
        self.assertNotIn("token", serialized.lower())
        self.assertNotIn("lin-p1", serialized)
        self.assertNotIn("zhou-p1", serialized)

        self._stop_api()
        self._start_api(self.port)
        resumed = self._session(room_id, auto_provision=False)
        resumed_view = resumed.view(LU)
        self.assertEqual(resumed_view["stage"]["id"], "manual")
        self.assertEqual(resumed_view["revision"], final["revision"])
        self.assertEqual(resumed_view["manual"], final["manual"])

        integrity = V10AdminClient(self.base_url, self.token).integrity(room_id)
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["checked_revisions"], final["revision"] + 1)
        self.assertEqual(integrity["checked_events"], final["revision"])

    def test_decline_ends_only_that_room_and_survives_reopen(self) -> None:
        room_id = "v12-decline"
        session = self._session(room_id, auto_provision=True)
        declined = session.perform(
            XU,
            "decide_initiative",
            {"decision": "decline", "note": "这次不参加"},
        )
        self.assertEqual(declined["status"], "active")
        self.assertEqual(declined["stage"]["id"], "declined")
        self.assertIn("这次不参加", declined["exit"]["reason"])
        with self.assertRaises(PermissionError):
            session.perform(LU, "run_event", {"event_id": "v6-common-power-strip"})

        reopened = self._session(room_id, auto_provision=False)
        self.assertEqual(reopened.view(LU)["stage"]["id"], "declined")

    def test_reset_provisions_new_room_and_preserves_old_history(self) -> None:
        original_room = "v12-reset-origin"
        session = self._session(original_room, auto_provision=True)
        session.perform(XU, "decide_initiative", {"decision": "accept"})
        fresh = session.perform(XU, "reset")
        self.assertNotEqual(session.current_room_id, original_room)
        self.assertEqual(fresh["stage"]["id"], "initiative")
        self.assertEqual(fresh["initiative"]["votes"], [])
        self.assertEqual(fresh["revision"], 0)
        self.assertEqual(len(self.vault.list_credentials()), 4)

        old = self._session(original_room, auto_provision=False)
        old_view = old.view(XU)
        self.assertEqual(old_view["stage"]["id"], "initiative")
        self.assertEqual(len(old_view["initiative"]["votes"]), 1)
        admin = V10AdminClient(self.base_url, self.token)
        self.assertTrue(admin.integrity(original_room)["ok"])
        self.assertTrue(admin.integrity(session.current_room_id)["ok"])

    def test_unknown_actor_and_externally_paused_room_fail_closed(self) -> None:
        room_id = "v12-fail-closed"
        session = self._session(room_id, auto_provision=True)
        with self.assertRaises(PermissionError):
            session.view("synthetic-lin")

        from durable_backend import ActorCapability
        from vault import CredentialKey

        capabilities = {}
        for actor in ACTORS:
            record = self.vault.read(CredentialKey(self.base_url, room_id, actor))
            capabilities[actor] = ActorCapability(room_id, actor, record.token)
        backend = self.server.application.backend
        backend.execute(
            capabilities[XU],
            command_id="pause-setup-xu",
            expected_revision=0,
            action="lifecycle.activate",
            payload={},
        )
        backend.execute(
            capabilities[LU],
            command_id="pause-setup-lu",
            expected_revision=1,
            action="lifecycle.activate",
            payload={},
        )
        backend.execute(
            capabilities[XU],
            command_id="pause-external",
            expected_revision=2,
            action="lifecycle.pause",
            payload={"reason": "另一个受控客户端暂停"},
        )
        with self.assertRaises(ApiSessionError) as caught:
            session.view(XU)
        self.assertEqual(caught.exception.code, "SESSION_PAUSED_UNSUPPORTED")

    def test_lost_command_response_replays_same_command_before_next_view(self) -> None:
        room_id = "v12-lost-response"
        session = self._session(room_id, auto_provision=True)
        real_client = session._clients[XU]

        class DropCommittedResponse:
            def __init__(self, wrapped):
                self.wrapped = wrapped
                self.dropped = False

            def execute(self, **kwargs):
                result = self.wrapped.execute(**kwargs)
                if not self.dropped:
                    self.dropped = True
                    raise V10TransportError("test dropped response after commit")
                return result

            def view(self):
                return self.wrapped.view()

        wrapper = DropCommittedResponse(real_client)
        session._clients[XU] = wrapper
        with self.assertRaises(ApiSessionError) as caught:
            session.perform(XU, "decide_initiative", {"decision": "accept"})
        self.assertEqual(caught.exception.code, "SESSION_TRANSPORT_UNCERTAIN")
        self.assertIsNotNone(session._pending)

        recovered = session.view(XU)
        self.assertIsNone(session._pending)
        self.assertEqual(recovered["revision"], 1)
        self.assertEqual(
            [(vote["actor"], vote["decision"]) for vote in recovered["initiative"]["votes"]],
            [(XU, "accept")],
        )
        from durable_backend import ActorCapability
        from vault import CredentialKey

        record = self.vault.read(CredentialKey(self.base_url, room_id, XU))
        history = self.server.application.backend.history(
            ActorCapability(room_id, XU, record.token),
        )
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["revision"], 1)
        self.assertEqual(history[0]["event_type"], "lifecycle.activate")


if __name__ == "__main__":
    unittest.main()
