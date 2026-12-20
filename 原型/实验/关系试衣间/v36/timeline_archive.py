"""SQLite archive for sealed v36 two-channel life timelines.

This is a local, append-only archive for offline synthetic development
artifacts.  Reads verify hash, structure and replay consistency without
executing an Agent, calling a model or appending audit events.  It is not a
multi-user identity system, database-encryption layer or production service.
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

from timeline_integration import (
    PresentationError,
    canonical_sha256,
    replay_case,
    validate_bundle,
    validate_case_bundle,
)


STORE_SCHEMA = "relationship-fitting-room-v36-timeline-archive-v1"
INTEGRITY_SCHEMA = "relationship-fitting-room-v36-archive-integrity-v1"
GENESIS_HASH = "0" * 64


class ArchiveError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class CaseNotFoundError(KeyError):
    pass


def default_store_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "relationship-fitting-room"
        / "controlled-expression-timeline-v36.sqlite3"
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _event_hash(event: dict[str, Any]) -> str:
    return canonical_sha256({
        "event_seq": event["event_seq"],
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "case_id": event["case_id"],
        "artifact_hash": event["artifact_hash"],
        "created_at": event["created_at"],
        "prev_hash": event["prev_hash"],
    })


def _encode_case(case: dict[str, Any]) -> tuple[str, str]:
    validate_case_bundle(case)
    encoded = json.dumps(
        case,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return encoded, digest


class TimelineArchive:
    def __init__(
        self,
        path: str | Path | None = None,
        *,
        max_cases: int = 200,
    ) -> None:
        if (
            type(max_cases) is not int
            or max_cases < 1
            or max_cases > 10_000
        ):
            raise ValueError("max_cases 必须在 1 至 10000 之间")
        self.path = Path(path) if path is not None else default_store_path()
        self.max_cases = max_cases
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
                CREATE TABLE IF NOT EXISTS timeline_cases (
                    case_id TEXT PRIMARY KEY,
                    artifact_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timeline_audit_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    case_id TEXT NOT NULL UNIQUE,
                    artifact_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES timeline_cases(case_id)
                );
                """
            )

    def save_bundle(self, bundle: object) -> dict[str, Any]:
        """Atomically append all cases in a validated bundle."""

        validate_bundle(bundle)
        assert isinstance(bundle, dict)
        prepared = [
            (case["case_id"], *_encode_case(case))
            for case in bundle["cases"]
        ]
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                count = connection.execute(
                    "SELECT COUNT(*) AS count FROM timeline_cases"
                ).fetchone()["count"]
                if count + len(prepared) > self.max_cases:
                    raise ArchiveError(
                        "v36 时间线归档容量不足",
                        code="ARCHIVE_CAPACITY",
                    )
                existing = connection.execute(
                    "SELECT case_id FROM timeline_cases "
                    "WHERE case_id IN (%s)"
                    % ",".join("?" for _ in prepared),
                    [item[0] for item in prepared],
                ).fetchall()
                if existing:
                    raise ArchiveError(
                        "v36 案例已存在，不覆盖、不重复追加",
                        code="CASE_EXISTS",
                    )
                previous = connection.execute(
                    "SELECT event_hash FROM timeline_audit_events "
                    "ORDER BY event_seq DESC LIMIT 1"
                ).fetchone()
                previous_hash = (
                    GENESIS_HASH
                    if previous is None
                    else previous["event_hash"]
                )
                created_at = _now()
                appended: list[str] = []
                for case_id, encoded, digest in prepared:
                    if hashlib.sha256(encoded.encode("utf-8")).hexdigest() != digest:
                        raise ArchiveError(
                            "v36 编码后的案例摘要发生变化",
                            code="CASE_HASH_MISMATCH",
                        )
                    connection.execute(
                        "INSERT INTO timeline_cases("
                        "case_id, artifact_hash, artifact_json, created_at"
                        ") VALUES (?, ?, ?, ?)",
                        (case_id, digest, encoded, created_at),
                    )
                    event_id = "evt-" + canonical_sha256({
                        "case_id": case_id,
                        "artifact_hash": digest,
                        "prev_hash": previous_hash,
                    })[:20]
                    event = {
                        "event_seq": 0,
                        "event_id": event_id,
                        "event_type": "sealed_case_appended",
                        "case_id": case_id,
                        "artifact_hash": digest,
                        "created_at": created_at,
                        "prev_hash": previous_hash,
                    }
                    cursor = connection.execute(
                        "INSERT INTO timeline_audit_events("
                        "event_seq, event_id, event_type, case_id, "
                        "artifact_hash, created_at, prev_hash, event_hash"
                        ") VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            event_id,
                            event["event_type"],
                            case_id,
                            digest,
                            created_at,
                            previous_hash,
                            "",
                        ),
                    )
                    event["event_seq"] = cursor.lastrowid
                    event_hash = _event_hash(event)
                    connection.execute(
                        "UPDATE timeline_audit_events SET event_hash = ? "
                        "WHERE event_seq = ?",
                        (event_hash, event["event_seq"]),
                    )
                    previous_hash = event_hash
                    appended.append(case_id)
                connection.execute("COMMIT")
                return {
                    "schema": STORE_SCHEMA,
                    "status": "saved",
                    "case_ids": appended,
                    "case_count": len(appended),
                    "chain_head": previous_hash,
                }
            except BaseException:
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
                raise

    def list_cases(self) -> list[dict[str, Any]]:
        """List metadata only; never return bubble text."""

        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT case_id, artifact_hash, artifact_json, created_at "
                "FROM timeline_cases ORDER BY created_at, case_id"
            ).fetchall()
        metadata: list[dict[str, Any]] = []
        for row in rows:
            try:
                sealed = json.loads(row["artifact_json"])
                sealed_digest = sealed["artifact_sha256"]
            except (ValueError, KeyError, TypeError) as error:
                raise ArchiveError(
                    "归档案例元数据无法读取",
                    code="ARCHIVE_TAMPERED",
                ) from error
            metadata.append({
                "case_id": row["case_id"],
                "record_sha256": row["artifact_hash"],
                "sealed_artifact_sha256": sealed_digest,
                "created_at": row["created_at"],
            })
        return metadata

    def _load_case_row(self, case_id: str) -> tuple[dict[str, Any], str]:
        with self._lock, closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT artifact_hash, artifact_json FROM timeline_cases "
                "WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if row is None:
            raise CaseNotFoundError(case_id)
        encoded = row["artifact_json"]
        expected = row["artifact_hash"]
        actual = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        if actual != expected:
            raise ArchiveError(
                "SQLite 中的 v36 案例字节哈希不一致",
                code="ARCHIVE_TAMPERED",
            )
        try:
            case = json.loads(encoded)
            validate_case_bundle(case)
        except (ValueError, PresentationError) as error:
            raise ArchiveError(
                "SQLite 中的 v36 案例结构或封存失效",
                code="ARCHIVE_TAMPERED",
            ) from error
        if case.get("case_id") != case_id:
            raise ArchiveError(
                "SQLite 案例主键与内容不一致",
                code="ARCHIVE_TAMPERED",
            )
        return case, expected

    def load_case(self, case_id: str) -> dict[str, Any]:
        case, _expected = self._load_case_row(case_id)
        return deepcopy(case)

    def load_all_cases(self) -> list[dict[str, Any]]:
        return [
            self.load_case(item["case_id"])
            for item in self.list_cases()
        ]

    def replay(self, case_id: str) -> dict[str, Any]:
        return replay_case(self.load_case(case_id))

    def integrity_check(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as connection:
            events = connection.execute(
                "SELECT * FROM timeline_audit_events ORDER BY event_seq"
            ).fetchall()
            cases = connection.execute(
                "SELECT case_id, artifact_hash FROM timeline_cases "
                "ORDER BY case_id"
            ).fetchall()
        previous_hash = GENESIS_HASH
        audits_by_case: dict[str, str] = {}
        for row in events:
            event = {
                "event_seq": row["event_seq"],
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "case_id": row["case_id"],
                "artifact_hash": row["artifact_hash"],
                "created_at": row["created_at"],
                "prev_hash": row["prev_hash"],
            }
            if (
                event["event_type"] != "sealed_case_appended"
                or event["prev_hash"] != previous_hash
                or row["event_hash"] != _event_hash(event)
                or event["case_id"] in audits_by_case
            ):
                raise ArchiveError(
                    "v36 审计哈希链失效",
                    code="AUDIT_CHAIN_INVALID",
                )
            audits_by_case[event["case_id"]] = event["artifact_hash"]
            previous_hash = row["event_hash"]
        if set(audits_by_case) != {row["case_id"] for row in cases}:
            raise ArchiveError(
                "v36 案例与审计事件数量或编号不一致",
                code="AUDIT_CHAIN_INVALID",
            )
        replayed_steps = 0
        dialogue = 0
        host = 0
        for row in cases:
            case, digest = self._load_case_row(row["case_id"])
            if digest != row["artifact_hash"] or digest != audits_by_case[row["case_id"]]:
                raise ArchiveError(
                    "v36 案例哈希、表记录与审计事件不一致",
                    code="AUDIT_CHAIN_INVALID",
                )
            replay = replay_case(case)
            replayed_steps += len(replay["steps"])
            dialogue += case["counts"]["dialogue_bubbles"]
            host += case["counts"]["host_records"]
        return {
            "schema": INTEGRITY_SCHEMA,
            "status": "ok",
            "case_count": len(cases),
            "audit_event_count": len(events),
            "audit_chain_head": previous_hash,
            "timeline_entry_count": replayed_steps,
            "dialogue_bubble_count": dialogue,
            "host_record_count": host,
            "executes_agents": False,
            "external_model_calls": 0,
        }


__all__ = [
    "ArchiveError",
    "CaseNotFoundError",
    "GENESIS_HASH",
    "INTEGRITY_SCHEMA",
    "STORE_SCHEMA",
    "TimelineArchive",
    "default_store_path",
]
