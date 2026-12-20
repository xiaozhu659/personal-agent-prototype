"""Atomic non-secret pointer for the last active relationship room."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
from threading import Lock, RLock


HERE = Path(__file__).resolve().parent
V11_ROOT = HERE.parent / "v11"
if str(V11_ROOT) not in sys.path:
    sys.path.insert(0, str(V11_ROOT))

from vault import CredentialVaultError, validate_safe_id  # noqa: E402


SCHEMA = "relationship-fitting-room-workspace-v1"
DIRECTORY = Path("DormAgent") / "relationship-fitting-room"
FILE_NAME = "workspace-state-v1.json"
MAX_BYTES = 32 * 1024
_SCOPE = re.compile(r"^[a-f0-9]{24}$")
_PROCESS_LOCKS: dict[str, RLock] = {}
_PROCESS_LOCKS_GUARD = Lock()


class WorkspaceStateError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def default_workspace_state_path(
    environment: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environment is None else environment
    local_appdata = env.get("LOCALAPPDATA", "").strip()
    if not local_appdata:
        raise WorkspaceStateError(
            "LOCALAPPDATA 不可用，无法确定工作区状态位置",
            code="WORKSPACE_PATH_UNAVAILABLE",
        )
    return (
        Path(local_appdata).expanduser().resolve()
        / DIRECTORY
        / FILE_NAME
    )


def database_scope(database_path: str | Path) -> str:
    resolved = str(Path(database_path).expanduser().resolve()).lower()
    return hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:24]


def _shared_thread_lock(path: Path) -> RLock:
    key = os.path.normcase(str(path))
    with _PROCESS_LOCKS_GUARD:
        lock = _PROCESS_LOCKS.get(key)
        if lock is None:
            lock = RLock()
            _PROCESS_LOCKS[key] = lock
        return lock


class LocalWorkspaceState:
    """Stores room and loopback-port pointers by database scope."""

    def __init__(self, path: Path | None = None) -> None:
        try:
            self.path = (path or default_workspace_state_path()).expanduser().resolve()
        except WorkspaceStateError:
            raise
        self._lock = _shared_thread_lock(self.path)

    @staticmethod
    def _validate_scope(value: object) -> str:
        if not isinstance(value, str) or not _SCOPE.fullmatch(value):
            raise WorkspaceStateError(
                "工作区范围标识无效",
                code="WORKSPACE_STATE_CORRUPT",
            )
        return value

    @staticmethod
    def _validate_room(value: object) -> str:
        try:
            return validate_safe_id(value, "活动房间编号")
        except CredentialVaultError:
            raise WorkspaceStateError(
                "活动房间编号无效",
                code="WORKSPACE_STATE_CORRUPT",
            ) from None

    @staticmethod
    def _validate_port(value: object) -> int:
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 1 <= value <= 65_535
        ):
            raise WorkspaceStateError(
                "工作区 API 端口无效",
                code="WORKSPACE_STATE_CORRUPT",
            )
        return value

    def _load(self) -> dict[str, object]:
        if not self.path.exists():
            return {"schema": SCHEMA, "rooms": {}}
        try:
            raw = self.path.read_bytes()
        except OSError:
            raise WorkspaceStateError(
                "工作区状态无法读取",
                code="WORKSPACE_STATE_READ_FAILED",
            ) from None
        if not raw or len(raw) > MAX_BYTES:
            raise WorkspaceStateError(
                "工作区状态大小无效",
                code="WORKSPACE_STATE_CORRUPT",
            )
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise WorkspaceStateError(
                "工作区状态不是有效 JSON",
                code="WORKSPACE_STATE_CORRUPT",
            ) from None
        if (
            not isinstance(payload, dict)
            or set(payload) != {"schema", "rooms"}
            or payload.get("schema") != SCHEMA
            or not isinstance(payload.get("rooms"), dict)
        ):
            raise WorkspaceStateError(
                "工作区状态结构无效",
                code="WORKSPACE_STATE_CORRUPT",
            )
        rooms = payload["rooms"]
        assert isinstance(rooms, dict)
        clean: dict[str, dict[str, str]] = {}
        for scope, value in rooms.items():
            actual_scope = self._validate_scope(scope)
            if not isinstance(value, dict) or set(value) != {
                "room_id",
                "api_port",
                "updated_at",
            }:
                raise WorkspaceStateError(
                    "工作区房间指针结构无效",
                    code="WORKSPACE_STATE_CORRUPT",
                )
            room_id = self._validate_room(value.get("room_id"))
            api_port = self._validate_port(value.get("api_port"))
            updated_at = value.get("updated_at")
            if not isinstance(updated_at, str) or len(updated_at) > 64:
                raise WorkspaceStateError(
                    "工作区更新时间无效",
                    code="WORKSPACE_STATE_CORRUPT",
                )
            try:
                parsed = datetime.fromisoformat(updated_at)
            except ValueError:
                raise WorkspaceStateError(
                    "工作区更新时间无效",
                    code="WORKSPACE_STATE_CORRUPT",
                ) from None
            if parsed.tzinfo is None:
                raise WorkspaceStateError(
                    "工作区更新时间必须带时区",
                    code="WORKSPACE_STATE_CORRUPT",
                )
            clean[actual_scope] = {
                "room_id": room_id,
                "api_port": api_port,
                "updated_at": updated_at,
            }
        return {"schema": SCHEMA, "rooms": clean}

    @contextmanager
    def _process_lock(self):
        """Serialize read-modify-write across processes for this state file."""

        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock_path = self.path.with_name(f"{self.path.name}.lock")
            flags = os.O_RDWR | os.O_CREAT
            if hasattr(os, "O_BINARY"):
                flags |= os.O_BINARY
            descriptor = os.open(lock_path, flags, 0o600)
        except OSError:
            raise WorkspaceStateError(
                "工作区状态锁无法创建",
                code="WORKSPACE_STATE_WRITE_FAILED",
            ) from None
        locked = False
        try:
            if os.name == "nt":
                import msvcrt

                if os.fstat(descriptor).st_size == 0:
                    os.write(descriptor, b"\0")
                    os.fsync(descriptor)
                deadline = time.monotonic() + 5.0
                while True:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    try:
                        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                        locked = True
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise WorkspaceStateError(
                                "等待工作区状态锁超时",
                                code="WORKSPACE_STATE_LOCK_TIMEOUT",
                            ) from None
                        time.sleep(0.05)
            else:
                import fcntl

                fcntl.flock(descriptor, fcntl.LOCK_EX)
                locked = True
            yield
        finally:
            if locked:
                try:
                    if os.name == "nt":
                        import msvcrt

                        os.lseek(descriptor, 0, os.SEEK_SET)
                        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(descriptor)

    def _save(self, payload: dict[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
        )
        encoded = (
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8")
        descriptor: int | None = None
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_BINARY"):
                flags |= os.O_BINARY
            descriptor = os.open(temp, flags, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = None
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        except OSError:
            raise WorkspaceStateError(
                "工作区状态写入失败",
                code="WORKSPACE_STATE_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def active_entry(self, scope: str) -> dict[str, object] | None:
        actual_scope = self._validate_scope(scope)
        with self._lock, self._process_lock():
            rooms = self._load()["rooms"]
            assert isinstance(rooms, dict)
            entry = rooms.get(actual_scope)
            if entry is None:
                return None
            assert isinstance(entry, dict)
            return dict(entry)

    def active_room(self, scope: str) -> str | None:
        entry = self.active_entry(scope)
        return None if entry is None else str(entry["room_id"])

    def set_active_room(self, scope: str, room_id: str, *, api_port: int) -> None:
        actual_scope = self._validate_scope(scope)
        actual_room = self._validate_room(room_id)
        actual_port = self._validate_port(api_port)
        with self._lock, self._process_lock():
            payload = self._load()
            rooms = payload["rooms"]
            assert isinstance(rooms, dict)
            rooms[actual_scope] = {
                "room_id": actual_room,
                "api_port": actual_port,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self._save(payload)

    def clear_active_room(self, scope: str) -> bool:
        actual_scope = self._validate_scope(scope)
        with self._lock, self._process_lock():
            payload = self._load()
            rooms = payload["rooms"]
            assert isinstance(rooms, dict)
            if actual_scope not in rooms:
                return False
            del rooms[actual_scope]
            self._save(payload)
            return True


__all__ = [
    "LocalWorkspaceState",
    "SCHEMA",
    "WorkspaceStateError",
    "database_scope",
    "default_workspace_state_path",
]
