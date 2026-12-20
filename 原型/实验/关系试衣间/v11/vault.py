"""DPAPI-protected participant credential vault for the v10 API."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import sys
from threading import RLock
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
PROTOTYPE_ROOT = HERE.parents[2]
if str(PROTOTYPE_ROOT) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE_ROOT))

from local_credentials import (  # noqa: E402
    CredentialCipher,
    CredentialStoreError,
    WindowsDpapiCipher,
)


VAULT_SCHEMA = "relationship-fitting-room-credential-vault-v11"
VAULT_ENTROPY = b"DormAgent/relationship-fitting-room/participants/v1"
VAULT_DIRECTORY = Path("DormAgent") / "relationship-fitting-room"
VAULT_FILE_NAME = "participant-credentials-v1.dpapi"
MAX_VAULT_FILE_BYTES = 256 * 1024
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")


class CredentialVaultError(RuntimeError):
    """Credential vault failure that never includes the secret value."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def normalize_loopback_url(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise CredentialVaultError(
            "本机 API 地址无效",
            code="API_URL_INVALID",
        )
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError as error:
        raise CredentialVaultError(
            "本机 API 端口无效",
            code="API_URL_INVALID",
        ) from error
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or port is None
        or not 1 <= port <= 65_535
    ):
        raise CredentialVaultError(
            "只接受显式端口的 http://127.0.0.1 本机 API 地址",
            code="API_URL_INVALID",
        )
    return f"http://127.0.0.1:{port}"


def validate_safe_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        raise CredentialVaultError(
            f"{label}格式无效",
            code="CREDENTIAL_INVALID",
        )
    return value


def validate_token(value: str, label: str = "能力凭据") -> str:
    if not isinstance(value, str) or not _SAFE_TOKEN.fullmatch(value):
        raise CredentialVaultError(
            f"{label}格式无效",
            code="CREDENTIAL_INVALID",
        )
    return value


def _validate_time(value: str, label: str) -> str:
    if not isinstance(value, str) or len(value) > 64:
        raise CredentialVaultError(
            f"{label}格式无效",
            code="CREDENTIAL_INVALID",
        )
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise CredentialVaultError(
            f"{label}格式无效",
            code="CREDENTIAL_INVALID",
        ) from error
    if parsed.tzinfo is None:
        raise CredentialVaultError(
            f"{label}必须包含时区",
            code="CREDENTIAL_INVALID",
        )
    return value


@dataclass(frozen=True)
class CredentialKey:
    base_url: str
    room_id: str
    actor_id: str

    def normalized(self) -> "CredentialKey":
        return CredentialKey(
            normalize_loopback_url(self.base_url),
            validate_safe_id(self.room_id, "房间编号"),
            validate_safe_id(self.actor_id, "参与者编号"),
        )


@dataclass(frozen=True)
class LeaseWindow:
    lease_id: str
    issued_at: str
    expires_at: str

    def validated(self) -> "LeaseWindow":
        return LeaseWindow(
            validate_safe_id(self.lease_id, "租约编号"),
            _validate_time(self.issued_at, "签发时间"),
            _validate_time(self.expires_at, "到期时间"),
        )


@dataclass(frozen=True)
class PendingRotation:
    rotation_id: str
    replacement_token: str = field(repr=False)
    lease: LeaseWindow
    intent: str = "finalize"

    def validated(self) -> "PendingRotation":
        intent = self.intent
        if not isinstance(intent, str) or intent not in {"finalize", "abort"}:
            raise CredentialVaultError(
                "待处理轮换意图无效",
                code="CREDENTIAL_VAULT_CORRUPT",
            )
        return PendingRotation(
            validate_safe_id(self.rotation_id, "轮换编号"),
            validate_token(self.replacement_token, "替代能力凭据"),
            self.lease.validated(),
            intent,
        )


@dataclass(frozen=True)
class StoredCredential:
    key: CredentialKey
    token: str = field(repr=False)
    lease: LeaseWindow
    pending: PendingRotation | None = None

    def validated(self) -> "StoredCredential":
        return StoredCredential(
            self.key.normalized(),
            validate_token(self.token),
            self.lease.validated(),
            self.pending.validated() if self.pending else None,
        )


def default_vault_path(
    environment: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environment is None else environment
    local_appdata = env.get("LOCALAPPDATA", "").strip()
    if not local_appdata:
        raise CredentialVaultError(
            "LOCALAPPDATA 不可用，无法确定本机凭据库位置",
            code="CREDENTIAL_PATH_UNAVAILABLE",
        )
    return (
        Path(local_appdata).expanduser().resolve()
        / VAULT_DIRECTORY
        / VAULT_FILE_NAME
    )


class LocalCredentialVault:
    """Atomically persists participant tokens as one current-user DPAPI blob."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        cipher: CredentialCipher | None = None,
    ) -> None:
        try:
            self.path = (path or default_vault_path()).expanduser().resolve()
            self._cipher = cipher or WindowsDpapiCipher()
        except CredentialStoreError as error:
            raise CredentialVaultError(str(error), code=error.code) from None
        self._lock = RLock()

    @staticmethod
    def _lease_to_json(lease: LeaseWindow) -> dict[str, str]:
        return {
            "lease_id": lease.lease_id,
            "issued_at": lease.issued_at,
            "expires_at": lease.expires_at,
        }

    @staticmethod
    def _lease_from_json(value: object) -> LeaseWindow:
        if not isinstance(value, dict) or set(value) != {
            "lease_id",
            "issued_at",
            "expires_at",
        }:
            raise CredentialVaultError(
                "凭据租约数据无效",
                code="CREDENTIAL_VAULT_CORRUPT",
            )
        return LeaseWindow(
            value["lease_id"],
            value["issued_at"],
            value["expires_at"],
        ).validated()

    @classmethod
    def _record_to_json(cls, record: StoredCredential) -> dict[str, object]:
        pending: dict[str, object] | None = None
        if record.pending is not None:
            pending = {
                "rotation_id": record.pending.rotation_id,
                "replacement_token": record.pending.replacement_token,
                "lease": cls._lease_to_json(record.pending.lease),
                "intent": record.pending.intent,
            }
        return {
            "base_url": record.key.base_url,
            "room_id": record.key.room_id,
            "actor_id": record.key.actor_id,
            "token": record.token,
            "lease": cls._lease_to_json(record.lease),
            "pending_rotation": pending,
        }

    @classmethod
    def _record_from_json(cls, value: object) -> StoredCredential:
        if not isinstance(value, dict) or set(value) != {
            "base_url",
            "room_id",
            "actor_id",
            "token",
            "lease",
            "pending_rotation",
        }:
            raise CredentialVaultError(
                "凭据条目结构无效",
                code="CREDENTIAL_VAULT_CORRUPT",
            )
        pending_value = value["pending_rotation"]
        pending: PendingRotation | None = None
        if pending_value is not None:
            if not isinstance(pending_value, dict) or set(pending_value) != {
                "rotation_id",
                "replacement_token",
                "lease",
                "intent",
            }:
                raise CredentialVaultError(
                    "待处理轮换结构无效",
                    code="CREDENTIAL_VAULT_CORRUPT",
                )
            pending = PendingRotation(
                pending_value["rotation_id"],
                pending_value["replacement_token"],
                cls._lease_from_json(pending_value["lease"]),
                pending_value["intent"],
            ).validated()
        return StoredCredential(
            CredentialKey(
                value["base_url"],
                value["room_id"],
                value["actor_id"],
            ),
            value["token"],
            cls._lease_from_json(value["lease"]),
            pending,
        ).validated()

    @staticmethod
    def _key_id(key: CredentialKey) -> tuple[str, str, str]:
        return (
            key.base_url,
            key.room_id,
            key.actor_id,
        )

    def _load_unlocked(self) -> dict[tuple[str, str, str], StoredCredential]:
        if not self.path.exists():
            return {}
        if not self.path.is_file():
            raise CredentialVaultError(
                "凭据库路径不是普通文件",
                code="CREDENTIAL_VAULT_CORRUPT",
            )
        try:
            size = self.path.stat().st_size
            if not 0 < size <= MAX_VAULT_FILE_BYTES:
                raise CredentialVaultError(
                    "凭据库文件大小无效",
                    code="CREDENTIAL_VAULT_CORRUPT",
                )
            protected = self.path.read_bytes()
            plaintext = self._cipher.unprotect(protected, VAULT_ENTROPY)
        except CredentialVaultError:
            raise
        except CredentialStoreError as error:
            raise CredentialVaultError(
                "凭据库无法解密",
                code=error.code,
            ) from None
        except Exception:
            raise CredentialVaultError(
                "凭据库无法读取或解密",
                code="CREDENTIAL_VAULT_DECRYPT_FAILED",
            ) from None
        if not isinstance(plaintext, bytes):
            raise CredentialVaultError(
                "凭据库解密返回无效数据",
                code="CREDENTIAL_VAULT_DECRYPT_FAILED",
            )
        mutable = bytearray(plaintext)
        try:
            try:
                document = json.loads(mutable.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise CredentialVaultError(
                    "凭据库内容无效",
                    code="CREDENTIAL_VAULT_CORRUPT",
                ) from None
        finally:
            mutable[:] = b"\x00" * len(mutable)
        if (
            not isinstance(document, dict)
            or set(document) != {"schema", "credentials"}
            or document["schema"] != VAULT_SCHEMA
            or not isinstance(document["credentials"], list)
        ):
            raise CredentialVaultError(
                "凭据库版本或结构无效",
                code="CREDENTIAL_VAULT_CORRUPT",
            )
        records: dict[tuple[str, str, str], StoredCredential] = {}
        for value in document["credentials"]:
            record = self._record_from_json(value)
            identity = self._key_id(record.key)
            if identity in records:
                raise CredentialVaultError(
                    "凭据库包含重复参与者",
                    code="CREDENTIAL_VAULT_CORRUPT",
                )
            records[identity] = record
        return records

    def _save_unlocked(
        self,
        records: dict[tuple[str, str, str], StoredCredential],
    ) -> None:
        document = {
            "schema": VAULT_SCHEMA,
            "credentials": [
                self._record_to_json(records[key])
                for key in sorted(records)
            ],
        }
        plaintext = bytearray(
            json.dumps(
                document,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        try:
            try:
                protected = self._cipher.protect(bytes(plaintext), VAULT_ENTROPY)
            except CredentialStoreError as error:
                raise CredentialVaultError(
                    "凭据库加密失败",
                    code=error.code,
                ) from None
            except Exception:
                raise CredentialVaultError(
                    "凭据库加密失败",
                    code="CREDENTIAL_VAULT_ENCRYPT_FAILED",
                ) from None
        finally:
            plaintext[:] = b"\x00" * len(plaintext)
        if not isinstance(protected, bytes) or not protected:
            raise CredentialVaultError(
                "凭据库加密返回空数据",
                code="CREDENTIAL_VAULT_ENCRYPT_FAILED",
            )
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        descriptor: int | None = None
        try:
            descriptor = os.open(temp, flags, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = None
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        except Exception:
            raise CredentialVaultError(
                "凭据库写入失败",
                code="CREDENTIAL_VAULT_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def exists(self) -> bool:
        return self.path.is_file()

    def store_many(self, credentials: list[StoredCredential]) -> None:
        if not credentials:
            raise CredentialVaultError(
                "至少需要一枚参与者凭据",
                code="CREDENTIAL_INVALID",
            )
        if any(not isinstance(item, StoredCredential) for item in credentials):
            raise CredentialVaultError(
                "凭据条目类型无效",
                code="CREDENTIAL_INVALID",
            )
        validated = [item.validated() for item in credentials]
        identities = [self._key_id(item.key) for item in validated]
        if len(set(identities)) != len(identities):
            raise CredentialVaultError(
                "同一参与者不能在一次写入中重复",
                code="CREDENTIAL_INVALID",
            )
        with self._lock:
            records = self._load_unlocked()
            if any(identity in records for identity in identities):
                raise CredentialVaultError(
                    "该参与者已经有保存的凭据",
                    code="CREDENTIAL_ALREADY_EXISTS",
                )
            for record in validated:
                records[self._key_id(record.key)] = record
            self._save_unlocked(records)

    def store(self, credential: StoredCredential) -> None:
        self.store_many([credential])

    def read(self, key: CredentialKey) -> StoredCredential:
        normalized = key.normalized()
        with self._lock:
            records = self._load_unlocked()
            record = records.get(self._key_id(normalized))
            if record is None:
                raise CredentialVaultError(
                    "该参与者没有保存的本机凭据",
                    code="CREDENTIAL_MISSING",
                )
            return record

    def list_credentials(self) -> list[CredentialKey]:
        with self._lock:
            return sorted(
                (record.key for record in self._load_unlocked().values()),
                key=lambda key: (key.base_url, key.room_id, key.actor_id),
            )

    def begin_rotation(
        self,
        key: CredentialKey,
        rotation_id: str,
        replacement_token: str,
        lease: LeaseWindow,
    ) -> StoredCredential:
        normalized = key.normalized()
        pending = PendingRotation(
            rotation_id,
            replacement_token,
            lease,
            "finalize",
        ).validated()
        with self._lock:
            records = self._load_unlocked()
            identity = (
                normalized.base_url,
                normalized.room_id,
                normalized.actor_id,
            )
            current = records.get(identity)
            if current is None:
                raise CredentialVaultError(
                    "该参与者没有保存的本机凭据",
                    code="CREDENTIAL_MISSING",
                )
            if current.pending is not None:
                if current.pending == pending:
                    return current
                raise CredentialVaultError(
                    "已有尚未处理的轮换，请先恢复或放弃",
                    code="ROTATION_PENDING",
                )
            updated = StoredCredential(
                current.key,
                current.token,
                current.lease,
                pending,
            )
            records[identity] = updated
            self._save_unlocked(records)
            return updated

    def mark_abort(
        self,
        key: CredentialKey,
        rotation_id: str,
    ) -> StoredCredential:
        normalized = key.normalized()
        with self._lock:
            records = self._load_unlocked()
            identity = (
                normalized.base_url,
                normalized.room_id,
                normalized.actor_id,
            )
            current = records.get(identity)
            if current is None or current.pending is None:
                raise CredentialVaultError(
                    "没有待放弃的轮换",
                    code="ROTATION_PENDING_MISSING",
                )
            if current.pending.rotation_id != rotation_id:
                raise CredentialVaultError(
                    "待处理轮换编号不匹配",
                    code="ROTATION_MISMATCH",
                )
            if current.pending.intent == "abort":
                return current
            pending = PendingRotation(
                current.pending.rotation_id,
                current.pending.replacement_token,
                current.pending.lease,
                "abort",
            )
            updated = StoredCredential(
                current.key,
                current.token,
                current.lease,
                pending,
            )
            records[identity] = updated
            self._save_unlocked(records)
            return updated

    def promote_rotation(
        self,
        key: CredentialKey,
        rotation_id: str,
    ) -> StoredCredential:
        normalized = key.normalized()
        with self._lock:
            records = self._load_unlocked()
            identity = (
                normalized.base_url,
                normalized.room_id,
                normalized.actor_id,
            )
            current = records.get(identity)
            if current is None or current.pending is None:
                raise CredentialVaultError(
                    "没有待确认的轮换",
                    code="ROTATION_PENDING_MISSING",
                )
            pending = current.pending
            if pending.rotation_id != rotation_id:
                raise CredentialVaultError(
                    "待处理轮换编号不匹配",
                    code="ROTATION_MISMATCH",
                )
            if pending.intent != "finalize":
                raise CredentialVaultError(
                    "该轮换已经标记为放弃",
                    code="ROTATION_INTENT_CONFLICT",
                )
            updated = StoredCredential(
                current.key,
                pending.replacement_token,
                pending.lease,
                None,
            )
            records[identity] = updated
            self._save_unlocked(records)
            return updated

    def clear_pending(
        self,
        key: CredentialKey,
        rotation_id: str,
        *,
        intent: str = "abort",
    ) -> StoredCredential:
        normalized = key.normalized()
        with self._lock:
            records = self._load_unlocked()
            identity = (
                normalized.base_url,
                normalized.room_id,
                normalized.actor_id,
            )
            current = records.get(identity)
            if current is None or current.pending is None:
                raise CredentialVaultError(
                    "没有待处理的轮换",
                    code="ROTATION_PENDING_MISSING",
                )
            if current.pending.rotation_id != rotation_id:
                raise CredentialVaultError(
                    "待处理轮换编号不匹配",
                    code="ROTATION_MISMATCH",
                )
            if current.pending.intent != intent:
                raise CredentialVaultError(
                    "待处理轮换意图不匹配",
                    code="ROTATION_INTENT_CONFLICT",
                )
            updated = StoredCredential(
                current.key,
                current.token,
                current.lease,
                None,
            )
            records[identity] = updated
            self._save_unlocked(records)
            return updated

    def remove(self, key: CredentialKey) -> bool:
        normalized = key.normalized()
        with self._lock:
            records = self._load_unlocked()
            identity = (
                normalized.base_url,
                normalized.room_id,
                normalized.actor_id,
            )
            if identity not in records:
                return False
            del records[identity]
            self._save_unlocked(records)
            return True

    def delete(self) -> bool:
        with self._lock:
            if not self.path.exists():
                return False
            try:
                self.path.unlink()
            except OSError:
                raise CredentialVaultError(
                    "凭据库删除失败",
                    code="CREDENTIAL_VAULT_DELETE_FAILED",
                ) from None
            return True


__all__ = [
    "CredentialKey",
    "CredentialVaultError",
    "LeaseWindow",
    "LocalCredentialVault",
    "PendingRotation",
    "StoredCredential",
    "VAULT_ENTROPY",
    "VAULT_SCHEMA",
    "default_vault_path",
    "normalize_loopback_url",
    "validate_safe_id",
    "validate_token",
]
