"""Workspace recovery and lifecycle integration tests for v13."""

from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest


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

from runtime import V13Runtime  # noqa: E402
from session_adapter import ACTORS  # noqa: E402
from workspace_state import (  # noqa: E402
    LocalWorkspaceState,
    SCHEMA,
    WorkspaceStateError,
    database_scope,
    default_workspace_state_path,
)


XU, LU = ACTORS


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class WorkspaceStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "workspace.json"
        self.state = LocalWorkspaceState(self.path)
        self.scope = database_scope(self.root / "one.sqlite3")
        self.other_scope = database_scope(self.root / "two.sqlite3")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_default_location_is_outside_repository(self) -> None:
        local = self.root / "local"
        path = default_workspace_state_path({"LOCALAPPDATA": str(local)})
        self.assertEqual(path, local.resolve() / "DormAgent" / "relationship-fitting-room" / "workspace-state-v1.json")
        self.assertNotIn("原型", str(path))
        with self.assertRaises(WorkspaceStateError) as caught:
            default_workspace_state_path({})
        self.assertEqual(caught.exception.code, "WORKSPACE_PATH_UNAVAILABLE")

    def test_room_and_port_are_scoped_and_contain_no_secret(self) -> None:
        self.state.set_active_room(self.scope, "room-one", api_port=43_210)
        self.state.set_active_room(self.other_scope, "room-two", api_port=43_211)
        reopened = LocalWorkspaceState(self.path)
        self.assertEqual(
            reopened.active_entry(self.scope)["room_id"],
            "room-one",
        )
        self.assertEqual(reopened.active_entry(self.scope)["api_port"], 43_210)
        self.assertEqual(reopened.active_entry(self.other_scope)["room_id"], "room-two")
        self.assertNotEqual(
            reopened.active_entry(self.scope)["updated_at"],
            "",
        )
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn("Bearer", raw)
        self.assertNotIn("participant-credentials", raw)
        self.assertTrue(reopened.clear_active_room(self.scope))
        self.assertIsNone(reopened.active_room(self.scope))
        self.assertEqual(reopened.active_room(self.other_scope), "room-two")

    def test_corrupt_state_fails_closed(self) -> None:
        valid_entry = {
            "room_id": "room-one",
            "api_port": 43_210,
            "updated_at": "2026-12-19T12:00:00+00:00",
        }
        payload = {
            "schema": SCHEMA,
            "rooms": {self.scope: valid_entry},
        }
        cases = [
            ("invalid-json", "{"),
            ("wrong-schema", json.dumps({**payload, "schema": "wrong"})),
            (
                "naive-time",
                json.dumps(
                    {
                        "schema": SCHEMA,
                        "rooms": {
                            self.scope: {
                                **valid_entry,
                                "updated_at": "2026-12-19T12:00:00",
                            }
                        },
                    }
                ),
            ),
            (
                "invalid-port",
                json.dumps(
                    {
                        "schema": SCHEMA,
                        "rooms": {
                            self.scope: {
                                **valid_entry,
                                "api_port": True,
                            }
                        },
                    }
                ),
            ),
            (
                "invalid-room",
                json.dumps(
                    {
                        "schema": SCHEMA,
                        "rooms": {
                            self.scope: {
                                **valid_entry,
                                "room_id": "../escape",
                            }
                        },
                    }
                ),
            ),
        ]
        for label, text in cases:
            with self.subTest(label=label):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(WorkspaceStateError) as caught:
                    self.state.active_entry(self.scope)
                self.assertEqual(caught.exception.code, "WORKSPACE_STATE_CORRUPT")


class RuntimeLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "service.sqlite3"
        self.vault = self.root / "service.dpapi"
        self.workspace = self.root / "workspace.json"
        self.token = secrets.token_urlsafe(32)
        self.runtime: V13Runtime | None = None

    def tearDown(self) -> None:
        self._close_runtime()
        self.temp.cleanup()

    def _open_runtime(
        self,
        *,
        room_id: str | None = None,
        api_port: int | None = None,
    ) -> V13Runtime:
        if self.runtime is not None:
            self.runtime.close()
            self.runtime = None
        self.runtime = V13Runtime(
            database=self.database,
            vault_path=self.vault,
            provisioning_token=self.token,
            room_id=room_id,
            workspace_state_path=self.workspace,
            api_port=api_port,
        )
        return self.runtime

    def _close_runtime(self) -> None:
        if self.runtime is not None:
            self.runtime.close()
            self.runtime = None

    def test_pause_resume_complete_archive_and_read_only_boundaries(self) -> None:
        runtime = self._open_runtime()
        session = runtime.session
        initial = session.view(XU)
        self.assertEqual(initial["stage"]["id"], "initiative")
        self.assertEqual(runtime.room_selection, "default")
        self.assertEqual(runtime.session.current_room_id, "v13-common-power-strip")
        session.perform(XU, "decide_initiative", {"decision": "accept"})
        ready = session.perform(LU, "decide_initiative", {"decision": "accept"})
        self.assertEqual(ready["stage"]["id"], "ready_first")
        event_id = ready["events"][0]["event_id"]

        paused = session.perform(
            XU,
            "pause_protocol",
            {"reason": "先核对一条边界"},
        )
        self.assertEqual(paused["stage"]["id"], "paused")
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["lifecycle"]["lifecycle_state"], "paused")
        with self.assertRaises(ValueError):
            session.perform(XU, "run_event", {"event_id": event_id})

        resume_one = session.perform(XU, "resume_protocol")
        self.assertEqual(resume_one["stage"]["id"], "paused")
        self.assertEqual(resume_one["lifecycle"]["resume_votes"], [XU])
        resumed = session.perform(LU, "resume_protocol")
        self.assertEqual(resumed["stage"]["id"], "ready_first")
        self.assertEqual(resumed["lifecycle"]["lifecycle_state"], "active")

        session.perform(XU, "run_event", {"event_id": event_id})
        complete_one = session.perform(XU, "complete_protocol")
        self.assertEqual(complete_one["stage"]["id"], "completing")
        self.assertEqual(
            complete_one["lifecycle"]["completion_votes"],
            [XU],
        )
        completed = session.perform(LU, "complete_protocol")
        self.assertEqual(completed["stage"]["id"], "completed")
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(
            completed["lifecycle"]["lifecycle_state"],
            "completed",
        )
        with self.assertRaises(ValueError):
            session.perform(XU, "run_event", {"event_id": event_id})

        archived = session.perform(LU, "archive_protocol")
        self.assertEqual(archived["stage"]["id"], "archived")
        self.assertEqual(archived["status"], "archived")
        with self.assertRaises(ValueError):
            session.perform(XU, "pause_protocol", {})

    def test_reset_pointer_restart_and_explicit_history_override(self) -> None:
        runtime = self._open_runtime()
        original_room = runtime.session.current_room_id
        runtime.session.perform(XU, "decide_initiative", {"decision": "accept"})
        runtime.session.perform(LU, "decide_initiative", {"decision": "accept"})
        first_port = runtime.api_port
        fresh = runtime.session.perform(XU, "reset")
        new_room = runtime.session.current_room_id
        self.assertNotEqual(new_room, original_room)
        self.assertEqual(fresh["stage"]["id"], "initiative")
        entry = runtime.workspace_state.active_entry(runtime.workspace_scope)
        self.assertEqual(entry["room_id"], new_room)
        self.assertEqual(entry["api_port"], first_port)

        runtime = self._open_runtime()
        self.assertEqual(runtime.room_selection, "workspace_pointer")
        self.assertEqual(runtime.restored_room_id, new_room)
        self.assertEqual(runtime.restored_api_port, first_port)
        self.assertEqual(runtime.api_port, first_port)
        self.assertEqual(runtime.session.current_room_id, new_room)
        self.assertEqual(runtime.session.view(XU)["stage"]["id"], "initiative")

        runtime = self._open_runtime(room_id=original_room)
        self.assertEqual(runtime.room_selection, "explicit")
        self.assertEqual(runtime.session.current_room_id, original_room)
        self.assertEqual(runtime.session.view(LU)["stage"]["id"], "ready_first")
        self.assertEqual(runtime.admin.integrity(original_room)["ok"], True)
        self.assertEqual(runtime.admin.integrity(new_room)["ok"], True)
        entry = runtime.workspace_state.active_entry(runtime.workspace_scope)
        self.assertEqual(entry["room_id"], original_room)

        other_port = first_port + 1 if first_port < 65_535 else first_port - 1
        with self.assertRaises(WorkspaceStateError) as caught:
            V13Runtime(
                database=self.database,
                vault_path=self.vault,
                provisioning_token=self.token,
                workspace_state_path=self.workspace,
                api_port=other_port,
            )
        self.assertEqual(caught.exception.code, "WORKSPACE_PORT_MISMATCH")


if __name__ == "__main__":
    unittest.main()
