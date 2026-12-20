"""Local SQLite archive for sealed v42 integrated cases.

The database stores synthetic public run material only.  It is plaintext,
single-process oriented and is not an account system, encrypted store or
remote service.  Appends are atomic and reopening checks both case bytes and
the audit hash chain.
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

from integrated_pipeline import (
    canonical_sha256,
    replay_case,
    validate_case,
    validate_run,
)


STORE_SCHEMA = "relationship-fitting-room-v42-integrated-archive-v1"
INTEGRITY_SCHEMA = "relationship-fitting-room-v42-archive-integrity-v1"
GENESIS_HASH = "0" * 64


class ArchiveError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class CaseNotFoundError(KeyError):
    pass


def default_store_path() -> Path:
    root = Path(
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_DATA_HOME")
        or Path.home() / ".local" / "share"
    )
    return root / "DormAgent" / "relationship-fitting-room-v42.sqlite3"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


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


def _encode_case(case: dict[str, Any]) -> tuple[str, str]:
    validate_case(case)
    encoded = json.dumps(
        case,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return encoded, digest


class IntegratedArchive:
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
                CREATE TABLE IF NOT EXISTS integrated_cases (
                    case_id TEXT PRIMARY KEY,
                    record_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS integrated_audit_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    case_id TEXT NOT NULL UNIQUE,
                    record_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES integrated_cases(case_id)
                );
                """
            )

    def save_run(self, run: object) -> dict[str, Any]:
        """Atomically append all sealed cases from one validated v42 run."""

        validate_run(run)
        assert isinstance(run, dict)
        prepared = [
            (case["case_id"], *_encode_case(case))
            for case in run["cases"]
        ]
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                count = connection.execute(
                    "SELECT COUNT(*) AS count FROM integrated_cases"
                ).fetchone()["count"]
                if count + len(prepared) > self.max_cases:
                    raise ArchiveError(
                        "v42 归档容量不足",
                        code="ARCHIVE_CAPACITY",
                    )
                existing = connection.execute(
                    "SELECT case_id FROM integrated_cases "
                    "WHERE case_id IN (%s)"
                    % ",".join("?" for _ in prepared),
                    [item[0] for item in prepared],
                ).fetchall()
                if existing:
                    raise ArchiveError(
                        "v42 案例已存在，不覆盖、不重复追加",
                        code="CASE_EXISTS",
                    )
                previous = connection.execute(
                    "SELECT event_hash FROM integrated_audit_events "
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
                    connection.execute(
                        "INSERT INTO integrated_cases("
                        "case_id, record_hash, artifact_json, created_at"
                        ") VALUES (?, ?, ?, ?)",
                        (case_id, digest, encoded, created_at),
                    )
                    event_id = "evt-" + canonical_sha256({
                        "case_id": case_id,
                        "record_hash": digest,
                        "prev_hash": previous_hash,
                    })[:20]
                    event = {
                        "event_seq": 0,
                        "event_id": event_id,
                        "event_type": "sealed_v42_case_appended",
                        "case_id": case_id,
                        "record_hash": digest,
                        "created_at": created_at,
                        "prev_hash": previous_hash,
                    }
                    cursor = connection.execute(
                        "INSERT INTO integrated_audit_events("
                        "event_seq, event_id, event_type, case_id, record_hash, "
                        "created_at, prev_hash, event_hash"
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
                        "UPDATE integrated_audit_events SET event_hash = ? "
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
        """Return metadata only; no dialogue text or owner details."""

        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT case_id, record_hash, artifact_json, created_at "
                "FROM integrated_cases ORDER BY created_at, case_id"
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
                "record_hash": row["record_hash"],
                "artifact_sha256": sealed_digest,
                "created_at": row["created_at"],
            })
        return metadata

    def _load_case_row(self, case_id: str) -> tuple[dict[str, Any], str]:
        with self._lock, closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT record_hash, artifact_json FROM integrated_cases "
                "WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if row is None:
            raise CaseNotFoundError(case_id)
        encoded = row["artifact_json"]
        actual = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        if actual != row["record_hash"]:
            raise ArchiveError(
                "SQLite 中的 v42 案例字节哈希不一致",
                code="ARCHIVE_TAMPERED",
            )
        try:
            case = json.loads(encoded)
        except (ValueError, TypeError) as error:
            raise ArchiveError(
                "SQLite 中的 v42 案例无法解析",
                code="ARCHIVE_TAMPERED",
            ) from error
        try:
            validate_case(case)
        except Exception as error:
            raise ArchiveError(
                "SQLite 中的 v42 案例未通过封存校验",
                code="ARCHIVE_TAMPERED",
            ) from error
        return case, row["record_hash"]

    def load_case(self, case_id: str) -> dict[str, Any]:
        case, _record_hash = self._load_case_row(case_id)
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
                "SELECT * FROM integrated_audit_events ORDER BY event_seq"
            ).fetchall()
            cases = connection.execute(
                "SELECT case_id, record_hash FROM integrated_cases "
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
                event["event_type"] != "sealed_v42_case_appended"
                or event["prev_hash"] != previous_hash
                or row["event_hash"] != _event_hash(event)
                or event["case_id"] in audits
            ):
                raise ArchiveError(
                    "v42 审计哈希链失效",
                    code="AUDIT_CHAIN_INVALID",
                )
            audits[event["case_id"]] = event["record_hash"]
            previous_hash = row["event_hash"]
        if audits != {
            row["case_id"]: row["record_hash"] for row in cases
        }:
            raise ArchiveError(
                "v42 案例与审计事件编号或摘要不一致",
                code="AUDIT_CHAIN_INVALID",
            )
        timeline_entries = 0
        dialogue_bubbles = 0
        host_records = 0
        for row in cases:
            case, record_hash = self._load_case_row(row["case_id"])
            if record_hash != audits[row["case_id"]]:
                raise ArchiveError(
                    "v42 案例摘要与审计事件不一致",
                    code="AUDIT_CHAIN_INVALID",
                )
            counts = case["counts"]
            timeline_entries += counts["timeline_entries"]
            dialogue_bubbles += counts["dialogue_bubbles"]
            host_records += counts["host_records"]
        return {
            "schema": INTEGRITY_SCHEMA,
            "status": "ok",
            "case_count": len(cases),
            "audit_event_count": len(events),
            "audit_chain_head": previous_hash,
            "timeline_entry_count": timeline_entries,
            "dialogue_bubble_count": dialogue_bubbles,
            "host_record_count": host_records,
            "executes_agents": False,
            "external_model_calls": 0,
        }


__all__ = [
    "ArchiveError",
    "CaseNotFoundError",
    "GENESIS_HASH",
    "INTEGRITY_SCHEMA",
    "IntegratedArchive",
    "STORE_SCHEMA",
    "default_store_path",
]
