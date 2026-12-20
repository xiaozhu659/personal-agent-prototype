"""Durable local protocol backend for the isolated two-person rehearsal."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import uuid
from typing import Callable, Mapping


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from models import (  # noqa: E402
    CandidateStatus,
    InitiativeDecision,
)
from state_codec import encode_room, restore_room  # noqa: E402


SCHEMA_VERSION = 1
GENESIS_HASH = "0" * 64
_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class BackendError(ValueError):
    """Base error for durable protocol commands."""


class StaleRevisionError(BackendError):
    def __init__(self, expected: int, current: int) -> None:
        super().__init__(
            f"房间版本已变化：请求基于 {expected}，当前为 {current}；请重新读取后再提交"
        )
        self.expected = expected
        self.current = current


class IdempotencyConflict(BackendError):
    """A command id was reused for a different actor, action or payload."""


class LifecycleError(BackendError):
    """The requested command is invalid in the current protocol lifecycle."""


class CapabilityError(PermissionError):
    """A local actor capability is missing, wrong-room or revoked."""


@dataclass(frozen=True)
class ActorCapability:
    room_id: str
    actor_id: str
    token: str = field(repr=False)


@dataclass(frozen=True)
class ProvisionedRoom:
    room_id: str
    fixture_key: str
    participants: tuple[str, ...]
    capabilities: tuple[ActorCapability, ...]
    revision: int
    lifecycle_state: str


@dataclass(frozen=True)
class CommandResult:
    room_id: str
    command_id: str
    revision: int
    lifecycle_state: str
    event_hash: str
    state_digest: str
    replayed: bool = False


@dataclass(frozen=True)
class IntegrityReport:
    room_id: str
    ok: bool
    checked_revisions: int
    checked_events: int
    failures: tuple[str, ...]


RoomFactory = Callable[[], tuple[object, object]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _require_id(value: object, label: str) -> str:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise BackendError(f"{label} 必须是以字母或数字开头的 1 至 128 位安全编号")
    return value


def _text(value: object, label: str, *, required: bool = False) -> str:
    if not isinstance(value, str):
        raise BackendError(f"{label} 必须是文本")
    cleaned = value.strip()
    if required and not cleaned:
        raise BackendError(f"{label} 不能为空")
    if len(cleaned) > 2000:
        raise BackendError(f"{label} 不能超过 2000 字")
    return cleaned


def _boolean(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise BackendError(f"{label} 必须是布尔值")
    return value


def _exact_payload(
    payload: dict[str, object],
    *,
    allowed: set[str],
    required: set[str] = frozenset(),
) -> None:
    extra = set(payload) - allowed
    missing = required - set(payload)
    if extra:
        raise BackendError(f"动作包含未知字段：{', '.join(sorted(extra))}")
    if missing:
        raise BackendError(f"动作缺少字段：{', '.join(sorted(missing))}")


class DurableRelationshipBackend:
    """SQLite-backed command service with optimistic concurrency and replay."""

    def __init__(
        self,
        database_path: str | Path,
        fixtures: Mapping[str, RoomFactory],
    ) -> None:
        self.database_path = Path(database_path).expanduser().resolve()
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        if not fixtures:
            raise ValueError("至少需要登记一种离线房间夹具")
        self._fixtures = dict(fixtures)
        self._initialize_schema()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=5.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = FULL")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize_schema(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA secure_delete = ON")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS rooms (
                    room_id TEXT PRIMARY KEY,
                    fixture_key TEXT NOT NULL,
                    schema_version INTEGER NOT NULL,
                    lifecycle_state TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    state_json TEXT NOT NULL,
                    state_digest TEXT NOT NULL,
                    last_event_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS room_states (
                    room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL,
                    lifecycle_state TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    state_digest TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (room_id, revision)
                );
                CREATE TABLE IF NOT EXISTS actors (
                    room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
                    actor_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    synthetic INTEGER NOT NULL,
                    PRIMARY KEY (room_id, actor_id)
                );
                CREATE TABLE IF NOT EXISTS actor_capabilities (
                    token_hash TEXT PRIMARY KEY,
                    room_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    revoked_at TEXT,
                    FOREIGN KEY (room_id, actor_id)
                        REFERENCES actors(room_id, actor_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS commands (
                    room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
                    command_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    expected_revision INTEGER NOT NULL,
                    result_revision INTEGER NOT NULL,
                    response_json TEXT NOT NULL,
                    committed_at TEXT NOT NULL,
                    PRIMARY KEY (room_id, command_id)
                );
                CREATE TABLE IF NOT EXISTS events (
                    room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL,
                    command_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    state_digest TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    PRIMARY KEY (room_id, revision),
                    FOREIGN KEY (room_id, command_id)
                        REFERENCES commands(room_id, command_id)
                );
                CREATE INDEX IF NOT EXISTS idx_events_room_revision
                    ON events(room_id, revision);
                """
            )

    def _fixture(self, fixture_key: str):
        try:
            factory = self._fixtures[fixture_key]
        except KeyError as exc:
            raise BackendError(f"未登记的离线夹具：{fixture_key}") from exc
        room, coordinator = factory()
        if len(room.participants) != 2 or len(room.profiles) != 2:
            raise BackendError("v7 当前只接受两位参与者的离线房间夹具")
        if not all(owner.startswith("synthetic-") for owner in room.participants):
            raise BackendError("v7 当前只接受明确标记的合成参与者")
        return room, coordinator

    def create_room(
        self,
        room_id: str,
        fixture_key: str,
    ) -> ProvisionedRoom:
        room_id = _require_id(room_id, "房间编号")
        room, _ = self._fixture(fixture_key)
        now = _now()
        protocol = {
            "protocol_id": f"protocol-{uuid.uuid4().hex}",
            "lifecycle_state": "draft",
            "activation_votes": [],
            "resume_votes": [],
            "completion_votes": [],
            "lifecycle_reason": "",
            "created_at": now,
            "updated_at": now,
        }
        state = {"room": encode_room(room), "protocol": protocol}
        state_json = _canonical(state)
        state_digest = _digest(state)
        capabilities = tuple(
            ActorCapability(
                room_id=room_id,
                actor_id=owner,
                token=secrets.token_urlsafe(32),
            )
            for owner in room.participants
        )
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if connection.execute(
                    "SELECT 1 FROM rooms WHERE room_id=?",
                    (room_id,),
                ).fetchone():
                    raise BackendError("房间编号已经存在")
                connection.execute(
                    """
                    INSERT INTO rooms(
                        room_id, fixture_key, schema_version, lifecycle_state,
                        revision, state_json, state_digest, last_event_hash,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                    """,
                    (
                        room_id,
                        fixture_key,
                        SCHEMA_VERSION,
                        "draft",
                        state_json,
                        state_digest,
                        GENESIS_HASH,
                        now,
                        now,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO room_states(
                        room_id, revision, lifecycle_state, state_json,
                        state_digest, created_at
                    ) VALUES (?, 0, 'draft', ?, ?, ?)
                    """,
                    (room_id, state_json, state_digest, now),
                )
                for owner in room.participants:
                    profile = room.profiles[owner]
                    connection.execute(
                        """
                        INSERT INTO actors(
                            room_id, actor_id, display_name, role, synthetic
                        ) VALUES (?, ?, ?, 'owner', 1)
                        """,
                        (room_id, owner, profile.display_name),
                    )
                for capability in capabilities:
                    connection.execute(
                        """
                        INSERT INTO actor_capabilities(
                            token_hash, room_id, actor_id, issued_at
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (
                            _token_hash(capability.token),
                            room_id,
                            capability.actor_id,
                            now,
                        ),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return ProvisionedRoom(
            room_id=room_id,
            fixture_key=fixture_key,
            participants=room.participants,
            capabilities=capabilities,
            revision=0,
            lifecycle_state="draft",
        )

    def _capability_row(
        self,
        connection: sqlite3.Connection,
        capability: ActorCapability,
    ) -> sqlite3.Row:
        if not isinstance(capability, ActorCapability):
            raise CapabilityError("缺少参与者本机能力凭据")
        _require_id(capability.room_id, "凭据房间编号")
        if not isinstance(capability.token, str) or not capability.token:
            raise CapabilityError("本机能力凭据格式无效")
        row = connection.execute(
            """
            SELECT c.room_id, c.actor_id, c.revoked_at
            FROM actor_capabilities c
            WHERE c.token_hash=? AND c.room_id=? AND c.actor_id=?
            """,
            (
                _token_hash(capability.token),
                capability.room_id,
                capability.actor_id,
            ),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise CapabilityError("本机能力凭据无效、属于其他房间或已经撤销")
        return row

    def _room_row(
        self,
        connection: sqlite3.Connection,
        room_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM rooms WHERE room_id=?",
            (room_id,),
        ).fetchone()
        if row is None:
            raise BackendError("房间不存在")
        return row

    def _decode_room(
        self,
        fixture_key: str,
        state_json: str,
        expected_digest: str = "",
    ):
        try:
            state = json.loads(state_json)
        except json.JSONDecodeError as exc:
            raise BackendError("持久化房间状态不是有效 JSON") from exc
        if (
            not isinstance(state, dict)
            or set(state) != {"room", "protocol"}
            or not isinstance(state["protocol"], dict)
        ):
            raise BackendError("持久化房间状态包装无效")
        if expected_digest and _digest(state) != expected_digest:
            raise BackendError("持久化房间状态摘要不匹配，拒绝继续使用")
        template, coordinator = self._fixture(fixture_key)
        try:
            room = restore_room(type(template), template, state["room"])
        except Exception as exc:
            raise BackendError("持久化房间状态无法恢复") from exc
        return room, coordinator, state

    @staticmethod
    def _protocol_view(protocol: dict[str, object]) -> dict[str, object]:
        return {
            "protocol_id": protocol["protocol_id"],
            "lifecycle_state": protocol["lifecycle_state"],
            "activation_votes": list(protocol["activation_votes"]),
            "resume_votes": list(protocol["resume_votes"]),
            "completion_votes": list(protocol["completion_votes"]),
            "lifecycle_reason": protocol["lifecycle_reason"],
            "created_at": protocol["created_at"],
            "updated_at": protocol["updated_at"],
        }

    def _view_from_rows(
        self,
        actor_id: str,
        room,
        protocol: dict[str, object],
        revision: int,
        state_digest: str,
    ) -> dict[str, object]:
        snapshot = room.snapshot()
        own_clarifications = [
            {
                "request_id": item.request_id,
                "event_id": item.event_id,
                "topic": item.topic,
                "question": item.question,
                "status": item.status.value,
                "reply": item.reply.text if item.reply else "",
                "use_in_simulation": bool(
                    item.reply and item.reply.use_in_simulation
                ),
                "profile_update_requested": bool(
                    item.reply and item.reply.propose_profile_update
                ),
            }
            for item in room.clarifications
            if item.owner_id == actor_id
        ]
        own_candidates = [
            {
                "candidate_id": item.candidate_id,
                "source_request_id": item.source_request_id,
                "text": item.text,
                "status": item.status.value,
                "applied_to_profile": item.applied_to_profile,
            }
            for item in room.profile_candidates
            if item.owner_id == actor_id
        ]
        return {
            "schema": "relationship-fitting-room-v7-durable-view",
            "local_synthetic_only": True,
            "authentication": "revocable_local_actor_capability",
            "actor_id": actor_id,
            "revision": revision,
            "state_digest": state_digest,
            "protocol": self._protocol_view(protocol),
            "room": snapshot,
            "my_clarifications": own_clarifications,
            "my_profile_candidates": own_candidates,
        }

    def view(self, capability: ActorCapability) -> dict[str, object]:
        with self._connect() as connection:
            auth = self._capability_row(connection, capability)
            row = self._room_row(connection, capability.room_id)
            room, _, state = self._decode_room(
                row["fixture_key"],
                row["state_json"],
                row["state_digest"],
            )
            return self._view_from_rows(
                auth["actor_id"],
                room,
                state["protocol"],
                row["revision"],
                row["state_digest"],
            )

    def history(self, capability: ActorCapability) -> list[dict[str, object]]:
        with self._connect() as connection:
            self._capability_row(connection, capability)
            rows = connection.execute(
                """
                SELECT revision, command_id, event_type, actor_id,
                       previous_hash, event_hash, state_digest, occurred_at
                FROM events WHERE room_id=? ORDER BY revision
                """,
                (capability.room_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def snapshot_at(
        self,
        capability: ActorCapability,
        revision: int,
    ) -> dict[str, object]:
        if (
            not isinstance(revision, int)
            or isinstance(revision, bool)
            or revision < 0
        ):
            raise BackendError("历史版本必须是非负整数")
        with self._connect() as connection:
            auth = self._capability_row(connection, capability)
            room_row = self._room_row(connection, capability.room_id)
            row = connection.execute(
                """
                SELECT * FROM room_states
                WHERE room_id=? AND revision=?
                """,
                (capability.room_id, revision),
            ).fetchone()
            if row is None:
                raise BackendError("指定的历史版本不存在")
            try:
                state = json.loads(row["state_json"])
            except json.JSONDecodeError as exc:
                raise BackendError("历史版本不是有效 JSON") from exc
            if _digest(state) != row["state_digest"]:
                raise BackendError("历史版本摘要不匹配，拒绝作为可信快照返回")
            room, _, state = self._decode_room(
                room_row["fixture_key"],
                row["state_json"],
                row["state_digest"],
            )
            return self._view_from_rows(
                auth["actor_id"],
                room,
                state["protocol"],
                revision,
                row["state_digest"],
            )

    @staticmethod
    def _event_hash(
        *,
        room_id: str,
        revision: int,
        command_id: str,
        action: str,
        actor_id: str,
        request_hash: str,
        previous_hash: str,
        state_digest: str,
        occurred_at: str,
    ) -> str:
        return _digest(
            {
                "room_id": room_id,
                "revision": revision,
                "command_id": command_id,
                "action": action,
                "actor_id": actor_id,
                "request_hash": request_hash,
                "previous_hash": previous_hash,
                "state_digest": state_digest,
                "occurred_at": occurred_at,
            }
        )

    def verify_integrity(self, room_id: str) -> IntegrityReport:
        room_id = _require_id(room_id, "房间编号")
        failures: list[str] = []
        checked_states = 0
        checked_events = 0
        with self._connect() as connection:
            room = connection.execute(
                "SELECT * FROM rooms WHERE room_id=?",
                (room_id,),
            ).fetchone()
            if room is None:
                return IntegrityReport(room_id, False, 0, 0, ("房间不存在",))
            states = connection.execute(
                """
                SELECT * FROM room_states
                WHERE room_id=? ORDER BY revision
                """,
                (room_id,),
            ).fetchall()
            expected = list(range(room["revision"] + 1))
            if [row["revision"] for row in states] != expected:
                failures.append("状态版本不连续或缺失")
            latest_digest = ""
            for row in states:
                checked_states += 1
                try:
                    state = json.loads(row["state_json"])
                    actual = _digest(state)
                except (json.JSONDecodeError, TypeError, ValueError):
                    failures.append(f"r{row['revision']} 状态无法解析")
                    continue
                if actual != row["state_digest"]:
                    failures.append(f"r{row['revision']} 状态摘要不匹配")
                latest_digest = row["state_digest"]
            if states and (
                states[-1]["state_digest"] != room["state_digest"]
                or states[-1]["state_json"] != room["state_json"]
            ):
                failures.append("房间当前指针与最新状态版本不一致")
            elif not states:
                latest_digest = room["state_digest"]
            try:
                current_state = json.loads(room["state_json"])
                current_digest = _digest(current_state)
            except (json.JSONDecodeError, TypeError, ValueError):
                current_digest = ""
                failures.append("房间当前状态无法解析")
            if current_digest and current_digest != room["state_digest"]:
                failures.append("房间当前状态摘要不匹配")

            events = connection.execute(
                """
                SELECT e.*, c.action, c.actor_id AS command_actor,
                       c.request_hash
                FROM events e
                LEFT JOIN commands c
                  ON c.room_id=e.room_id AND c.command_id=e.command_id
                WHERE e.room_id=? ORDER BY e.revision
                """,
                (room_id,),
            ).fetchall()
            event_revisions = [row["revision"] for row in events]
            if event_revisions != list(range(1, room["revision"] + 1)):
                failures.append("事件版本不连续或缺失")
            previous_hash = GENESIS_HASH
            for row in events:
                checked_events += 1
                if row["previous_hash"] != previous_hash:
                    failures.append(f"r{row['revision']} 事件前序哈希不匹配")
                if row["action"] is None or row["request_hash"] is None:
                    failures.append(f"r{row['revision']} 缺少对应命令")
                    previous_hash = row["event_hash"]
                    continue
                if row["command_actor"] != row["actor_id"]:
                    failures.append(f"r{row['revision']} 事件与命令参与者不一致")
                actual_event_hash = self._event_hash(
                    room_id=room_id,
                    revision=row["revision"],
                    command_id=row["command_id"],
                    action=row["action"],
                    actor_id=row["actor_id"],
                    request_hash=row["request_hash"],
                    previous_hash=row["previous_hash"],
                    state_digest=row["state_digest"],
                    occurred_at=row["occurred_at"],
                )
                if actual_event_hash != row["event_hash"]:
                    failures.append(f"r{row['revision']} 事件哈希不匹配")
                previous_hash = row["event_hash"]
            if previous_hash != room["last_event_hash"]:
                failures.append("房间最后事件哈希指针不匹配")
        return IntegrityReport(
            room_id=room_id,
            ok=not failures,
            checked_revisions=checked_states,
            checked_events=checked_events,
            failures=tuple(failures),
        )

    @staticmethod
    def _vote(
        protocol: dict[str, object],
        key: str,
        actor_id: str,
        participants: tuple[str, ...],
    ) -> bool:
        votes = list(protocol[key])
        if actor_id in votes:
            raise LifecycleError(f"{actor_id} 已提交本阶段同意，不能重复计票")
        votes.append(actor_id)
        protocol[key] = [owner for owner in participants if owner in votes]
        return set(protocol[key]) == set(participants)

    def _apply_lifecycle(
        self,
        room,
        protocol: dict[str, object],
        actor_id: str,
        action: str,
        payload: dict[str, object],
    ) -> None:
        state = protocol["lifecycle_state"]
        participants = room.participants
        if action == "lifecycle.activate":
            _exact_payload(payload, allowed=set())
            if state != "draft":
                raise LifecycleError("只有草稿协议可以提交启动同意")
            if self._vote(protocol, "activation_votes", actor_id, participants):
                protocol["lifecycle_state"] = "active"
                protocol["activation_votes"] = []
                protocol["lifecycle_reason"] = ""
            return
        if action == "lifecycle.pause":
            _exact_payload(payload, allowed={"reason"})
            if state != "active":
                raise LifecycleError("只有进行中的协议可以暂停")
            reason = _text(payload.get("reason", ""), "暂停原因")
            protocol["lifecycle_state"] = "paused"
            protocol["lifecycle_reason"] = reason
            protocol["resume_votes"] = []
            protocol["completion_votes"] = []
            return
        if action == "lifecycle.resume":
            _exact_payload(payload, allowed=set())
            if state != "paused":
                raise LifecycleError("只有已暂停的协议可以申请恢复")
            if self._vote(protocol, "resume_votes", actor_id, participants):
                protocol["lifecycle_state"] = "active"
                protocol["resume_votes"] = []
                protocol["lifecycle_reason"] = ""
            return
        if action == "lifecycle.complete":
            _exact_payload(payload, allowed=set())
            if state != "active":
                raise LifecycleError("只有进行中的协议可以由双方确认完成")
            if self._vote(protocol, "completion_votes", actor_id, participants):
                protocol["lifecycle_state"] = "completed"
                protocol["completion_votes"] = []
                protocol["lifecycle_reason"] = "双方确认结束本次模拟协议"
            return
        if action == "lifecycle.archive":
            _exact_payload(payload, allowed=set())
            if state not in {"completed", "exited"}:
                raise LifecycleError("只有已完成或已退出的协议可以归档")
            protocol["lifecycle_state"] = "archived"
            protocol["activation_votes"] = []
            protocol["resume_votes"] = []
            protocol["completion_votes"] = []
            return
        raise LifecycleError("未知生命周期动作")

    def _apply_domain(
        self,
        room,
        coordinator,
        actor_id: str,
        action: str,
        payload: dict[str, object],
    ) -> None:
        control = room.human_control(actor_id)
        if action == "initiative.decide":
            _exact_payload(
                payload,
                allowed={"initiative_id", "decision", "note"},
                required={"initiative_id", "decision"},
            )
            decision = payload["decision"]
            if decision not in {"accept", "decline"}:
                raise BackendError("参加决定无效")
            room.decide_initiative(
                control,
                _require_id(payload["initiative_id"], "提议编号"),
                InitiativeDecision(decision),
                _text(payload.get("note", ""), "备注"),
            )
            return
        if action == "event.run":
            _exact_payload(
                payload,
                allowed={"event_id"},
                required={"event_id"},
            )
            room.run_event(_require_id(payload["event_id"], "事件编号"))
            return
        if action == "clarification.answer":
            _exact_payload(
                payload,
                allowed={
                    "request_id",
                    "text",
                    "use_in_simulation",
                    "propose_profile_update",
                },
                required={"request_id", "text"},
            )
            room.answer_clarification(
                control,
                _require_id(payload["request_id"], "追问编号"),
                _text(payload["text"], "回答", required=True),
                use_in_simulation=_boolean(
                    payload.get("use_in_simulation", False),
                    "允许本轮模拟使用",
                ),
                propose_profile_update=_boolean(
                    payload.get("propose_profile_update", False),
                    "形成画像候选",
                ),
            )
            return
        if action == "clarification.keep_unknown":
            _exact_payload(
                payload,
                allowed={"request_id", "note"},
                required={"request_id"},
            )
            room.keep_unknown(
                control,
                _require_id(payload["request_id"], "追问编号"),
                _text(payload.get("note", ""), "备注"),
            )
            return
        if action == "negotiation.run":
            _exact_payload(
                payload,
                allowed={"event_id", "max_turns"},
                required={"event_id"},
            )
            room.run_negotiation(
                _require_id(payload["event_id"], "事件编号"),
                max_turns=payload.get("max_turns", 8),
            )
            return
        if action == "rules.propose":
            _exact_payload(
                payload,
                allowed={"event_id"},
                required={"event_id"},
            )
            room.propose_structured_rules(
                _require_id(payload["event_id"], "事件编号"),
                coordinator,
            )
            return
        if action in {"rule.approve", "rule.reject"}:
            _exact_payload(
                payload,
                allowed={"rule_id", "note"},
                required={"rule_id"},
            )
            method = room.approve_rule if action == "rule.approve" else room.reject_rule
            method(
                control,
                _require_id(payload["rule_id"], "规则编号"),
                _text(payload.get("note", ""), "备注"),
            )
            return
        if action == "rule.edit":
            _exact_payload(
                payload,
                allowed={"rule_id", "title", "text", "rationale"},
                required={"rule_id", "title", "text"},
            )
            room.edit_rule(
                control,
                _require_id(payload["rule_id"], "规则编号"),
                _text(payload["title"], "标题", required=True),
                _text(payload["text"], "规则正文", required=True),
                _text(payload.get("rationale", ""), "修改说明"),
            )
            return
        if action == "reenact":
            _exact_payload(
                payload,
                allowed={"event_id"},
                required={"event_id"},
            )
            room.re_enact(_require_id(payload["event_id"], "事件编号"))
            return
        if action == "profile_candidate.review":
            _exact_payload(
                payload,
                allowed={"candidate_id", "decision"},
                required={"candidate_id", "decision"},
            )
            decision = payload["decision"]
            if decision == "approve":
                status = CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW
            elif decision == "reject":
                status = CandidateStatus.REJECTED
            else:
                raise BackendError("候选审核决定无效")
            room.review_profile_candidate(
                control,
                _require_id(payload["candidate_id"], "候选编号"),
                status,
            )
            return
        raise LifecycleError("进行中的协议不支持该动作")

    def _apply_command(
        self,
        room,
        coordinator,
        protocol: dict[str, object],
        actor_id: str,
        action: str,
        payload: dict[str, object],
    ) -> None:
        lifecycle_actions = {
            "lifecycle.activate",
            "lifecycle.pause",
            "lifecycle.resume",
            "lifecycle.complete",
            "lifecycle.archive",
        }
        if action in lifecycle_actions:
            self._apply_lifecycle(room, protocol, actor_id, action, payload)
            return
        if action == "exit.request":
            _exact_payload(
                payload,
                allowed={"reason"},
                required={"reason"},
            )
            if protocol["lifecycle_state"] not in {"draft", "active", "paused"}:
                raise LifecycleError("当前生命周期状态不能退出")
            room.request_exit(
                room.human_control(actor_id),
                _text(payload["reason"], "退出原因", required=True),
            )
            protocol["lifecycle_state"] = "exited"
            protocol["activation_votes"] = []
            protocol["resume_votes"] = []
            protocol["completion_votes"] = []
            protocol["lifecycle_reason"] = _text(
                payload["reason"],
                "退出原因",
                required=True,
            )
            return
        if protocol["lifecycle_state"] != "active":
            raise LifecycleError("协议不在进行中；只能处理生命周期、退出或归档动作")
        self._apply_domain(room, coordinator, actor_id, action, payload)

    def execute(
        self,
        capability: ActorCapability,
        *,
        command_id: str,
        expected_revision: int,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> CommandResult:
        if not isinstance(capability, ActorCapability):
            raise CapabilityError("缺少参与者本机能力凭据")
        command_id = _require_id(command_id, "命令编号")
        action = _require_id(action, "动作")
        if not isinstance(payload, dict):
            raise BackendError("命令参数必须是对象")
        if (
            not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or expected_revision < 0
        ):
            raise BackendError("expected_revision 必须是非负整数")
        request_hash = _digest(
            {
                "action": action,
                "payload": payload,
                "expected_revision": expected_revision,
            }
        )
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                auth = self._capability_row(connection, capability)
                actor_id = auth["actor_id"]
                room_id = capability.room_id
                existing = connection.execute(
                    """
                    SELECT * FROM commands
                    WHERE room_id=? AND command_id=?
                    """,
                    (room_id, command_id),
                ).fetchone()
                if existing is not None:
                    if (
                        existing["actor_id"] != actor_id
                        or existing["action"] != action
                        or existing["request_hash"] != request_hash
                    ):
                        raise IdempotencyConflict(
                            "同一命令编号被用于不同的参与者、动作或参数"
                        )
                    stored = json.loads(existing["response_json"])
                    connection.rollback()
                    return CommandResult(
                        room_id=room_id,
                        command_id=command_id,
                        revision=stored["revision"],
                        lifecycle_state=stored["lifecycle_state"],
                        event_hash=stored["event_hash"],
                        state_digest=stored["state_digest"],
                        replayed=True,
                    )

                room_row = self._room_row(connection, room_id)
                if expected_revision != room_row["revision"]:
                    raise StaleRevisionError(
                        expected_revision,
                        room_row["revision"],
                    )
                room, coordinator, state = self._decode_room(
                    room_row["fixture_key"],
                    room_row["state_json"],
                    room_row["state_digest"],
                )
                protocol = state["protocol"]
                self._apply_command(
                    room,
                    coordinator,
                    protocol,
                    actor_id,
                    action,
                    payload,
                )
                occurred_at = _now()
                protocol["updated_at"] = occurred_at
                next_revision = room_row["revision"] + 1
                next_state = {"room": encode_room(room), "protocol": protocol}
                state_json = _canonical(next_state)
                state_digest = _digest(next_state)
                event_hash = self._event_hash(
                    room_id=room_id,
                    revision=next_revision,
                    command_id=command_id,
                    action=action,
                    actor_id=actor_id,
                    request_hash=request_hash,
                    previous_hash=room_row["last_event_hash"],
                    state_digest=state_digest,
                    occurred_at=occurred_at,
                )
                lifecycle_state = protocol["lifecycle_state"]
                response = {
                    "revision": next_revision,
                    "lifecycle_state": lifecycle_state,
                    "event_hash": event_hash,
                    "state_digest": state_digest,
                }
                connection.execute(
                    """
                    UPDATE rooms
                    SET lifecycle_state=?, revision=?, state_json=?,
                        state_digest=?, last_event_hash=?, updated_at=?
                    WHERE room_id=?
                    """,
                    (
                        lifecycle_state,
                        next_revision,
                        state_json,
                        state_digest,
                        event_hash,
                        occurred_at,
                        room_id,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO room_states(
                        room_id, revision, lifecycle_state, state_json,
                        state_digest, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        room_id,
                        next_revision,
                        lifecycle_state,
                        state_json,
                        state_digest,
                        occurred_at,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO commands(
                        room_id, command_id, actor_id, action, request_hash,
                        expected_revision, result_revision, response_json,
                        committed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        room_id,
                        command_id,
                        actor_id,
                        action,
                        request_hash,
                        expected_revision,
                        next_revision,
                        _canonical(response),
                        occurred_at,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO events(
                        room_id, revision, command_id, event_type, actor_id,
                        previous_hash, event_hash, state_digest, occurred_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        room_id,
                        next_revision,
                        command_id,
                        action,
                        actor_id,
                        room_row["last_event_hash"],
                        event_hash,
                        state_digest,
                        occurred_at,
                    ),
                )
                connection.commit()
                return CommandResult(
                    room_id=room_id,
                    command_id=command_id,
                    revision=next_revision,
                    lifecycle_state=lifecycle_state,
                    event_hash=event_hash,
                    state_digest=state_digest,
                )
            except Exception:
                connection.rollback()
                raise

    def revoke_capability(self, capability: ActorCapability) -> None:
        """Revoke the presented local capability; the holder must opt in."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._capability_row(connection, capability)
                connection.execute(
                    """
                    UPDATE actor_capabilities
                    SET revoked_at=?
                    WHERE token_hash=?
                    """,
                    (_now(), _token_hash(capability.token)),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise


__all__ = [
    "ActorCapability",
    "BackendError",
    "CapabilityError",
    "CommandResult",
    "DurableRelationshipBackend",
    "IdempotencyConflict",
    "IntegrityReport",
    "LifecycleError",
    "ProvisionedRoom",
    "StaleRevisionError",
]
