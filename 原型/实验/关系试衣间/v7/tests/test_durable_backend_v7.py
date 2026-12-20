"""Regression tests for the durable local relationship-protocol backend."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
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
V6_ROOT = ROOT.parent / "v6"
for path in (ROOT, V6_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from demo_v7 import run_scripted_demo  # noqa: E402
from development_fixture import (  # noqa: E402
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    XU,
    build_durable_room,
)
from durable_backend import (  # noqa: E402
    ActorCapability,
    BackendError,
    CapabilityError,
    DurableRelationshipBackend,
    IdempotencyConflict,
    LifecycleError,
    StaleRevisionError,
)
from state_codec import decode_value, encode_value  # noqa: E402


class DurableBackendV7Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.database = Path(self._temp.name) / "rooms.sqlite3"
        self.fixtures = {FIXTURE_KEY: build_durable_room}
        self.backend = DurableRelationshipBackend(self.database, self.fixtures)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _provision(self, room_id: str = "room-a"):
        provisioned = self.backend.create_room(room_id, FIXTURE_KEY)
        credentials = {
            item.actor_id: item for item in provisioned.capabilities
        }
        return provisioned, credentials

    def _execute(
        self,
        capability: ActorCapability,
        command_id: str,
        revision: int,
        action: str,
        payload: dict[str, object] | None = None,
    ):
        return self.backend.execute(
            capability,
            command_id=command_id,
            expected_revision=revision,
            action=action,
            payload=payload or {},
        )

    def _activate(self, credentials):
        first = self._execute(
            credentials[XU],
            "activate-xu",
            0,
            "lifecycle.activate",
        )
        second = self._execute(
            credentials[LU],
            "activate-lu",
            first.revision,
            "lifecycle.activate",
        )
        self.assertEqual(second.lifecycle_state, "active")
        return second

    def test_string_enums_roundtrip_with_type_intact(self):
        from models import InitiativeDecision
        from protocol import ExpressionKind

        for value in (InitiativeDecision.ACCEPT, ExpressionKind.PROPOSAL):
            restored = decode_value(json.loads(json.dumps(encode_value(value))))
            self.assertIs(type(restored), type(value))
            self.assertEqual(restored, value)

    def test_room_starts_in_draft_until_both_capabilities_activate(self):
        provisioned, credentials = self._provision()
        self.assertEqual(provisioned.revision, 0)
        self.assertEqual(
            self.backend.view(credentials[XU])["protocol"]["lifecycle_state"],
            "draft",
        )
        with self.assertRaises(LifecycleError):
            self._execute(
                credentials[XU],
                "run-before-active",
                0,
                "event.run",
                {"event_id": EVENT_ID},
            )
        first = self._execute(
            credentials[XU],
            "activate-xu",
            0,
            "lifecycle.activate",
        )
        self.assertEqual(first.lifecycle_state, "draft")
        with self.assertRaises(LifecycleError):
            self._execute(
                credentials[XU],
                "activate-xu-again",
                first.revision,
                "lifecycle.activate",
            )
        second = self._execute(
            credentials[LU],
            "activate-lu",
            first.revision,
            "lifecycle.activate",
        )
        self.assertEqual(second.lifecycle_state, "active")
        self.assertEqual(self.backend.history(credentials[XU])[-1]["revision"], 2)

    def test_pause_clears_completion_vote_and_resume_requires_both(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        voted = self._execute(
            credentials[XU],
            "complete-xu-first",
            active.revision,
            "lifecycle.complete",
        )
        self.assertEqual(voted.lifecycle_state, "active")
        paused = self._execute(
            credentials[XU],
            "pause-before-complete",
            voted.revision,
            "lifecycle.pause",
            {"reason": "先处理新出现的疑问"},
        )
        paused_view = self.backend.view(credentials[LU])
        self.assertEqual(paused.lifecycle_state, "paused")
        self.assertEqual(paused_view["protocol"]["completion_votes"], [])
        with self.assertRaises(LifecycleError):
            self._execute(
                credentials[LU],
                "event-while-paused",
                paused.revision,
                "event.run",
                {"event_id": EVENT_ID},
            )
        resume_one = self._execute(
            credentials[LU],
            "resume-lu",
            paused.revision,
            "lifecycle.resume",
        )
        self.assertEqual(resume_one.lifecycle_state, "paused")
        resume_two = self._execute(
            credentials[XU],
            "resume-xu",
            resume_one.revision,
            "lifecycle.resume",
        )
        self.assertEqual(resume_two.lifecycle_state, "active")
        complete_one = self._execute(
            credentials[LU],
            "complete-lu",
            resume_two.revision,
            "lifecycle.complete",
        )
        self.assertEqual(complete_one.lifecycle_state, "active")
        complete_two = self._execute(
            credentials[XU],
            "complete-xu",
            complete_one.revision,
            "lifecycle.complete",
        )
        self.assertEqual(complete_two.lifecycle_state, "completed")
        archived = self._execute(
            credentials[LU],
            "archive",
            complete_two.revision,
            "lifecycle.archive",
        )
        self.assertEqual(archived.lifecycle_state, "archived")
        with self.assertRaises(LifecycleError):
            self._execute(
                credentials[XU],
                "archive-again",
                archived.revision,
                "lifecycle.archive",
            )

    def test_stale_writes_are_rejected_and_command_ids_are_idempotent(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        payload = {"initiative_id": "initiative-001", "decision": "accept"}
        first = self._execute(
            credentials[XU],
            "accept-shared",
            active.revision,
            "initiative.decide",
            payload,
        )
        with self.assertRaises(StaleRevisionError) as stale:
            self._execute(
                credentials[LU],
                "accept-from-old-view",
                active.revision,
                "initiative.decide",
                payload,
            )
        self.assertEqual(stale.exception.current, first.revision)
        replayed = self._execute(
            credentials[XU],
            "accept-shared",
            active.revision,
            "initiative.decide",
            payload,
        )
        self.assertTrue(replayed.replayed)
        self.assertEqual(replayed.revision, first.revision)
        self.assertEqual(replayed.event_hash, first.event_hash)
        self.assertEqual(len(self.backend.history(credentials[XU])), 3)
        with self.assertRaises(IdempotencyConflict):
            self._execute(
                credentials[XU],
                "accept-shared",
                active.revision,
                "initiative.decide",
                {"initiative_id": "initiative-001", "decision": "decline"},
            )
        self.assertEqual(self.backend.view(credentials[XU])["revision"], 3)

    def test_two_threads_submitting_same_revision_commit_only_one_write(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        barrier = threading.Barrier(2)

        def submit(actor):
            barrier.wait()
            try:
                return (
                    "ok",
                    self._execute(
                        credentials[actor],
                        f"parallel-{actor}",
                        active.revision,
                        "initiative.decide",
                        {
                            "initiative_id": "initiative-001",
                            "decision": "accept",
                        },
                    ),
                )
            except Exception as exc:
                return "error", exc

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(submit, (XU, LU)))
        successes = [value for kind, value in outcomes if kind == "ok"]
        failures = [value for kind, value in outcomes if kind == "error"]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertIsInstance(failures[0], StaleRevisionError)
        self.assertEqual(failures[0].current, 3)
        self.assertEqual(len(self.backend.history(credentials[XU])), 3)

    def test_capability_is_room_scoped_hashed_and_self_revocable(self):
        provisioned, credentials = self._provision()
        raw_token = credentials[XU].token
        self.assertNotIn(raw_token.encode("utf-8"), self.database.read_bytes())
        with closing(sqlite3.connect(self.database)) as connection:
            rows = connection.execute(
                "SELECT token_hash FROM actor_capabilities"
            ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(len(row[0]) == 64 and row[0] != raw_token for row in rows))
        forged = ActorCapability(
            provisioned.room_id,
            XU,
            credentials[LU].token,
        )
        with self.assertRaises(CapabilityError):
            self.backend.view(forged)
        self.backend.revoke_capability(credentials[XU])
        with self.assertRaises(CapabilityError):
            self.backend.view(credentials[XU])
        self.assertEqual(self.backend.view(credentials[LU])["actor_id"], LU)

    def test_restart_restores_private_state_and_allows_full_lifecycle(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        self.backend = DurableRelationshipBackend(self.database, self.fixtures)
        self.assertEqual(
            self.backend.view(credentials[XU])["revision"],
            active.revision,
        )
        revision = active.revision

        def run(actor, action, payload=None):
            nonlocal revision
            result = self._execute(
                credentials[actor],
                f"flow-{revision + 1:02d}-{actor}-{action}",
                revision,
                action,
                payload,
            )
            revision = result.revision
            return result

        run(XU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        run(LU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        run(XU, "event.run", {"event_id": EVENT_ID})
        run(XU, "negotiation.run", {"event_id": EVENT_ID, "max_turns": 8})
        run(XU, "rules.propose", {"event_id": EVENT_ID})
        run(XU, "rule.approve", {"rule_id": "rule-001"})
        run(LU, "rule.approve", {"rule_id": "rule-001"})
        confirmed = self.backend.view(credentials[XU])
        self.assertEqual(
            confirmed["room"]["rules"][0]["status"],
            "confirmed",
        )
        run(LU, "reenact", {"event_id": EVENT_ID})
        run(XU, "lifecycle.complete")
        run(LU, "lifecycle.complete")
        final = run(XU, "lifecycle.archive")
        self.assertEqual(final.lifecycle_state, "archived")

        report = self.backend.verify_integrity("room-a")
        self.assertTrue(report.ok, report.failures)
        self.assertEqual(report.checked_revisions, 14)
        self.assertEqual(report.checked_events, 13)
        initial = self.backend.snapshot_at(credentials[XU], 0)
        confirmed_version = self.backend.snapshot_at(credentials[XU], 9)
        self.assertEqual(initial["protocol"]["lifecycle_state"], "draft")
        self.assertEqual(initial["room"]["rules"], [])
        self.assertEqual(
            confirmed_version["room"]["rules"][0]["status"],
            "confirmed",
        )
        self.assertEqual(
            self.backend.view(credentials[XU])["protocol"]["lifecycle_state"],
            "archived",
        )

    def test_tampered_state_or_event_fails_integrity_and_snapshot_reads(self):
        _, credentials = self._provision()
        self._activate(credentials)
        with closing(sqlite3.connect(self.database)) as connection:
            with connection:
                state_json = connection.execute(
                    """
                    SELECT state_json FROM room_states
                    WHERE room_id='room-a' AND revision=1
                    """
                ).fetchone()[0]
                changed = state_json.replace(
                    '"lifecycle_state":"draft"',
                    '"lifecycle_state":"active"',
                    1,
                )
                self.assertNotEqual(changed, state_json)
                connection.execute(
                    """
                    UPDATE room_states SET state_json=?
                    WHERE room_id='room-a' AND revision=1
                    """,
                    (changed,),
                )
        report = self.backend.verify_integrity("room-a")
        self.assertFalse(report.ok)
        self.assertTrue(
            any("r1 状态摘要不匹配" in item for item in report.failures)
        )
        with self.assertRaises(BackendError):
            self.backend.snapshot_at(credentials[XU], 1)

        with closing(sqlite3.connect(self.database)) as connection:
            with connection:
                connection.execute(
                    """
                    UPDATE events SET actor_id=?
                    WHERE room_id='room-a' AND revision=2
                    """,
                    (XU,),
                )
        event_report = self.backend.verify_integrity("room-a")
        self.assertFalse(event_report.ok)
        self.assertTrue(
            any("r2 事件" in item for item in event_report.failures)
        )

    def test_tampered_current_state_blocks_reads_and_next_write(self):
        _, credentials = self._provision()
        active = self._activate(credentials)
        with closing(sqlite3.connect(self.database)) as connection:
            with connection:
                current = connection.execute(
                    "SELECT state_json FROM rooms WHERE room_id='room-a'"
                ).fetchone()[0]
                changed = current.replace(
                    '"lifecycle_state":"active"',
                    '"lifecycle_state":"paused"',
                    1,
                )
                self.assertNotEqual(changed, current)
                connection.execute(
                    "UPDATE rooms SET state_json=? WHERE room_id='room-a'",
                    (changed,),
                )
        with self.assertRaises(BackendError):
            self.backend.view(credentials[XU])
        with self.assertRaises(BackendError):
            self._execute(
                credentials[XU],
                "write-after-tamper",
                active.revision,
                "initiative.decide",
                {
                    "initiative_id": "initiative-001",
                    "decision": "accept",
                },
            )
        self.assertEqual(len(self.backend.history(credentials[XU])), 2)
        report = self.backend.verify_integrity("room-a")
        self.assertFalse(report.ok)
        self.assertTrue(
            any("房间当前状态摘要不匹配" in item for item in report.failures)
        )

    def test_full_demo_runs_without_sockets_and_emits_no_plaintext_tokens(self):
        output = Path(self._temp.name) / "artifacts"
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v7 离线演示不允许创建套接字"),
        ):
            demo, history, replay = run_scripted_demo(output)
        self.assertTrue((output / "demo-v7.sqlite3").exists())
        self.assertEqual(demo["external_model_calls"], 0)
        self.assertEqual(demo["final_protocol"]["lifecycle_state"], "archived")
        self.assertEqual(demo["final_revision"], 13)
        self.assertEqual(len(demo["commands"]), 13)
        self.assertEqual(history["history_count"], 13)
        self.assertTrue(history["integrity"]["ok"])
        self.assertEqual(
            replay["revision_0"]["protocol"]["lifecycle_state"],
            "draft",
        )
        delivered = "\n".join(
            path.read_text(encoding="utf-8")
            for path in output.glob("*.json")
        )
        self.assertNotIn("token", delivered.casefold())


if __name__ == "__main__":
    unittest.main()
