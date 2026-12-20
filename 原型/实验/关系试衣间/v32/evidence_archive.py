"""SQLite archive of DPAPI-sealed v31 wording evidence.

The archive copies only already-protected vault bytes. Candidate wording and
review bodies stay encrypted at rest and are decrypted by the runtime only
for the lifetime needed to assemble the in-memory workbench.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid


STORE_SCHEMA = "relationship-fitting-room-v32-sealed-evidence-archive-v1"
GENESIS_HASH = "0" * 64
MAX_SEALED_BLOB_BYTES = 8 * 1024 * 1024
MAX_SEALED_BLOBS = 8


class EvidenceArchiveError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def default_store_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "relationship-fitting-room"
        / "reviewed-expression-workbench-v32.sqlite3"
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _event_hash(event: dict[str, Any]) -> str:
    material = {
        key: event[key]
        for key in (
            "event_seq",
            "event_id",
            "event_type",
            "archive_id",
            "archive_hash",
            "created_at",
            "prev_hash",
        )
    }
    return _canonical_sha256(material)


class SealedEvidenceArchive:
    """Persist exact encrypted evidence blobs with a small audit chain."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path) if path is not None else default_store_path()
        ).expanduser().resolve()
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
                CREATE TABLE IF NOT EXISTS evidence_archives (
                    archive_id TEXT PRIMARY KEY,
                    archive_hash TEXT NOT NULL,
                    batch_count INTEGER NOT NULL CHECK (
                        batch_count BETWEEN 1 AND 8
                    ),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sealed_evidence_blobs (
                    archive_id TEXT NOT NULL,
                    batch_index INTEGER NOT NULL,
                    file_name TEXT NOT NULL,
                    ciphertext BLOB NOT NULL,
                    ciphertext_sha256 TEXT NOT NULL,
                    ciphertext_bytes INTEGER NOT NULL,
                    FOREIGN KEY (archive_id)
                        REFERENCES evidence_archives(archive_id)
                        ON DELETE RESTRICT,
                    PRIMARY KEY (archive_id, batch_index)
                );

                CREATE TABLE IF NOT EXISTS evidence_archive_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    archive_id TEXT NOT NULL UNIQUE,
                    archive_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (archive_id)
                        REFERENCES evidence_archives(archive_id)
                        ON DELETE RESTRICT
                );
                """
            )

    def _read_sources(
        self,
        source_paths: list[Path],
    ) -> tuple[str, str, list[dict[str, Any]]]:
        if (
            not isinstance(source_paths, list)
            or not 1 <= len(source_paths) <= MAX_SEALED_BLOBS
        ):
            raise EvidenceArchiveError(
                "证据密文批次数量无效",
                code="ARCHIVE_SOURCE_COUNT_INVALID",
            )
        rows: list[dict[str, Any]] = []
        seen_names: set[str] = set()
        for index, raw_path in enumerate(source_paths):
            path = Path(raw_path).expanduser().resolve()
            if not path.is_file() or path.name in seen_names:
                raise EvidenceArchiveError(
                    "证据密文文件缺失或重复",
                    code="ARCHIVE_SOURCE_INVALID",
                )
            seen_names.add(path.name)
            ciphertext = path.read_bytes()
            if not 0 < len(ciphertext) <= MAX_SEALED_BLOB_BYTES:
                raise EvidenceArchiveError(
                    "证据密文大小无效",
                    code="ARCHIVE_SOURCE_INVALID",
                )
            rows.append(
                {
                    "batch_index": index + 1,
                    "file_name": path.name,
                    "ciphertext": ciphertext,
                    "ciphertext_sha256": hashlib.sha256(
                        ciphertext
                    ).hexdigest(),
                    "ciphertext_bytes": len(ciphertext),
                }
            )
        archive_material = [
            {
                "batch_index": row["batch_index"],
                "ciphertext_sha256": row["ciphertext_sha256"],
            }
            for row in rows
        ]
        archive_hash = _canonical_sha256(archive_material)
        archive_id = f"evidence-{archive_hash[:16]}"
        return archive_id, archive_hash, rows

    def ensure_imported(self, source_paths: list[Path]) -> dict[str, Any]:
        """Import once, or verify and return the already archived source."""

        archive_id, archive_hash, rows = self._read_sources(source_paths)
        created = _now()
        event_id = f"evt-{uuid.uuid4().hex[:16]}"
        with self._lock:
            existing = self.list_archives()
            if existing:
                if len(existing) != 1:
                    raise EvidenceArchiveError(
                        "证据归档数量异常",
                        code="ARCHIVE_STATE_INVALID",
                    )
                current = existing[0]
                if (
                    current["archive_id"] != archive_id
                    or current["archive_hash"] != archive_hash
                ):
                    raise EvidenceArchiveError(
                        "现有证据归档与指定来源不一致",
                        code="ARCHIVE_SOURCE_MISMATCH",
                    )
                report = self.verify_integrity()
                if not report["ok"]:
                    raise EvidenceArchiveError(
                        "证据密文归档完整性校验失败",
                        code="ARCHIVE_INTEGRITY_ERROR",
                    )
                return current
            with closing(self._connect()) as connection:
                try:
                    connection.execute("BEGIN IMMEDIATE")
                    previous = connection.execute(
                        "SELECT event_hash FROM evidence_archive_events "
                        "ORDER BY event_seq DESC LIMIT 1"
                    ).fetchone()
                    previous_hash = (
                        GENESIS_HASH
                        if previous is None
                        else previous["event_hash"]
                    )
                    connection.execute(
                        "INSERT INTO evidence_archives("
                        "archive_id, archive_hash, batch_count, created_at"
                        ") VALUES (?, ?, ?, ?)",
                        (
                            archive_id,
                            archive_hash,
                            len(rows),
                            created,
                        ),
                    )
                    for row in rows:
                        connection.execute(
                            "INSERT INTO sealed_evidence_blobs("
                            "archive_id, batch_index, file_name, ciphertext, "
                            "ciphertext_sha256, ciphertext_bytes"
                            ") VALUES (?, ?, ?, ?, ?, ?)",
                            (
                                archive_id,
                                row["batch_index"],
                                row["file_name"],
                                sqlite3.Binary(row["ciphertext"]),
                                row["ciphertext_sha256"],
                                row["ciphertext_bytes"],
                            ),
                        )
                    cursor = connection.execute(
                        "INSERT INTO evidence_archive_events("
                        "event_id, event_type, archive_id, archive_hash, "
                        "created_at, prev_hash, event_hash"
                        ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            event_id,
                            "sealed_evidence_imported",
                            archive_id,
                            archive_hash,
                            created,
                            previous_hash,
                            "pending",
                        ),
                    )
                    event_seq = int(cursor.lastrowid)
                    event = {
                        "event_seq": event_seq,
                        "event_id": event_id,
                        "event_type": "sealed_evidence_imported",
                        "archive_id": archive_id,
                        "archive_hash": archive_hash,
                        "created_at": created,
                        "prev_hash": previous_hash,
                    }
                    connection.execute(
                        "UPDATE evidence_archive_events SET event_hash = ? "
                        "WHERE event_seq = ?",
                        (_event_hash(event), event_seq),
                    )
                    connection.execute("COMMIT")
                except Exception:
                    connection.execute("ROLLBACK")
                    raise
        return {
            "archive_id": archive_id,
            "archive_hash": archive_hash,
            "batch_count": len(rows),
            "created_at": created,
        }

    def list_archives(self) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT archive_id, archive_hash, batch_count, created_at "
                "FROM evidence_archives ORDER BY rowid"
            ).fetchall()
        return [dict(row) for row in rows]

    def load_sealed(self, archive_id: str) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT batch_index, file_name, ciphertext, "
                "ciphertext_sha256, ciphertext_bytes "
                "FROM sealed_evidence_blobs WHERE archive_id = ? "
                "ORDER BY batch_index",
                (archive_id,),
            ).fetchall()
        if not rows:
            raise EvidenceArchiveError(
                "找不到证据密文归档",
                code="ARCHIVE_NOT_FOUND",
            )
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["ciphertext"] = bytes(item["ciphertext"])
            result.append(item)
        return result

    def verify_integrity(self) -> dict[str, Any]:
        errors: list[str] = []
        with self._lock, closing(self._connect()) as connection:
            archives = connection.execute(
                "SELECT archive_id, archive_hash, batch_count, created_at "
                "FROM evidence_archives ORDER BY rowid"
            ).fetchall()
            blobs = connection.execute(
                "SELECT archive_id, batch_index, ciphertext, "
                "ciphertext_sha256, ciphertext_bytes "
                "FROM sealed_evidence_blobs ORDER BY archive_id, batch_index"
            ).fetchall()
            events = connection.execute(
                "SELECT event_seq, event_id, event_type, archive_id, "
                "archive_hash, created_at, prev_hash, event_hash "
                "FROM evidence_archive_events ORDER BY event_seq"
            ).fetchall()
        previous_hash = GENESIS_HASH
        event_by_archive: dict[str, sqlite3.Row] = {}
        for event in events:
            item = dict(event)
            try:
                if item["prev_hash"] != previous_hash:
                    errors.append(
                        "audit chain link mismatch at "
                        f"event {item['event_seq']}"
                    )
                if _event_hash(item) != item["event_hash"]:
                    errors.append(
                        "audit event hash mismatch at "
                        f"event {item['event_seq']}"
                    )
            except (KeyError, TypeError):
                errors.append(
                    "audit event shape invalid at "
                    f"event {item.get('event_seq')}"
                )
            previous_hash = str(item.get("event_hash", ""))
            event_by_archive[str(item.get("archive_id"))] = event
        by_archive: dict[str, list[sqlite3.Row]] = {}
        for blob in blobs:
            by_archive.setdefault(blob["archive_id"], []).append(blob)
        for archive in archives:
            archive_id = archive["archive_id"]
            rows = by_archive.get(archive_id, [])
            if len(rows) != archive["batch_count"]:
                errors.append(f"archive {archive_id} batch count mismatch")
            material: list[dict[str, Any]] = []
            for expected_index, row in enumerate(rows, start=1):
                ciphertext = bytes(row["ciphertext"])
                digest = hashlib.sha256(ciphertext).hexdigest()
                if (
                    row["batch_index"] != expected_index
                    or len(ciphertext) != row["ciphertext_bytes"]
                    or digest != row["ciphertext_sha256"]
                ):
                    errors.append(
                        f"sealed blob integrity mismatch in {archive_id} "
                        f"batch {expected_index}"
                    )
                material.append(
                    {
                        "batch_index": row["batch_index"],
                        "ciphertext_sha256": row["ciphertext_sha256"],
                    }
                )
            if _canonical_sha256(material) != archive["archive_hash"]:
                errors.append(f"archive hash mismatch for {archive_id}")
            event = event_by_archive.get(archive_id)
            if (
                event is None
                or event["event_type"] != "sealed_evidence_imported"
                or event["archive_hash"] != archive["archive_hash"]
            ):
                errors.append(f"archive audit event mismatch for {archive_id}")
        return {
            "ok": not errors,
            "schema": STORE_SCHEMA,
            "database": str(self.path),
            "checked_archives": len(archives),
            "checked_blobs": len(blobs),
            "checked_events": len(events),
            "plaintext_persisted_in_archive": False,
            "errors": errors,
        }


__all__ = [
    "EvidenceArchiveError",
    "GENESIS_HASH",
    "MAX_SEALED_BLOB_BYTES",
    "MAX_SEALED_BLOBS",
    "STORE_SCHEMA",
    "SealedEvidenceArchive",
    "default_store_path",
]
