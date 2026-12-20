"""DPAPI-protected wording evidence for v24 human review.

The vault is deliberately separate from the sanitized public run report.
Only this encrypted file may contain model candidate text and review text.
It is scoped to the current Windows user and is never written into the
repository by the runner.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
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


VAULT_SCHEMA = "relationship-fitting-room-v24-wording-evidence-v1"
VAULT_ENTROPY = b"DormAgent/relationship-fitting-room/v24-wording-evidence/v1"
VAULT_DIRECTORY = Path("DormAgent") / "development" / "v24-wording-evidence"
VAULT_FILE_NAME = "wording-evidence-v1.dpapi"
MAX_VAULT_FILE_BYTES = 8 * 1024 * 1024
MAX_GENERATED_RAW_BYTES = 32 * 1024
MAX_REVIEW_RAW_BYTES = 8 * 1024
_RUN_ID = re.compile(r"^[0-9a-f]{32}$")
_CASE_ID = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,63}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_CODE = re.compile(r"^[A-Z0-9_]{0,96}$")
_CAPTURE_KEYS = {
    "raw",
    "sha256",
    "bytes",
    "omitted_due_to_limit",
}
_CASE_KEYS = {
    "case_id",
    "sequence",
    "accepted",
    "result_code",
    "verdict",
    "generation_calls_delta",
    "review_calls_delta",
    "frame_digest",
    "candidate_digest",
    "candidate_text",
    "rendered_text",
    "generated",
    "reviewed",
    "captured_at",
}
_PAYLOAD_KEYS = {
    "schema",
    "run_id",
    "created_at",
    "updated_at",
    "freeze_sha256",
    "model_policy",
    "cases",
}
_MODEL_POLICY_KEYS = {
    "generator_model_id",
    "reviewer_model_id",
    "same_model_two_call_review",
    "review_model_independence",
}


class EvidenceVaultError(RuntimeError):
    """Safe to report without exposing wording or keys."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def new_run_id() -> str:
    return secrets.token_hex(16)


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _valid_time(value: object) -> bool:
    if not isinstance(value, str) or len(value) > 64:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _valid_digest(value: object) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def _validate_capture(value: object, *, limit: int) -> None:
    if not isinstance(value, dict) or set(value) != _CAPTURE_KEYS:
        raise EvidenceVaultError(
            "证据捕获字段无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    raw = value["raw"]
    digest = value["sha256"]
    byte_count = value["bytes"]
    omitted = value["omitted_due_to_limit"]
    if type(omitted) is not bool:
        raise EvidenceVaultError(
            "证据捕获省略标记无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    if raw is None and digest is None and byte_count is None:
        if omitted:
            raise EvidenceVaultError(
                "证据捕获省略状态无效",
                code="EVIDENCE_STRUCTURE_INVALID",
            )
        return
    if (
        not isinstance(raw, (str, type(None)))
        or not _valid_digest(digest)
        or type(byte_count) is not int
        or not 0 <= byte_count <= limit
    ):
        raise EvidenceVaultError(
            "证据捕获摘要或字节数无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    try:
        raw_bytes = b"" if raw is None else raw.encode("utf-8")
    except UnicodeEncodeError:
        raise EvidenceVaultError(
            "证据捕获文本编码无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        ) from None
    if raw is not None:
        if (
            omitted
            or len(raw_bytes) != byte_count
            or len(raw_bytes) > limit
            or hashlib.sha256(raw_bytes).hexdigest() != digest
        ):
            raise EvidenceVaultError(
                "证据捕获文本与摘要不符",
                code="EVIDENCE_TAMPERED",
            )
    elif not omitted:
        raise EvidenceVaultError(
            "证据捕获文本缺失但未标记省略",
            code="EVIDENCE_STRUCTURE_INVALID",
        )


def _validate_case(value: object, *, expected_sequence: int) -> None:
    if not isinstance(value, dict) or set(value) != _CASE_KEYS:
        raise EvidenceVaultError(
            "证据案例字段无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    case_id = value["case_id"]
    code = value["result_code"]
    verdict = value["verdict"]
    if (
        not isinstance(case_id, str)
        or _CASE_ID.fullmatch(case_id) is None
        or value["sequence"] != expected_sequence
        or type(value["accepted"]) is not bool
        or not isinstance(code, str)
        or _CODE.fullmatch(code) is None
        or not isinstance(verdict, str)
        or len(verdict) > 64
        or type(value["generation_calls_delta"]) is not int
        or type(value["review_calls_delta"]) is not int
        or value["generation_calls_delta"] not in {0, 1}
        or value["review_calls_delta"] not in {0, 1}
        or not _valid_digest(value["frame_digest"])
        or not (
            value["candidate_digest"] is None
            or _valid_digest(value["candidate_digest"])
        )
        or not _valid_time(value["captured_at"])
    ):
        raise EvidenceVaultError(
            "证据案例状态无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    candidate_text = value["candidate_text"]
    rendered_text = value["rendered_text"]
    for text, limit in ((candidate_text, 300), (rendered_text, 1024)):
        if text is not None:
            if not isinstance(text, str) or not text.strip() or len(text) > limit:
                raise EvidenceVaultError(
                    "证据候选正文无效",
                    code="EVIDENCE_STRUCTURE_INVALID",
                )
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                raise EvidenceVaultError(
                    "证据候选正文编码无效",
                    code="EVIDENCE_STRUCTURE_INVALID",
                ) from None
    _validate_capture(value["generated"], limit=MAX_GENERATED_RAW_BYTES)
    _validate_capture(value["reviewed"], limit=MAX_REVIEW_RAW_BYTES)
    if value["accepted"]:
        if (
            code
            or verdict != "faithful"
            or value["candidate_digest"] is None
            or candidate_text is None
            or rendered_text is None
            or value["generated"]["raw"] is None
            or value["reviewed"]["raw"] is None
            or value["generation_calls_delta"] != 1
            or value["review_calls_delta"] != 1
        ):
            raise EvidenceVaultError(
                "已接纳证据不完整",
                code="EVIDENCE_STRUCTURE_INVALID",
            )


def validate_evidence_payload(value: object) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != _PAYLOAD_KEYS:
        raise EvidenceVaultError(
            "证据库顶层字段无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    policy = value["model_policy"]
    cases = value["cases"]
    if (
        value["schema"] != VAULT_SCHEMA
        or not isinstance(value["run_id"], str)
        or _RUN_ID.fullmatch(value["run_id"]) is None
        or not _valid_time(value["created_at"])
        or not _valid_time(value["updated_at"])
        or not _valid_digest(value["freeze_sha256"])
        or not isinstance(policy, dict)
        or set(policy) != _MODEL_POLICY_KEYS
        or policy["generator_model_id"] != "deepseek-flash"
        or policy["reviewer_model_id"] != "deepseek-flash"
        or policy["same_model_two_call_review"] is not True
        or policy["review_model_independence"] is not False
        or not isinstance(cases, list)
        or len(cases) > 8
    ):
        raise EvidenceVaultError(
            "证据库元数据无效",
            code="EVIDENCE_STRUCTURE_INVALID",
        )
    seen: set[str] = set()
    for sequence, case in enumerate(cases, start=1):
        _validate_case(case, expected_sequence=sequence)
        if case["case_id"] in seen:
            raise EvidenceVaultError(
                "证据库案例编号重复",
                code="EVIDENCE_STRUCTURE_INVALID",
            )
        seen.add(case["case_id"])
    return deepcopy(value)


def empty_evidence_payload(run_id: str, freeze_sha256: str) -> dict[str, Any]:
    timestamp = utc_now()
    payload = {
        "schema": VAULT_SCHEMA,
        "run_id": run_id,
        "created_at": timestamp,
        "updated_at": timestamp,
        "freeze_sha256": freeze_sha256,
        "model_policy": {
            "generator_model_id": "deepseek-flash",
            "reviewer_model_id": "deepseek-flash",
            "same_model_two_call_review": True,
            "review_model_independence": False,
        },
        "cases": [],
    }
    return validate_evidence_payload(payload)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def default_evidence_directory(
    environment: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environment is None else environment
    local_appdata = env.get("LOCALAPPDATA", "").strip()
    if not local_appdata:
        raise EvidenceVaultError(
            "LOCALAPPDATA 不可用",
            code="EVIDENCE_PATH_UNAVAILABLE",
        )
    return (
        Path(local_appdata).expanduser().resolve()
        / VAULT_DIRECTORY
    )


class EvidenceVault:
    """Atomically persist one strict evidence payload under current-user DPAPI."""

    def __init__(
        self,
        path: Path,
        *,
        cipher: CredentialCipher | None = None,
    ) -> None:
        self.path = Path(path).expanduser().resolve()
        self._cipher = cipher or WindowsDpapiCipher()

    def save(self, payload: object) -> None:
        validated = validate_evidence_payload(payload)
        plaintext = json.dumps(
            validated,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            protected = self._cipher.protect(plaintext, VAULT_ENTROPY)
        except CredentialStoreError as error:
            raise EvidenceVaultError(
                "证据库加密失败",
                code=error.code,
            ) from None
        except Exception:
            raise EvidenceVaultError(
                "证据库加密失败",
                code="EVIDENCE_ENCRYPT_FAILED",
            ) from None
        if (
            not isinstance(protected, bytes)
            or not 0 < len(protected) <= MAX_VAULT_FILE_BYTES
        ):
            raise EvidenceVaultError(
                "证据库密文大小无效",
                code="EVIDENCE_ENCRYPT_FAILED",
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
            raise EvidenceVaultError(
                "证据库无法安全保存",
                code="EVIDENCE_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            raise EvidenceVaultError(
                "未找到证据库",
                code="EVIDENCE_MISSING",
            )
        try:
            size = self.path.stat().st_size
            if not 0 < size <= MAX_VAULT_FILE_BYTES:
                raise EvidenceVaultError(
                    "证据库文件大小无效",
                    code="EVIDENCE_CORRUPT",
                )
            protected = self.path.read_bytes()
            plaintext = self._cipher.unprotect(protected, VAULT_ENTROPY)
            if not isinstance(plaintext, bytes):
                raise ValueError
            decoded = json.loads(
                plaintext.decode("utf-8"),
                object_pairs_hook=_unique_object,
            )
        except EvidenceVaultError:
            raise
        except CredentialStoreError as error:
            raise EvidenceVaultError(
                "证据库无法解密",
                code=error.code,
            ) from None
        except Exception:
            raise EvidenceVaultError(
                "证据库内容无效",
                code="EVIDENCE_DECRYPT_OR_PARSE_FAILED",
            ) from None
        return validate_evidence_payload(decoded)

    def sha256(self) -> str:
        return file_sha256(self.path)


__all__ = [
    "EvidenceVault",
    "EvidenceVaultError",
    "MAX_GENERATED_RAW_BYTES",
    "MAX_REVIEW_RAW_BYTES",
    "MAX_VAULT_FILE_BYTES",
    "VAULT_DIRECTORY",
    "VAULT_ENTROPY",
    "VAULT_FILE_NAME",
    "VAULT_SCHEMA",
    "canonical_sha256",
    "default_evidence_directory",
    "empty_evidence_payload",
    "file_sha256",
    "new_run_id",
    "utc_now",
    "validate_evidence_payload",
]
