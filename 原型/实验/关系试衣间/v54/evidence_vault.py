"""DPAPI-protected response evidence for the isolated v54 live runner.

Only encrypted vaults outside the repository may contain raw model
responses. Public reports keep digests, counts, status codes, and no API key,
Authorization header, or response body.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
if str(PROTOTYPE) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE))

from local_credentials import (  # noqa: E402
    CredentialCipher,
    CredentialStoreError,
    WindowsDpapiCipher,
)


SCHEMA = "relationship-fitting-room-v54-live-evidence-v1"
ENTROPY = b"DormAgent/relationship-fitting-room/v54-live-evidence/v1"
MAX_RAW_BYTES = 32_768
MAX_VAULT_FILE_BYTES = 16 * 1024 * 1024
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_CODE = re.compile(r"^[A-Z0-9_]{0,96}$")
_STAGES = {
    "decision_generation",
    "decision_review",
    "expression_generation",
    "expression_review",
}


class EvidenceError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def capture_response(raw: str | None) -> dict[str, Any]:
    if raw is None:
        return {
            "raw": None,
            "sha256": None,
            "bytes": None,
            "omitted_due_to_limit": False,
        }
    if not isinstance(raw, str):
        raise EvidenceError(
            "模型证据响应不是文本",
            code="V54_EVIDENCE_RESPONSE_INVALID",
        )
    encoded = raw.encode("utf-8")
    omitted = len(encoded) > MAX_RAW_BYTES
    return {
        "raw": None if omitted else raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": omitted,
    }


def _valid_time(value: object) -> bool:
    if not isinstance(value, str) or len(value) > 64:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _check_digest(value: object) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def validate_record(record: object, *, expected_sequence: int) -> None:
    expected = {
        "sequence",
        "stage",
        "request_sha256",
        "request_bytes",
        "response",
        "error_code",
        "captured_at",
    }
    if not isinstance(record, dict) or set(record) != expected:
        raise EvidenceError(
            "模型证据记录结构无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    if (
        record.get("sequence") != expected_sequence
        or record.get("stage") not in _STAGES
        or not _check_digest(record.get("request_sha256"))
        or type(record.get("request_bytes")) is not int
        or not 0 < record["request_bytes"] <= 65_536
        or not isinstance(record.get("error_code"), str)
        or not _CODE.fullmatch(record["error_code"])
        or not _valid_time(record.get("captured_at"))
    ):
        raise EvidenceError(
            "模型证据记录字段无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    capture = record.get("response")
    if not isinstance(capture, dict) or set(capture) != {
        "raw",
        "sha256",
        "bytes",
        "omitted_due_to_limit",
    }:
        raise EvidenceError(
            "模型证据捕获结构无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    raw = capture.get("raw")
    if raw is None:
        if capture.get("sha256") is not None or capture.get("bytes") is not None:
            raise EvidenceError(
                "模型证据空响应元数据无效",
                code="V54_EVIDENCE_STRUCTURE_INVALID",
            )
    elif (
        not isinstance(raw, str)
        or len(raw.encode("utf-8")) > MAX_RAW_BYTES
        or not _check_digest(capture.get("sha256"))
        or capture.get("bytes") != len(raw.encode("utf-8"))
    ):
        raise EvidenceError(
            "模型证据响应捕获无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    if type(capture.get("omitted_due_to_limit")) is not bool:
        raise EvidenceError(
            "模型证据省略标记无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    if capture["omitted_due_to_limit"] and raw is not None:
        raise EvidenceError(
            "模型证据省略记录仍含原文",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )


def validate_payload(payload: object) -> dict[str, Any]:
    expected = {
        "schema",
        "run_id",
        "created_at",
        "updated_at",
        "freeze_sha256",
        "transport_mode",
        "records",
    }
    if not isinstance(payload, dict) or set(payload) != expected:
        raise EvidenceError(
            "模型证据库结构无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    if (
        payload.get("schema") != SCHEMA
        or not isinstance(payload.get("run_id"), str)
        or not re.fullmatch(r"[0-9a-f]{32}", payload["run_id"])
        or not _valid_time(payload.get("created_at"))
        or not _valid_time(payload.get("updated_at"))
        or not _check_digest(payload.get("freeze_sha256"))
        or payload.get("transport_mode")
        not in {"real_network", "injected_test_transport"}
        or not isinstance(payload.get("records"), list)
    ):
        raise EvidenceError(
            "模型证据库字段无效",
            code="V54_EVIDENCE_STRUCTURE_INVALID",
        )
    for sequence, record in enumerate(payload["records"], start=1):
        validate_record(record, expected_sequence=sequence)
    return payload


class LiveEvidenceVault:
    def __init__(
        self,
        path: Path,
        *,
        cipher: CredentialCipher | None = None,
    ) -> None:
        self.path = Path(path).expanduser().resolve()
        self._cipher = cipher or WindowsDpapiCipher()

    def save(self, payload: object) -> None:
        checked = validate_payload(payload)
        plaintext = json.dumps(
            checked,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            protected = self._cipher.protect(plaintext, ENTROPY)
        except CredentialStoreError as error:
            raise EvidenceError(
                "模型证据加密失败", code=error.code
            ) from None
        except Exception:
            raise EvidenceError(
                "模型证据加密失败",
                code="V54_EVIDENCE_ENCRYPT_FAILED",
            ) from None
        if not isinstance(protected, bytes) or not (
            0 < len(protected) <= MAX_VAULT_FILE_BYTES
        ):
            raise EvidenceError(
                "模型证据密文大小无效",
                code="V54_EVIDENCE_ENCRYPT_FAILED",
            )
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        descriptor: int | None = None
        try:
            descriptor = os.open(temporary, flags, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = None
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except Exception:
            raise EvidenceError(
                "模型证据库无法安全保存",
                code="V54_EVIDENCE_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            temporary.unlink(missing_ok=True)

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            raise EvidenceError(
                "未找到模型证据库",
                code="V54_EVIDENCE_MISSING",
            )
        try:
            size = self.path.stat().st_size
            if not 0 < size <= MAX_VAULT_FILE_BYTES:
                raise EvidenceError(
                    "模型证据库大小无效",
                    code="V54_EVIDENCE_CORRUPT",
                )
            plaintext = self._cipher.unprotect(
                self.path.read_bytes(),
                ENTROPY,
            )
            if not isinstance(plaintext, bytes):
                raise ValueError
            decoded = json.loads(
                plaintext.decode("utf-8"),
                object_pairs_hook=_unique_object,
            )
        except EvidenceError:
            raise
        except CredentialStoreError as error:
            raise EvidenceError(
                "模型证据库无法解密",
                code=error.code,
            ) from None
        except Exception:
            raise EvidenceError(
                "模型证据库内容无效",
                code="V54_EVIDENCE_DECRYPT_FAILED",
            ) from None
        return validate_payload(decoded)

    def sha256(self) -> str:
        return file_sha256(self.path)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


__all__ = [
    "EvidenceError",
    "LiveEvidenceVault",
    "MAX_RAW_BYTES",
    "SCHEMA",
    "canonical_sha256",
    "capture_response",
    "file_sha256",
    "utc_now",
    "validate_payload",
]
