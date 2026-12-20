"""Absolute credential leases and expiry cleanup over v7/v9 storage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import re
import sqlite3
import sys
from pathlib import Path
from typing import Callable
import uuid


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
V7_ROOT = HERE.parent / "v7"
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
Clock = Callable[[], datetime]


class CredentialLeaseError(BackendError):
    """Credential lease operation is invalid."""


@dataclass(frozen=True)
class LeasePolicy:
    ttl_seconds: int = 3_600
    clock: Clock = lambda: datetime.now(timezone.utc)

    def validate(self) -> None:
        if (
            not isinstance(self.ttl_seconds, int)
            or isinstance(self.ttl_seconds, bool)
            or not 1 <= self.ttl_seconds <= 2_592_000
        ):
            raise ValueError("租约有效期必须在 1 至 2592000 秒之间")
        if not callable(self.clock):
            raise ValueError("租约时钟必须可调用")


@dataclass(frozen=True)
class LeaseSummary:
    lease_id: str
    room_id: str
    actor_id: str
    issued_at: str
    expires_at: str


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("租约时钟必须返回带时区时间")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


class CredentialLeaseService:
    """Issue, enforce and clean absolute participant-capability leases."""

    def __init__(
        self,
        backend: DurableRelationshipBackend,
        policy: LeasePolicy | None = None,
    ) -> None:
        if not isinstance(backend, DurableRelationshipBackend):
            raise TypeError("需要 v7 DurableRelationshipBackend")
        self.backend = backend
        self.database_path = backend.database_path
        self.policy = policy or LeasePolicy()
        self.policy.validate()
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
                CREATE TABLE IF NOT EXISTS credential_leases (
                    lease_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    room_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    retired_at TEXT,
                    retirement_reason TEXT,
                    FOREIGN KEY (token_hash)
                        REFERENCES actor_capabilities(token_hash)
                        ON DELETE CASCADE,
                    FOREIGN KEY (room_id, actor_id)
                        REFERENCES actors(room_id, actor_id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_leases_actor_active
                    ON credential_leases(
                        room_id, actor_id, retired_at, expires_at
                    );
                CREATE INDEX IF NOT EXISTS idx_leases_active_expiry
                    ON credential_leases(retired_at, expires_at);
                CREATE TABLE IF NOT EXISTS credential_lease_events (
                    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    lease_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    FOREIGN KEY (lease_id)
                        REFERENCES credential_leases(lease_id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_lease_events_lease
                    ON credential_lease_events(lease_id, event_seq);
                """
            )
        finally:
            connection.close()

    @staticmethod
    def _validate_shape(capability: ActorCapability) -> None:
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

    def _now(self) -> datetime:
        now = self.policy.clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise CredentialLeaseError("租约时钟必须返回带时区时间")
        return now.astimezone(timezone.utc)

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        *,
        lease_id: str,
        event_type: str,
        occurred_at: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO credential_lease_events(
                lease_id, event_type, occurred_at
            ) VALUES (?, ?, ?)
            """,
            (lease_id, event_type, occurred_at),
        )

    def register_many(
        self,
        capabilities: list[ActorCapability],
    ) -> list[LeaseSummary]:
        if not capabilities:
            raise CredentialLeaseError("至少需要一枚参与者能力")
        for capability in capabilities:
            self._validate_shape(capability)
        now = self._now()
        issued_at = _iso(now)
        expires_at = _iso(now + timedelta(seconds=self.policy.ttl_seconds))
        summaries: list[LeaseSummary] = []
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            for capability in capabilities:
                token_hash = _token_hash(capability.token)
                active = connection.execute(
                    """
                    SELECT 1 FROM actor_capabilities
                    WHERE token_hash=? AND room_id=? AND actor_id=?
                      AND revoked_at IS NULL
                    """,
                    (
                        token_hash,
                        capability.room_id,
                        capability.actor_id,
                    ),
                ).fetchone()
                if active is None:
                    raise CapabilityError("只能为当前有效的参与者能力登记租约")
                lease_id = f"lease-{uuid.uuid4().hex}"
                connection.execute(
                    """
                    INSERT INTO credential_leases(
                        lease_id, token_hash, room_id, actor_id,
                        issued_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lease_id,
                        token_hash,
                        capability.room_id,
                        capability.actor_id,
                        issued_at,
                        expires_at,
                    ),
                )
                self._event(
                    connection,
                    lease_id=lease_id,
                    event_type="issued",
                    occurred_at=issued_at,
                )
                summaries.append(
                    LeaseSummary(
                        lease_id=lease_id,
                        room_id=capability.room_id,
                        actor_id=capability.actor_id,
                        issued_at=issued_at,
                        expires_at=expires_at,
                    )
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return summaries

    def register(self, capability: ActorCapability) -> LeaseSummary:
        return self.register_many([capability])[0]

    def _expire_row(
        self,
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        now_iso: str,
    ) -> bool:
        changed = connection.execute(
            """
            UPDATE credential_leases
            SET retired_at=?, retirement_reason='expired'
            WHERE lease_id=? AND retired_at IS NULL
            """,
            (now_iso, row["lease_id"]),
        ).rowcount
        if changed != 1:
            return False
        connection.execute(
            """
            UPDATE actor_capabilities
            SET revoked_at=?
            WHERE token_hash=? AND revoked_at IS NULL
            """,
            (now_iso, row["token_hash"]),
        )
        connection.execute(
            """
            UPDATE credential_rotations
            SET status='expired', updated_at=?
            WHERE replacement_token_hash=? AND status='pending'
            """,
            (now_iso, row["token_hash"]),
        )
        self._event(
            connection,
            lease_id=row["lease_id"],
            event_type="expired",
            occurred_at=now_iso,
        )
        return True

    def require_active(self, capability: ActorCapability) -> None:
        self._validate_shape(capability)
        token_hash = _token_hash(capability.token)
        now = self._now()
        now_iso = _iso(now)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT l.*, c.revoked_at AS capability_revoked_at
                FROM credential_leases l
                JOIN actor_capabilities c ON c.token_hash=l.token_hash
                WHERE l.token_hash=? AND l.room_id=? AND l.actor_id=?
                """,
                (token_hash, capability.room_id, capability.actor_id),
            ).fetchone()
            if row is None:
                # A capability created outside the lease service must not retain
                # access merely because v10 has never seen it before.
                connection.execute(
                    """
                    UPDATE actor_capabilities
                    SET revoked_at=?
                    WHERE token_hash=? AND room_id=? AND actor_id=?
                      AND revoked_at IS NULL
                    """,
                    (
                        now_iso,
                        token_hash,
                        capability.room_id,
                        capability.actor_id,
                    ),
                )
                connection.commit()
                raise CapabilityError("能力没有有效租约、已经撤销或不属于当前参与者")
            if (
                row["retired_at"] is not None
                or row["capability_revoked_at"] is not None
            ):
                raise CapabilityError("能力没有有效租约、已经撤销或不属于当前参与者")
            if row["expires_at"] <= now_iso:
                self._expire_row(connection, row, now_iso)
                connection.commit()
                raise CapabilityError("参与者能力租约已经过期")
            connection.rollback()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()

    def cleanup_expired(self) -> list[str]:
        now = self._now()
        now_iso = _iso(now)
        expired: list[str] = []
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT * FROM credential_leases
                WHERE retired_at IS NULL AND expires_at<=?
                ORDER BY expires_at, lease_id
                """,
                (now_iso,),
            ).fetchall()
            for row in rows:
                if self._expire_row(connection, row, now_iso):
                    expired.append(row["lease_id"])
            connection.commit()
            return expired
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def reconcile_revoked(self) -> list[str]:
        now_iso = _iso(self._now())
        retired: list[str] = []
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT l.*
                FROM credential_leases l
                JOIN actor_capabilities c ON c.token_hash=l.token_hash
                WHERE l.retired_at IS NULL AND c.revoked_at IS NOT NULL
                ORDER BY l.lease_id
                """
            ).fetchall()
            for row in rows:
                updated = connection.execute(
                    """
                    UPDATE credential_leases
                    SET retired_at=?, retirement_reason='capability_revoked'
                    WHERE lease_id=? AND retired_at IS NULL
                    """,
                    (now_iso, row["lease_id"]),
                ).rowcount
                if updated == 1:
                    self._event(
                        connection,
                        lease_id=row["lease_id"],
                        event_type="retired",
                        occurred_at=now_iso,
                    )
                    retired.append(row["lease_id"])
            connection.commit()
            return retired
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def history(
        self,
        capability: ActorCapability,
    ) -> dict[str, object]:
        self.require_active(capability)
        connection = self._connect()
        try:
            leases = connection.execute(
                """
                SELECT lease_id, issued_at, expires_at, retired_at,
                       retirement_reason
                FROM credential_leases
                WHERE room_id=? AND actor_id=?
                ORDER BY issued_at, lease_id
                """,
                (capability.room_id, capability.actor_id),
            ).fetchall()
            events = connection.execute(
                """
                SELECT e.event_seq, e.lease_id, e.event_type, e.occurred_at
                FROM credential_lease_events e
                JOIN credential_leases l ON l.lease_id=e.lease_id
                WHERE l.room_id=? AND l.actor_id=?
                ORDER BY e.event_seq
                """,
                (capability.room_id, capability.actor_id),
            ).fetchall()
            return {
                "ttl_seconds": self.policy.ttl_seconds,
                "leases": [dict(row) for row in leases],
                "events": [dict(row) for row in events],
            }
        finally:
            connection.close()


__all__ = [
    "CredentialLeaseError",
    "CredentialLeaseService",
    "LeasePolicy",
    "LeaseSummary",
]
