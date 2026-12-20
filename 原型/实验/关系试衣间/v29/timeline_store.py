"""SQLite-backed v29 archive for complete presented timelines.

Each row stores a private synthetic source run, its branch checkpoints and the
validated v28 two-channel presentation.  Saved reads verify hashes and return
the presented run without executing an Agent.  Branch creation restores the
source checkpoint, changes only the future and persists a new linked row.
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

from runtime import (
    SimulationInputError,
    TimelineRuntimeError,
    branch_offline_timeline,
    canonical_sha256,
    restore_source_artifact,
    run_offline_timeline,
    summarize_presented_run,
    validate_bundle,
)


STORE_SCHEMA = "relationship-fitting-room-v29-timeline-archive-v1"
GENESIS_HASH = "0" * 64


class RunNotFoundError(KeyError):
    pass


class StoreCapacityError(RuntimeError):
    pass


class StoreIntegrityError(RuntimeError):
    pass


def default_store_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "relationship-fitting-room"
        / "timeline-runs-v29.sqlite3"
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
    return canonical_sha256(material)


class TimelineStore:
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
                pass
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS timeline_runs (
                    run_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL CHECK (kind IN ('run', 'branch')),
                    parent_run_id TEXT,
                    trace_sha256 TEXT NOT NULL,
                    artifact_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timeline_audit_events (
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
                    FOREIGN KEY (run_id) REFERENCES timeline_runs(run_id)
                );
                """
            )

    def _serialize(self, bundle: dict[str, Any]) -> tuple[str, str]:
        validate_bundle(bundle)
        encoded = json.dumps(
            bundle,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return encoded, hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _deserialize(
        self,
        encoded: str,
        expected_hash: str,
    ) -> dict[str, Any]:
        if hashlib.sha256(encoded.encode("utf-8")).hexdigest() != expected_hash:
            raise StoreIntegrityError("stored timeline artifact hash mismatch")
        try:
            bundle = json.loads(encoded)
        except json.JSONDecodeError as error:
            raise StoreIntegrityError(
                "stored timeline artifact is not valid JSON"
            ) from error
        try:
            validate_bundle(bundle)
        except TimelineRuntimeError as error:
            raise StoreIntegrityError(
                f"stored timeline artifact is invalid: {error.code}"
            ) from error
        return bundle

    def _append(
        self,
        bundle: dict[str, Any],
        *,
        kind: str,
        parent_run_id: str | None,
    ) -> dict[str, Any]:
        encoded, artifact_hash = self._serialize(bundle)
        presented = bundle["presented_run"]
        run_id = presented["run_id"]
        trace = presented["trace_sha256"]
        parent = presented.get("parent")
        actual_parent = parent.get("run_id") if isinstance(parent, dict) else None
        if kind == "branch" and actual_parent != parent_run_id:
            raise StoreIntegrityError(
                "branch parent is not bound to the presented run"
            )
        created = _now()
        event_id = f"evt-{uuid.uuid4().hex[:16]}"
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                count = connection.execute(
                    "SELECT COUNT(*) AS count FROM timeline_runs"
                ).fetchone()["count"]
                if count >= self.max_runs:
                    raise StoreCapacityError("timeline store capacity reached")
                previous = connection.execute(
                    "SELECT event_hash FROM timeline_audit_events "
                    "ORDER BY event_seq DESC LIMIT 1"
                ).fetchone()
                previous_hash = (
                    GENESIS_HASH if previous is None else previous["event_hash"]
                )
                connection.execute(
                    "INSERT INTO timeline_runs("
                    "run_id, kind, parent_run_id, trace_sha256, "
                    "artifact_hash, artifact_json, created_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        kind,
                        parent_run_id,
                        trace,
                        artifact_hash,
                        encoded,
                        created,
                    ),
                )
                cursor = connection.execute(
                    "INSERT INTO timeline_audit_events("
                    "event_id, event_type, run_id, parent_run_id, "
                    "trace_sha256, artifact_hash, created_at, prev_hash, event_hash"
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
                    "event_type": (
                        "run_created" if kind == "run" else "branch_created"
                    ),
                    "run_id": run_id,
                    "parent_run_id": parent_run_id,
                    "trace_sha256": trace,
                    "artifact_hash": artifact_hash,
                    "created_at": created,
                    "prev_hash": previous_hash,
                }
                connection.execute(
                    "UPDATE timeline_audit_events SET event_hash = ? "
                    "WHERE event_seq = ?",
                    (_event_hash(event), event_seq),
                )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        return deepcopy(presented)

    def start(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        bundle = run_offline_timeline(run_id, deepcopy(config))
        return self._append(bundle, kind="run", parent_run_id=None)

    def _load_row(self, run_id: str) -> sqlite3.Row:
        if not isinstance(run_id, str) or not run_id:
            raise RunNotFoundError(run_id)
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT r.run_id, r.kind, r.parent_run_id, r.trace_sha256, "
                "r.artifact_hash, r.artifact_json, r.created_at, "
                "e.event_hash "
                "FROM timeline_runs r "
                "JOIN timeline_audit_events e ON e.run_id = r.run_id "
                "WHERE r.run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            raise RunNotFoundError(run_id)
        return row

    def _load_bundle(self, run_id: str) -> tuple[dict[str, Any], sqlite3.Row]:
        try:
            row = self._load_row(run_id)
        except sqlite3.DatabaseError as error:
            raise StoreIntegrityError("cannot read stored timeline") from error
        bundle = self._deserialize(row["artifact_json"], row["artifact_hash"])
        if bundle["presented_run"]["trace_sha256"] != row["trace_sha256"]:
            raise StoreIntegrityError("stored trace does not match artifact")
        return bundle, row

    def get(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            try:
                bundle, _row = self._load_bundle(run_id)
            except sqlite3.DatabaseError as error:
                raise StoreIntegrityError(
                    "cannot read stored timeline artifact"
                ) from error
            return deepcopy(bundle["presented_run"])

    def branch(
        self,
        run_id: str,
        *,
        from_node: str,
        changes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            try:
                bundle, _row = self._load_bundle(run_id)
            except sqlite3.DatabaseError as error:
                raise StoreIntegrityError(
                    "cannot read source timeline artifact"
                ) from error
            source_artifact = restore_source_artifact(bundle)
            branch_id = f"branch-{uuid.uuid4().hex[:10]}"
            branched = branch_offline_timeline(
                source_artifact,
                run_id=branch_id,
                from_node=from_node,
                changes=deepcopy(changes),
            )
            return self._append(
                branched,
                kind="branch",
                parent_run_id=run_id,
            )

    def list_runs(self) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT run_id, kind, parent_run_id, trace_sha256, "
                "artifact_hash, artifact_json, created_at "
                "FROM timeline_runs ORDER BY rowid DESC"
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                bundle = self._deserialize(row["artifact_json"], row["artifact_hash"])
                summary = summarize_presented_run(bundle["presented_run"])
                if summary["trace_sha256"] != row["trace_sha256"]:
                    raise StoreIntegrityError("stored trace does not match artifact")
            except StoreIntegrityError:
                raise
            except Exception as error:
                raise StoreIntegrityError(
                    "cannot summarize stored timeline"
                ) from error
            result.append(
                {
                    "run_id": row["run_id"],
                    "kind": row["kind"],
                    "parent_run_id": row["parent_run_id"],
                    "created_at": row["created_at"],
                    **{
                        key: value
                        for key, value in summary.items()
                        if key not in {"run_id", "trace_sha256", "parent_run_id"}
                    },
                }
            )
        return result

    def audit_events(self) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT event_seq, event_id, event_type, run_id, parent_run_id, "
                "trace_sha256, artifact_hash, created_at, prev_hash, event_hash "
                "FROM timeline_audit_events ORDER BY event_seq"
            ).fetchall()
        return [dict(row) for row in rows]

    def verify_integrity(self) -> dict[str, Any]:
        errors: list[str] = []
        with self._lock, closing(self._connect()) as connection:
            runs = connection.execute(
                "SELECT run_id, kind, parent_run_id, trace_sha256, "
                "artifact_hash, artifact_json FROM timeline_runs ORDER BY rowid"
            ).fetchall()
            events = connection.execute(
                "SELECT event_seq, event_id, event_type, run_id, parent_run_id, "
                "trace_sha256, artifact_hash, created_at, prev_hash, event_hash "
                "FROM timeline_audit_events ORDER BY event_seq"
            ).fetchall()
        previous_hash = GENESIS_HASH
        event_by_run: dict[str, sqlite3.Row] = {}
        for event in events:
            item = dict(event)
            try:
                if item["prev_hash"] != previous_hash:
                    errors.append(
                        f"audit chain link mismatch at event {item['event_seq']}"
                    )
                if _event_hash(item) != item["event_hash"]:
                    errors.append(
                        f"audit event hash mismatch at event {item['event_seq']}"
                    )
            except (KeyError, TypeError):
                errors.append(
                    f"audit event shape invalid at event {item.get('event_seq')}"
                )
            previous_hash = str(item.get("event_hash", ""))
            event_by_run[str(item.get("run_id"))] = event
        checked_runs = 0
        run_ids = {str(row["run_id"]) for row in runs}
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
                or row["parent_run_id"] != event["parent_run_id"]
                or (
                    row["kind"] == "run"
                    and event["event_type"] != "run_created"
                )
                or (
                    row["kind"] == "branch"
                    and event["event_type"] != "branch_created"
                )
            ):
                errors.append(f"run {run_id} does not match its audit event")
            if row["parent_run_id"] is not None and row["parent_run_id"] not in run_ids:
                errors.append(f"run {run_id} references a missing parent")
            try:
                bundle = self._deserialize(
                    row["artifact_json"],
                    row["artifact_hash"],
                )
                presented = bundle["presented_run"]
                if presented["trace_sha256"] != row["trace_sha256"]:
                    errors.append(f"run {run_id} trace mismatch")
                parent = presented.get("parent")
                actual_parent = (
                    parent.get("run_id") if isinstance(parent, dict) else None
                )
                if row["kind"] == "branch" and actual_parent != row["parent_run_id"]:
                    errors.append(f"run {run_id} branch parent mismatch")
                if row["kind"] == "run" and actual_parent is not None:
                    errors.append(f"run {run_id} root unexpectedly has a parent")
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
                "SELECT COUNT(*) AS count FROM timeline_runs"
            ).fetchone()["count"]
            roots = connection.execute(
                "SELECT COUNT(*) AS count FROM timeline_runs WHERE kind = 'run'"
            ).fetchone()["count"]
            branches = connection.execute(
                "SELECT COUNT(*) AS count FROM timeline_runs WHERE kind = 'branch'"
            ).fetchone()["count"]
            events = connection.execute(
                "SELECT COUNT(*) AS count FROM timeline_audit_events"
            ).fetchone()["count"]
            head = connection.execute(
                "SELECT event_hash FROM timeline_audit_events "
                "ORDER BY event_seq DESC LIMIT 1"
            ).fetchone()
        return {
            "saved_runs": int(count),
            "saved_root_runs": int(roots),
            "saved_branches": int(branches),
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
    "StoreCapacityError",
    "StoreIntegrityError",
    "TimelineStore",
    "default_store_path",
]
