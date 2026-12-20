"""Append-only v61 live case table stored beside the v43 offline archive."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any


from v61.live_case import validate_live_case
from v61.evidence_vault import canonical_sha256


STORE_SCHEMA = "relationship-fitting-room-v61-live-archive-v1"
INTEGRITY_SCHEMA = "relationship-fitting-room-v61-live-archive-integrity-v1"
GENESIS_HASH = "0" * 64


class LiveArchiveError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class LiveCaseNotFoundError(KeyError):
    pass


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _event_hash(event: dict[str, Any]) -> str:
    return canonical_sha256({
        "event_seq": event["event_seq"],
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "case_id": event["case_id"],
        "record_hash": event["record_hash"],
        "created_at": event["created_at"],
        "prev_hash": event["prev_hash"],
    })


class LiveArchive:
    def __init__(
        self,
        path: str | Path,
        *,
        max_cases: int = 50,
        create_if_missing: bool = True,
    ) -> None:
        self.path = Path(path).expanduser().resolve()
        self.max_cases = max_cases
        self._lock = threading.RLock()
        self._enabled = create_if_missing or self._tables_exist()
        if create_if_missing:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize()

    def _tables_exist(self) -> bool:
        if not self.path.is_file():
            return False
        uri = "file:" + self.path.as_posix() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as connection:
            names = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('v61_live_cases','v61_live_audit_events')"
                )
            }
        return names == {"v61_live_cases", "v61_live_audit_events"}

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
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS v61_live_cases (
                    case_id TEXT PRIMARY KEY,
                    record_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS v61_live_audit_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    case_id TEXT NOT NULL UNIQUE,
                    record_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES v61_live_cases(case_id)
                );
                """
            )

    def append_case(self, case: object) -> dict[str, Any]:
        if not self._enabled:
            raise LiveArchiveError(
                "v61 只读覆盖层不能创建归档写入通道",
                code="V61_ARCHIVE_WRITE_DISABLED",
            )
        validate_live_case(case)
        assert isinstance(case, dict)
        encoded = json.dumps(
            case,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                count = connection.execute(
                    "SELECT COUNT(*) FROM v61_live_cases"
                ).fetchone()[0]
                if count >= self.max_cases:
                    raise LiveArchiveError(
                        "v61 真实案例归档容量已满",
                        code="V61_ARCHIVE_CAPACITY",
                    )
                exists = connection.execute(
                    "SELECT 1 FROM v61_live_cases WHERE case_id = ?",
                    (case["case_id"],),
                ).fetchone()
                if exists:
                    raise LiveArchiveError(
                        "v61 案例已存在，不覆盖、不重复追加",
                        code="V61_CASE_EXISTS",
                    )
                previous = connection.execute(
                    "SELECT event_hash FROM v61_live_audit_events "
                    "ORDER BY event_seq DESC LIMIT 1"
                ).fetchone()
                previous_hash = (
                    GENESIS_HASH
                    if previous is None
                    else previous["event_hash"]
                )
                created_at = _now()
                connection.execute(
                    "INSERT INTO v61_live_cases("
                    "case_id, record_hash, artifact_json, created_at"
                    ") VALUES (?, ?, ?, ?)",
                    (case["case_id"], digest, encoded, created_at),
                )
                event_id = "evt-" + canonical_sha256({
                    "case_id": case["case_id"],
                    "record_hash": digest,
                    "prev_hash": previous_hash,
                })[:20]
                event = {
                    "event_seq": 0,
                    "event_id": event_id,
                    "event_type": "sealed_v61_live_case_appended",
                    "case_id": case["case_id"],
                    "record_hash": digest,
                    "created_at": created_at,
                    "prev_hash": previous_hash,
                }
                cursor = connection.execute(
                    "INSERT INTO v61_live_audit_events("
                    "event_seq, event_id, event_type, case_id, record_hash, "
                    "created_at, prev_hash, event_hash"
                    ") VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        event_id,
                        event["event_type"],
                        case["case_id"],
                        digest,
                        created_at,
                        previous_hash,
                        "",
                    ),
                )
                event["event_seq"] = cursor.lastrowid
                event_hash = _event_hash(event)
                connection.execute(
                    "UPDATE v61_live_audit_events SET event_hash = ? "
                    "WHERE event_seq = ?",
                    (event_hash, event["event_seq"]),
                )
                connection.execute("COMMIT")
            except BaseException:
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
                raise
        return {
            "schema": STORE_SCHEMA,
            "status": "saved",
            "case_id": case["case_id"],
            "record_hash": digest,
            "chain_head": event_hash,
        }

    def list_cases(self) -> list[dict[str, Any]]:
        if not self._enabled:
            return []
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT case_id, record_hash, created_at "
                "FROM v61_live_cases ORDER BY created_at, case_id"
            ).fetchall()
        return [
            {
                "case_id": row["case_id"],
                "record_hash": row["record_hash"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def _load_case_row(
        self,
        case_id: str,
    ) -> tuple[dict[str, Any], str]:
        if not self._enabled:
            raise LiveCaseNotFoundError(case_id)
        with self._lock, closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT record_hash, artifact_json FROM v61_live_cases "
                "WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if row is None:
            raise LiveCaseNotFoundError(case_id)
        try:
            encoded = row["artifact_json"]
            digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            case = json.loads(encoded)
        except Exception:
            raise LiveArchiveError(
                "v61 归档案例无法读取",
                code="V61_ARCHIVE_TAMPERED",
            ) from None
        if digest != row["record_hash"]:
            raise LiveArchiveError(
                "v61 归档案例字节摘要不符",
                code="V61_ARCHIVE_TAMPERED",
            )
        validate_live_case(case)
        return case, row["record_hash"]

    def load_case(self, case_id: str) -> dict[str, Any]:
        case, _ = self._load_case_row(case_id)
        return deepcopy(case)

    def replay(self, case_id: str) -> dict[str, Any]:
        case = self.load_case(case_id)
        return {
            "schema": case["replay"]["schema"],
            "case_id": case_id,
            "source_case_artifact_sha256": case["artifact_sha256"],
            "executes_agents": False,
            "external_model_calls": 0,
            "steps": deepcopy(case["replay"]["steps"]),
            "outcomes": deepcopy(case["outcomes"]),
        }

    def integrity_check(self) -> dict[str, Any]:
        if not self._enabled:
            return {
                "schema": INTEGRITY_SCHEMA,
                "status": "ok",
                "case_count": 0,
                "audit_event_count": 0,
                "audit_chain_head": GENESIS_HASH,
                "timeline_entry_count": 0,
                "dialogue_bubble_count": 0,
                "host_record_count": 0,
                "external_model_calls": 0,
                "executes_agents": False,
            }
        with self._lock, closing(self._connect()) as connection:
            events = connection.execute(
                "SELECT * FROM v61_live_audit_events ORDER BY event_seq"
            ).fetchall()
            rows = connection.execute(
                "SELECT case_id, record_hash FROM v61_live_cases "
                "ORDER BY case_id"
            ).fetchall()
        previous_hash = GENESIS_HASH
        audits: dict[str, str] = {}
        for row in events:
            event = {
                "event_seq": row["event_seq"],
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "case_id": row["case_id"],
                "record_hash": row["record_hash"],
                "created_at": row["created_at"],
                "prev_hash": row["prev_hash"],
            }
            if (
                event["event_type"] != "sealed_v61_live_case_appended"
                or event["prev_hash"] != previous_hash
                or row["event_hash"] != _event_hash(event)
                or event["case_id"] in audits
            ):
                raise LiveArchiveError(
                    "v61 审计哈希链失效",
                    code="V61_AUDIT_CHAIN_INVALID",
                )
            audits[event["case_id"]] = event["record_hash"]
            previous_hash = row["event_hash"]
        if audits != {
            row["case_id"]: row["record_hash"] for row in rows
        }:
            raise LiveArchiveError(
                "v61 案例与审计事件不一致",
                code="V61_AUDIT_CHAIN_INVALID",
            )
        timeline_entries = 0
        dialogue_bubbles = 0
        host_records = 0
        external_model_calls = 0
        for row in rows:
            case, record_hash = self._load_case_row(row["case_id"])
            if record_hash != audits[row["case_id"]]:
                raise LiveArchiveError(
                    "v61 案例摘要与审计事件不一致",
                    code="V61_AUDIT_CHAIN_INVALID",
                )
            counts = case["counts"]
            timeline_entries += counts["timeline_entries"]
            dialogue_bubbles += counts["dialogue_bubbles"]
            host_records += counts["host_records"]
            external_model_calls += case["external_model_calls"]
        return {
            "schema": INTEGRITY_SCHEMA,
            "status": "ok",
            "case_count": len(rows),
            "audit_event_count": len(events),
            "audit_chain_head": previous_hash,
            "timeline_entry_count": timeline_entries,
            "dialogue_bubble_count": dialogue_bubbles,
            "host_record_count": host_records,
            "external_model_calls": external_model_calls,
            "executes_agents": False,
        }


__all__ = [
    "GENESIS_HASH",
    "INTEGRITY_SCHEMA",
    "LiveArchive",
    "LiveArchiveError",
    "LiveCaseNotFoundError",
    "STORE_SCHEMA",
]
