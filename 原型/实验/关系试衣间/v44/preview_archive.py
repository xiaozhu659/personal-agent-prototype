"""Seed one sealed v44 case into the v43-compatible local SQLite layout.

This is an explicit preview utility for synthetic offline rehearsal output.
It never touches the default v43 database unless that path is passed by the
caller and is intentionally chosen as a fresh development preview.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V42 = HERE.parent / "v42"
if str(V42) not in sys.path:
    sys.path.insert(0, str(V42))

from integrated_pipeline import canonical_sha256, validate_case  # noqa: E402


GENESIS_HASH = "0" * 64


class PreviewArchiveError(RuntimeError):
    pass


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


def seed_preview(database: str | Path, case: object) -> dict[str, Any]:
    validate_case(case)
    assert isinstance(case, dict)
    path = Path(database).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        case,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(
        path,
        timeout=5.0,
        isolation_level=None,
    )) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = FULL")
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
        try:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT COUNT(*) FROM integrated_cases"
            ).fetchone()[0] != 0:
                raise PreviewArchiveError(
                    "预览归档必须写入全新的空数据库"
                )
            previous = GENESIS_HASH
            created_at = _now()
            connection.execute(
                "INSERT INTO integrated_cases("
                "case_id, record_hash, artifact_json, created_at"
                ") VALUES (?, ?, ?, ?)",
                (case["case_id"], digest, encoded, created_at),
            )
            event_id = "evt-" + canonical_sha256({
                "case_id": case["case_id"],
                "record_hash": digest,
                "prev_hash": previous,
            })[:20]
            event = {
                "event_seq": 0,
                "event_id": event_id,
                "event_type": "sealed_v42_case_appended",
                "case_id": case["case_id"],
                "record_hash": digest,
                "created_at": created_at,
                "prev_hash": previous,
            }
            cursor = connection.execute(
                "INSERT INTO integrated_audit_events("
                "event_seq, event_id, event_type, case_id, record_hash, "
                "created_at, prev_hash, event_hash"
                ") VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    event["event_type"],
                    case["case_id"],
                    digest,
                    created_at,
                    previous,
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
            connection.execute("COMMIT")
        except BaseException:
            try:
                connection.execute("ROLLBACK")
            except sqlite3.DatabaseError:
                pass
            raise
    return {
        "database": str(path),
        "case_id": case["case_id"],
        "case_count": 1,
        "record_hash": digest,
        "audit_chain_head": event_hash,
        "preview_only": True,
        "external_model_calls": 0,
    }


__all__ = ["PreviewArchiveError", "seed_preview"]
