"""Two-phase participant capability rotation over the v7 capability table."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import re
import secrets
import sqlite3
import sys
from pathlib import Path
import uuid


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
V1_ROOT = HERE.parent / "v1"
for path in (V1_ROOT, V7_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from durable_backend import (  # noqa: E402
    ActorCapability,
    BackendError,
    CapabilityError,
    DurableRelationshipBackend,
)


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_MAX_TOKEN_LENGTH = 256


class CredentialLifecycleError(BackendError):
    """Credential lifecycle operation is invalid."""


class CredentialRotationConflict(CredentialLifecycleError):
    """Rotation state cannot accept the requested transition."""


@dataclass(frozen=True)
class RotationIssue:
    rotation_id: str
    room_id: str
    actor_id: str
    replacement_token: str


@dataclass(frozen=True)
class RotationOutcome:
    rotation_id: str
    status: str
    old_revoked: bool
    superseded_count: int
    already_completed: bool = False
    already_aborted: bool = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class CredentialLifecycleService:
    """Issue, finalize, abort and audit two-phase capability rotations."""

    def __init__(self, backend: DurableRelationshipBackend) -> None:
        if not isinstance(backend, DurableRelationshipBackend):
            raise TypeError("需要 v7 DurableRelationshipBackend")
        self.backend = backend
        self.database_path = backend.database_path
        self._initialize_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path,
            timeout=5.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    def _initialize_schema(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA secure_delete = ON")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS credential_rotations (
                    rotation_id TEXT PRIMARY KEY,
                    room_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    old_token_hash TEXT NOT NULL,
                    replacement_token_hash TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (room_id, actor_id)
                        REFERENCES actors(room_id, actor_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_rotations_old_status
                    ON credential_rotations(
                        old_token_hash, status, rotation_id
                    );
                CREATE INDEX IF NOT EXISTS idx_rotations_replacement
                    ON credential_rotations(replacement_token_hash);
                CREATE TABLE IF NOT EXISTS credential_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    rotation_id TEXT NOT NULL,
                    room_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    FOREIGN KEY (rotation_id)
                        REFERENCES credential_rotations(rotation_id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_credential_events_actor
                    ON credential_events(room_id, actor_id, event_seq);
                """
            )
        finally:
            connection.close()

    @staticmethod
    def _validate_capability_shape(capability: ActorCapability) -> None:
        if not isinstance(capability, ActorCapability):
            raise CapabilityError("缺少参与者能力凭据")
        if (
            not _SAFE_ID.fullmatch(capability.room_id)
            or not _SAFE_ID.fullmatch(capability.actor_id)
            or not isinstance(capability.token, str)
            or not capability.token
            or len(capability.token) > _MAX_TOKEN_LENGTH
        ):
            raise CapabilityError("参与者能力凭据格式无效")

    def _active_token(
        self,
        connection: sqlite3.Connection,
        capability: ActorCapability,
    ) -> sqlite3.Row:
        self._validate_capability_shape(capability)
        row = connection.execute(
            """
            SELECT room_id, actor_id, revoked_at
            FROM actor_capabilities
            WHERE token_hash=? AND room_id=? AND actor_id=?
            """,
            (
                _token_hash(capability.token),
                capability.room_id,
                capability.actor_id,
            ),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise CapabilityError("本机能力凭据无效、越权或已经撤销")
        return row

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        *,
        rotation_id: str,
        room_id: str,
        actor_id: str,
        event_type: str,
        occurred_at: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO credential_events(
                rotation_id, room_id, actor_id, event_type, occurred_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (rotation_id, room_id, actor_id, event_type, occurred_at),
        )

    def prepare(self, capability: ActorCapability) -> RotationIssue:
        """Issue a replacement while deliberately keeping the old token active."""

        self._validate_capability_shape(capability)
        old_hash = _token_hash(capability.token)
        rotation_id = f"rotation-{uuid.uuid4().hex}"
        replacement_token = secrets.token_urlsafe(32)
        replacement_hash = _token_hash(replacement_token)
        now = _now()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            self._active_token(connection, capability)
            connection.execute(
                """
                INSERT INTO actor_capabilities(
                    token_hash, room_id, actor_id, issued_at, revoked_at
                ) VALUES (?, ?, ?, ?, NULL)
                """,
                (
                    replacement_hash,
                    capability.room_id,
                    capability.actor_id,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO credential_rotations(
                    rotation_id, room_id, actor_id, old_token_hash,
                    replacement_token_hash, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    rotation_id,
                    capability.room_id,
                    capability.actor_id,
                    old_hash,
                    replacement_hash,
                    now,
                    now,
                ),
            )
            self._event(
                connection,
                rotation_id=rotation_id,
                room_id=capability.room_id,
                actor_id=capability.actor_id,
                event_type="prepared",
                occurred_at=now,
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return RotationIssue(
            rotation_id=rotation_id,
            room_id=capability.room_id,
            actor_id=capability.actor_id,
            replacement_token=replacement_token,
        )

    def finalize(
        self,
        rotation_id: str,
        replacement: ActorCapability,
    ) -> RotationOutcome:
        """Confirm the replacement, revoke the old token and orphan siblings."""

        if not isinstance(rotation_id, str) or not _SAFE_ID.fullmatch(rotation_id):
            raise CredentialLifecycleError("轮换编号格式无效")
        self._validate_capability_shape(replacement)
        replacement_hash = _token_hash(replacement.token)
        now = _now()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM credential_rotations WHERE rotation_id=?",
                (rotation_id,),
            ).fetchone()
            if row is None:
                raise CredentialLifecycleError("轮换记录不存在")
            if (
                row["room_id"] != replacement.room_id
                or row["actor_id"] != replacement.actor_id
                or row["replacement_token_hash"] != replacement_hash
            ):
                raise CapabilityError("替代能力与轮换记录不匹配")
            self._active_token(connection, replacement)
            if row["status"] == "completed":
                connection.rollback()
                return RotationOutcome(
                    rotation_id=rotation_id,
                    status="completed",
                    old_revoked=False,
                    superseded_count=0,
                    already_completed=True,
                )
            if row["status"] != "pending":
                raise CredentialRotationConflict(
                    f"轮换状态为 {row['status']}，不能确认"
                )

            old_update = connection.execute(
                """
                UPDATE actor_capabilities
                SET revoked_at=?
                WHERE token_hash=? AND revoked_at IS NULL
                """,
                (now, row["old_token_hash"]),
            )
            old_revoked = old_update.rowcount == 1
            siblings = connection.execute(
                """
                SELECT rotation_id, replacement_token_hash
                FROM credential_rotations
                WHERE old_token_hash=? AND status='pending'
                  AND rotation_id<>?
                """,
                (row["old_token_hash"], rotation_id),
            ).fetchall()
            for sibling in siblings:
                connection.execute(
                    """
                    UPDATE actor_capabilities
                    SET revoked_at=?
                    WHERE token_hash=? AND revoked_at IS NULL
                    """,
                    (now, sibling["replacement_token_hash"]),
                )
                connection.execute(
                    """
                    UPDATE credential_rotations
                    SET status='superseded', updated_at=?
                    WHERE rotation_id=?
                    """,
                    (now, sibling["rotation_id"]),
                )
                self._event(
                    connection,
                    rotation_id=sibling["rotation_id"],
                    room_id=row["room_id"],
                    actor_id=row["actor_id"],
                    event_type="superseded",
                    occurred_at=now,
                )
            connection.execute(
                """
                UPDATE credential_rotations
                SET status='completed', updated_at=?
                WHERE rotation_id=?
                """,
                (now, rotation_id),
            )
            self._event(
                connection,
                rotation_id=rotation_id,
                room_id=row["room_id"],
                actor_id=row["actor_id"],
                event_type="finalized",
                occurred_at=now,
            )
            connection.commit()
            return RotationOutcome(
                rotation_id=rotation_id,
                status="completed",
                old_revoked=old_revoked,
                superseded_count=len(siblings),
            )
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def abort(
        self,
        rotation_id: str,
        replacement: ActorCapability,
    ) -> RotationOutcome:
        """Revoke only the replacement and leave the old credential active."""

        if not isinstance(rotation_id, str) or not _SAFE_ID.fullmatch(rotation_id):
            raise CredentialLifecycleError("轮换编号格式无效")
        self._validate_capability_shape(replacement)
        replacement_hash = _token_hash(replacement.token)
        now = _now()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM credential_rotations WHERE rotation_id=?",
                (rotation_id,),
            ).fetchone()
            if row is None:
                raise CredentialLifecycleError("轮换记录不存在")
            if (
                row["room_id"] != replacement.room_id
                or row["actor_id"] != replacement.actor_id
                or row["replacement_token_hash"] != replacement_hash
            ):
                raise CapabilityError("替代能力与轮换记录不匹配")
            if row["status"] == "aborted":
                connection.rollback()
                return RotationOutcome(
                    rotation_id=rotation_id,
                    status="aborted",
                    old_revoked=False,
                    superseded_count=0,
                    already_aborted=True,
                )
            if row["status"] != "pending":
                raise CredentialRotationConflict(
                    f"轮换状态为 {row['status']}，不能放弃"
                )
            self._active_token(connection, replacement)
            connection.execute(
                """
                UPDATE actor_capabilities
                SET revoked_at=?
                WHERE token_hash=? AND revoked_at IS NULL
                """,
                (now, replacement_hash),
            )
            connection.execute(
                """
                UPDATE credential_rotations
                SET status='aborted', updated_at=?
                WHERE rotation_id=?
                """,
                (now, rotation_id),
            )
            old = connection.execute(
                "SELECT revoked_at FROM actor_capabilities WHERE token_hash=?",
                (row["old_token_hash"],),
            ).fetchone()
            self._event(
                connection,
                rotation_id=rotation_id,
                room_id=row["room_id"],
                actor_id=row["actor_id"],
                event_type="aborted",
                occurred_at=now,
            )
            connection.commit()
            return RotationOutcome(
                rotation_id=rotation_id,
                status="aborted",
                old_revoked=bool(old and old["revoked_at"] is not None),
                superseded_count=0,
            )
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def history(
        self,
        capability: ActorCapability,
    ) -> list[dict[str, object]]:
        connection = self._connect()
        try:
            self._active_token(connection, capability)
            rows = connection.execute(
                """
                SELECT event_seq, rotation_id, event_type, occurred_at
                FROM credential_events
                WHERE room_id=? AND actor_id=?
                ORDER BY event_seq
                """,
                (capability.room_id, capability.actor_id),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()


__all__ = [
    "CredentialLifecycleError",
    "CredentialLifecycleService",
    "CredentialRotationConflict",
    "RotationIssue",
    "RotationOutcome",
]
