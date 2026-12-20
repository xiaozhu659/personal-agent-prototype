"""SQLite-backed simulation run store for v18.

v17 kept runs and branch checkpoints only in process memory. v18 persists the
complete replay artifact and every branch snapshot in SQLite, and appends an
immutable hash-chained audit event for each run creation. Stored runs are
read-only on GET: replay returns the saved trace and never re-runs an Agent.
"""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid

from engine import (
    EmergentRunArtifact,
    SimulationInputError,
    branch_from_node,
    replay_saved,
    run_autonomous,
)


STORE_SCHEMA = "relationship-fitting-room-simulation-store-v1"
GENESIS_HASH = "0" * 64
HERE = Path(__file__).resolve().parent


class RunNotFoundError(KeyError):
    pass


class StoreCapacityError(RuntimeError):
    pass


class StoreIntegrityError(RuntimeError):
    pass


def default_store_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return base / "DormAgent" / "relationship-fitting-room" / "simulation-runs-v18.sqlite3"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _trace_digest(run: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in run.items() if key != "trace_sha256"}
    # Match the frozen engine's trace serialization exactly.
    return hashlib.sha256(
        json.dumps(unsigned, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _event_hash(event: dict[str, Any]) -> str:
    material = {
        key: event[key]
        for key in (
            "event_seq",
            "event_id",
            "event_type",
            "run_id",
            "parent_run_id",
            "trace_sha256",
            "artifact_hash",
            "created_at",
            "prev_hash",
        )
    }
    return _sha256(material)


class SimulationStore:
    """Local persistent simulation artifacts with a hash-chained audit log."""

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        max_runs: int = 200,
    ) -> None:
        if not isinstance(max_runs, int) or isinstance(max_runs, bool) or max_runs < 2:
            raise ValueError("max_runs must be an integer of at least 2")
        self.path = Path(path) if path is not None else default_store_path()
        self.max_runs = max_runs
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    def _initialize(self) -> None:
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("PRAGMA journal_mode = WAL")
            except sqlite3.DatabaseError:
                # Some temporary filesystems do not support WAL; rollback
                # journal still provides atomic commits.
                pass
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS simulation_runs (
                    run_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL CHECK (kind IN ('run', 'branch')),
                    parent_run_id TEXT,
                    trace_sha256 TEXT NOT NULL,
                    artifact_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS simulation_audit_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    run_id TEXT NOT NULL UNIQUE,
                    parent_run_id TEXT,
                    trace_sha256 TEXT NOT NULL,
                    artifact_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES simulation_runs(run_id)
                );
                """
            )

    def _serialize(self, artifact: EmergentRunArtifact) -> tuple[str, str]:
        payload = {
            "schema": STORE_SCHEMA,
            "run": artifact.run,
            "checkpoints": artifact.checkpoints,
        }
        encoded = _canonical(payload)
        return encoded, hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _deserialize(self, encoded: str, expected_hash: str) -> EmergentRunArtifact:
        if hashlib.sha256(encoded.encode("utf-8")).hexdigest() != expected_hash:
            raise StoreIntegrityError("stored simulation artifact hash mismatch")
        try:
            payload = json.loads(encoded)
        except json.JSONDecodeError as error:
            raise StoreIntegrityError("stored simulation artifact is not valid JSON") from error
        if (
            not isinstance(payload, dict)
            or payload.get("schema") != STORE_SCHEMA
            or not isinstance(payload.get("run"), dict)
            or not isinstance(payload.get("checkpoints"), dict)
        ):
            raise StoreIntegrityError("stored simulation artifact has an invalid shape")
        run = payload["run"]
        if run.get("trace_sha256") != _trace_digest(run):
            raise StoreIntegrityError("stored run trace digest does not match its content")
        return EmergentRunArtifact(run=run, checkpoints=payload["checkpoints"])

    def _append(
        self,
        artifact: EmergentRunArtifact,
        *,
        kind: str,
        parent_run_id: str | None,
    ) -> dict[str, Any]:
        encoded, artifact_hash = self._serialize(artifact)
        run = artifact.run
        run_id = run["run_id"]
        trace = run["trace_sha256"]
        created = _now()
        event_id = f"evt-{uuid.uuid4().hex[:16]}"
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                count = connection.execute(
                    "SELECT COUNT(*) AS count FROM simulation_runs"
                ).fetchone()["count"]
                if count >= self.max_runs:
                    raise StoreCapacityError("simulation store capacity reached")
                previous = connection.execute(
                    "SELECT event_hash FROM simulation_audit_events "
                    "ORDER BY event_seq DESC LIMIT 1"
                ).fetchone()
                previous_hash = GENESIS_HASH if previous is None else previous["event_hash"]
                connection.execute(
                    "INSERT INTO simulation_runs("
                    "run_id, kind, parent_run_id, trace_sha256, artifact_hash, artifact_json, created_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, kind, parent_run_id, trace, artifact_hash, encoded, created),
                )
                cursor = connection.execute(
                    "INSERT INTO simulation_audit_events("
                    "event_id, event_type, run_id, parent_run_id, trace_sha256, "
                    "artifact_hash, created_at, prev_hash, event_hash"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        event_id,
                        "run_created" if kind == "run" else "branch_created",
                        run_id,
                        parent_run_id,
                        trace,
                        artifact_hash,
                        created,
                        previous_hash,
                        "pending",
                    ),
                )
                event_seq = int(cursor.lastrowid)
                event = {
                    "event_seq": event_seq,
                    "event_id": event_id,
                    "event_type": "run_created" if kind == "run" else "branch_created",
                    "run_id": run_id,
                    "parent_run_id": parent_run_id,
                    "trace_sha256": trace,
                    "artifact_hash": artifact_hash,
                    "created_at": created,
                    "prev_hash": previous_hash,
                }
                computed = _event_hash(event)
                connection.execute(
                    "UPDATE simulation_audit_events SET event_hash = ? WHERE event_seq = ?",
                    (computed, event_seq),
                )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        return replay_saved(run)

    def start(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        artifact = run_autonomous(run_id, deepcopy(config))
        return self._append(artifact, kind="run", parent_run_id=None)

    def _load_for_branch(self, run_id: str) -> EmergentRunArtifact:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT r.artifact_json, e.artifact_hash "
                "FROM simulation_runs r JOIN simulation_audit_events e ON e.run_id = r.run_id "
                "WHERE r.run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            raise RunNotFoundError(run_id)
        return self._deserialize(row["artifact_json"], row["artifact_hash"])

    def get(self, run_id: str) -> dict[str, Any]:
        if not isinstance(run_id, str) or not run_id:
            raise RunNotFoundError(run_id)
        with self._lock:
            try:
                artifact = self._load_for_branch(run_id)
            except StoreIntegrityError:
                raise
            except sqlite3.DatabaseError as error:
                raise StoreIntegrityError("cannot read stored simulation artifact") from error
            return replay_saved(artifact.run)

    def branch(
        self,
        run_id: str,
        *,
        from_node: str,
        changes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            try:
                source = self._load_for_branch(run_id)
            except sqlite3.DatabaseError as error:
                raise StoreIntegrityError("cannot read source simulation artifact") from error
            branch_id = f"branch-{uuid.uuid4().hex[:10]}"
            artifact = branch_from_node(
                source,
                run_id=branch_id,
                from_node=from_node,
                changes=deepcopy(changes),
            )
            return self._append(artifact, kind="branch", parent_run_id=run_id)

    def audit_events(self) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT event_seq, event_id, event_type, run_id, parent_run_id, "
                "trace_sha256, artifact_hash, created_at, prev_hash, event_hash "
                "FROM simulation_audit_events ORDER BY event_seq"
            ).fetchall()
        return [dict(row) for row in rows]

    def verify_integrity(self) -> dict[str, Any]:
        errors: list[str] = []
        with self._lock, closing(self._connect()) as connection:
            runs = connection.execute(
                "SELECT run_id, kind, parent_run_id, trace_sha256, artifact_hash, "
                "artifact_json FROM simulation_runs ORDER BY rowid"
            ).fetchall()
            events = connection.execute(
                "SELECT event_seq, event_id, event_type, run_id, parent_run_id, "
                "trace_sha256, artifact_hash, created_at, prev_hash, event_hash "
                "FROM simulation_audit_events ORDER BY event_seq"
            ).fetchall()
        previous_hash = GENESIS_HASH
        event_by_run: dict[str, sqlite3.Row] = {}
        for event in events:
            item = dict(event)
            try:
                if item["prev_hash"] != previous_hash:
                    errors.append(f"audit chain link mismatch at event {item['event_seq']}")
                if _event_hash(item) != item["event_hash"]:
                    errors.append(f"audit event hash mismatch at event {item['event_seq']}")
            except (KeyError, TypeError):
                errors.append(f"audit event shape invalid at event {item.get('event_seq')}")
            previous_hash = str(item.get("event_hash", ""))
            event_by_run[str(item.get("run_id"))] = event
        checked_runs = 0
        for row in runs:
            checked_runs += 1
            run_id = row["run_id"]
            event = event_by_run.get(run_id)
            if event is None:
                errors.append(f"run {run_id} has no audit event")
                continue
            if (
                row["trace_sha256"] != event["trace_sha256"]
                or row["artifact_hash"] != event["artifact_hash"]
            ):
                errors.append(f"run {run_id} does not match its audit event")
            try:
                self._deserialize(row["artifact_json"], row["artifact_hash"])
            except StoreIntegrityError as error:
                errors.append(f"run {run_id}: {error}")
        if len(event_by_run) != len(events):
            errors.append("audit event run ids are not unique")
        if len(runs) != len(events):
            errors.append("run count and audit event count differ")
        return {
            "ok": not errors,
            "schema": STORE_SCHEMA,
            "checked_runs": checked_runs,
            "checked_events": len(events),
            "head_hash": previous_hash,
            "errors": errors,
        }

    def summary(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as connection:
            count = connection.execute(
                "SELECT COUNT(*) AS count FROM simulation_runs"
            ).fetchone()["count"]
            events = connection.execute(
                "SELECT COUNT(*) AS count FROM simulation_audit_events"
            ).fetchone()["count"]
            head = connection.execute(
                "SELECT event_hash FROM simulation_audit_events "
                "ORDER BY event_seq DESC LIMIT 1"
            ).fetchone()
        return {
            "saved_runs": int(count),
            "saved_audit_events": int(events),
            "max_runs": self.max_runs,
            "persistent_sqlite": True,
            "audit_head_hash": GENESIS_HASH if head is None else head["event_hash"],
        }


__all__ = [
    "GENESIS_HASH",
    "RunNotFoundError",
    "STORE_SCHEMA",
    "SimulationInputError",
    "SimulationStore",
    "StoreCapacityError",
    "StoreIntegrityError",
    "default_store_path",
]
