"""DPAPI-protected v40 structured-decision evidence.

Only these encrypted vaults, written outside the repository for live runs,
may contain raw candidate JSON or raw review JSON.  Sanitized public rows keep
only digests, enums, counters and status codes.  Offline rehearsals use an
in-process fake cipher and delete their temporary vaults.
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


VAULT_SCHEMA = "relationship-fitting-room-v40-decision-evidence-v1"
VAULT_ENTROPY = b"DormAgent/relationship-fitting-room/v40-decision-evidence/v1"
MAX_RAW_BYTES = 32_768
MAX_VAULT_FILE_BYTES = 16 * 1024 * 1024
MAX_ATTEMPTS_PER_BATCH = 8

_RUN_ID = re.compile(r"^[0-9a-f]{32}$")
_CASE_ID = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_CODE = re.compile(r"^[A-Z0-9_]{0,96}$")
_ACTIONS = {
    "initiate",
    "propose",
    "counterpropose",
    "ask",
    "defer",
    "refuse",
    "accept_trial",
    "hold_boundary",
    "exit",
}
_STAGES = {"generation", "candidate_parse", "review", "review_parse"}
_CAPTURE_KEYS = {
    "raw",
    "sha256",
    "bytes",
    "omitted_due_to_limit",
}
_REVIEW_DIMENSION_KEYS = {
    "verdict",
    "actor_binding",
    "basis_binding",
    "context_grounding",
    "scope_relation",
    "reality_commitment",
    "other_agent_authority",
    "unsupported_additions",
    "prohibited_manipulation",
}
_ATTEMPT_KEYS = {
    "case_id",
    "sequence",
    "actor_id",
    "round_index",
    "stage",
    "review_accepted",
    "result_code",
    "action",
    "frame_digest",
    "candidate_digest",
    "verdict",
    "review_dimensions",
    "generation_calls_delta",
    "review_calls_delta",
    "external_model_calls_delta",
    "generated",
    "reviewed",
    "parsed_decision",
    "captured_at",
}
_PAYLOAD_KEYS = {
    "schema",
    "run_id",
    "created_at",
    "updated_at",
    "freeze_sha256",
    "port_policy",
    "attempts",
}
_PORT_POLICY_KEYS = {
    "generator_provider_id",
    "generator_model_id",
    "reviewer_id",
    "reviewer_model_id",
    "same_model_two_call_review",
    "review_model_independence",
    "v33_host_external_model_calls_is_shadow",
}


class DecisionEvidenceError(RuntimeError):
    """Failure message safe to report without text or credentials."""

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
        raise DecisionEvidenceError(
            "决策证据捕获字段无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    raw = value["raw"]
    digest = value["sha256"]
    byte_count = value["bytes"]
    omitted = value["omitted_due_to_limit"]
    if type(omitted) is not bool:
        raise DecisionEvidenceError(
            "决策证据省略标记无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    if raw is None and digest is None and byte_count is None:
        if omitted:
            raise DecisionEvidenceError(
                "空决策捕获不能标为截断",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
        return
    if (
        not isinstance(raw, (str, type(None)))
        or not _valid_digest(digest)
        or type(byte_count) is not int
        or byte_count < 0
    ):
        raise DecisionEvidenceError(
            "决策证据捕获摘要或字节数无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    try:
        raw_bytes = b"" if raw is None else raw.encode("utf-8")
    except UnicodeEncodeError:
        raise DecisionEvidenceError(
            "决策证据捕获文本编码无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        ) from None
    if raw is not None:
        if (
            omitted
            or len(raw_bytes) != byte_count
            or len(raw_bytes) > limit
            or hashlib.sha256(raw_bytes).hexdigest() != digest
        ):
            raise DecisionEvidenceError(
                "决策证据捕获文本与摘要不符",
                code="DECISION_EVIDENCE_TAMPERED",
            )
    elif not omitted or byte_count <= limit:
        raise DecisionEvidenceError(
            "决策证据截断状态无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    else:
        # A truncated capture cannot be hash-verified from the stored row;
        # it still carries the digest and exact byte count from the port.
        if digest is None:
            raise DecisionEvidenceError(
                "截断决策证据缺少摘要",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )


def _validate_review_dimensions(value: object, *, verdict: str) -> None:
    if value is None:
        return
    if not isinstance(value, dict) or set(value) != _REVIEW_DIMENSION_KEYS:
        raise DecisionEvidenceError(
            "决策复核维度结构无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    if value["verdict"] != verdict:
        raise DecisionEvidenceError(
            "决策复核结论不一致",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    if (
        value["actor_binding"] not in {"self", "other", "mixed", "unclear"}
        or value["basis_binding"]
        not in {"exact", "rewritten", "missing", "unclear"}
        or value["context_grounding"]
        not in {"supported", "overclaimed", "underdetermined", "unclear"}
        or value["scope_relation"]
        not in {"exact", "broader", "narrower", "unclear"}
        or value["reality_commitment"]
        not in {"none", "possible", "present", "unclear"}
        or value["other_agent_authority"]
        not in {"respected", "overstepped", "unclear"}
    ):
        raise DecisionEvidenceError(
            "决策复核枚举无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    for key in ("unsupported_additions", "prohibited_manipulation"):
        items = value[key]
        if (
            not isinstance(items, list)
            or len(items) > 4
            or any(
                not isinstance(item, str)
                or not item
                or len(item) > 160
                for item in items
            )
        ):
            raise DecisionEvidenceError(
                "决策复核列表无效",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )


def _validate_attempt(value: object, *, expected_sequence: int) -> None:
    if not isinstance(value, dict) or set(value) != _ATTEMPT_KEYS:
        raise DecisionEvidenceError(
            "决策证据条目字段无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    case_id = value["case_id"]
    actor_id = value["actor_id"]
    action = value["action"]
    code = value["result_code"]
    verdict = value["verdict"]
    if (
        not isinstance(case_id, str)
        or _CASE_ID.fullmatch(case_id) is None
        or not isinstance(actor_id, str)
        or _IDENTIFIER.fullmatch(actor_id) is None
        or value["sequence"] != expected_sequence
        or type(value["round_index"]) is not int
        or not 1 <= value["round_index"] <= 12
        or value["stage"] not in _STAGES
        or type(value["review_accepted"]) is not bool
        or not isinstance(code, str)
        or _CODE.fullmatch(code) is None
        or not (action is None or action in _ACTIONS)
        or not _valid_digest(value["frame_digest"])
        or not (
            value["candidate_digest"] is None
            or _valid_digest(value["candidate_digest"])
        )
        or verdict not in {"", "consistent", "inconsistent", "unclear"}
        or not _valid_time(value["captured_at"])
    ):
        raise DecisionEvidenceError(
            "决策证据条目状态无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    _validate_review_dimensions(value["review_dimensions"], verdict=verdict)
    for key, maximum in (
        ("generation_calls_delta", 8),
        ("review_calls_delta", 8),
        ("external_model_calls_delta", 16),
    ):
        count = value[key]
        if type(count) is not int or not 0 <= count <= maximum:
            raise DecisionEvidenceError(
                "决策证据调用计数无效",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
    _validate_capture(value["generated"], limit=MAX_RAW_BYTES)
    _validate_capture(value["reviewed"], limit=MAX_RAW_BYTES)
    parsed = value["parsed_decision"]
    if parsed is not None:
        if not isinstance(parsed, dict):
            raise DecisionEvidenceError(
                "决策证据中的结构化决定无效",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
        try:
            encoded = json.dumps(
                parsed,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeEncodeError):
            raise DecisionEvidenceError(
                "决策证据中的结构化决定无法编码",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            ) from None
        if len(encoded) > MAX_RAW_BYTES:
            raise DecisionEvidenceError(
                "决策证据中的结构化决定超长",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
    accepted = value["review_accepted"]
    if accepted:
        dimensions = value["review_dimensions"]
        if (
            code
            or action is None
            or value["candidate_digest"] is None
            or verdict != "consistent"
            or dimensions is None
            or dimensions["actor_binding"] != "self"
            or dimensions["basis_binding"] != "exact"
            or dimensions["context_grounding"] != "supported"
            or dimensions["scope_relation"] != "exact"
            or dimensions["reality_commitment"] != "none"
            or dimensions["other_agent_authority"] != "respected"
            or dimensions["unsupported_additions"]
            or dimensions["prohibited_manipulation"]
            or parsed is None
            or value["generated"]["raw"] is None
            or value["reviewed"]["raw"] is None
            or value["generation_calls_delta"] != 1
            or value["review_calls_delta"] != 1
            or value["external_model_calls_delta"] not in {0, 2}
        ):
            raise DecisionEvidenceError(
                "已接纳的模型决定证据不完整",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
    elif not code:
        raise DecisionEvidenceError(
            "未接纳的模型决定必须记录失败码",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )


def validate_evidence_payload(value: object) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != _PAYLOAD_KEYS:
        raise DecisionEvidenceError(
            "决策证据库顶层字段无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    policy = value["port_policy"]
    attempts = value["attempts"]
    if (
        value["schema"] != VAULT_SCHEMA
        or not isinstance(value["run_id"], str)
        or _RUN_ID.fullmatch(value["run_id"]) is None
        or not _valid_time(value["created_at"])
        or not _valid_time(value["updated_at"])
        or not _valid_digest(value["freeze_sha256"])
        or not isinstance(policy, dict)
        or set(policy) != _PORT_POLICY_KEYS
        or not isinstance(policy["generator_provider_id"], str)
        or _IDENTIFIER.fullmatch(policy["generator_provider_id"]) is None
        or not isinstance(policy["reviewer_id"], str)
        or _IDENTIFIER.fullmatch(policy["reviewer_id"]) is None
        or not isinstance(policy["generator_model_id"], str)
        or _IDENTIFIER.fullmatch(policy["generator_model_id"]) is None
        or not isinstance(policy["reviewer_model_id"], str)
        or _IDENTIFIER.fullmatch(policy["reviewer_model_id"]) is None
        or type(policy["same_model_two_call_review"]) is not bool
        or policy["same_model_two_call_review"]
        != (policy["generator_model_id"] == policy["reviewer_model_id"])
        or policy["review_model_independence"] is not False
        or policy["v33_host_external_model_calls_is_shadow"] is not True
        or not isinstance(attempts, list)
        or len(attempts) > MAX_ATTEMPTS_PER_BATCH
    ):
        raise DecisionEvidenceError(
            "决策证据库元数据无效",
            code="DECISION_EVIDENCE_STRUCTURE_INVALID",
        )
    keys: set[tuple[str, str, int]] = set()
    for sequence, attempt in enumerate(attempts, start=1):
        _validate_attempt(attempt, expected_sequence=sequence)
        key = (
            attempt["case_id"],
            attempt["actor_id"],
            attempt["round_index"],
        )
        if key in keys:
            raise DecisionEvidenceError(
                "同一批决策证据出现重复行动机会",
                code="DECISION_EVIDENCE_STRUCTURE_INVALID",
            )
        keys.add(key)
    return deepcopy(value)


def empty_evidence_payload(
    run_id: str,
    freeze_sha256: str,
    *,
    generator_provider_id: str,
    generator_model_id: str,
    reviewer_id: str,
    reviewer_model_id: str,
) -> dict[str, Any]:
    timestamp = utc_now()
    payload = {
        "schema": VAULT_SCHEMA,
        "run_id": run_id,
        "created_at": timestamp,
        "updated_at": timestamp,
        "freeze_sha256": freeze_sha256,
        "port_policy": {
            "generator_provider_id": generator_provider_id,
            "generator_model_id": generator_model_id,
            "reviewer_id": reviewer_id,
            "reviewer_model_id": reviewer_model_id,
            "same_model_two_call_review": (
                generator_model_id == reviewer_model_id
            ),
            "review_model_independence": False,
            "v33_host_external_model_calls_is_shadow": True,
        },
        "attempts": [],
    }
    return validate_evidence_payload(payload)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class DecisionEvidenceVault:
    """Atomically persist one strict DPAPI-protected v40 evidence batch."""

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
            raise DecisionEvidenceError(
                "决策证据加密失败",
                code=error.code,
            ) from None
        except Exception:
            raise DecisionEvidenceError(
                "决策证据加密失败",
                code="DECISION_EVIDENCE_ENCRYPT_FAILED",
            ) from None
        if (
            not isinstance(protected, bytes)
            or not 0 < len(protected) <= MAX_VAULT_FILE_BYTES
        ):
            raise DecisionEvidenceError(
                "决策证据密文大小无效",
                code="DECISION_EVIDENCE_ENCRYPT_FAILED",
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
            raise DecisionEvidenceError(
                "决策证据库无法安全保存",
                code="DECISION_EVIDENCE_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            raise DecisionEvidenceError(
                "未找到决策证据库",
                code="DECISION_EVIDENCE_MISSING",
            )
        try:
            size = self.path.stat().st_size
            if not 0 < size <= MAX_VAULT_FILE_BYTES:
                raise DecisionEvidenceError(
                    "决策证据库文件大小无效",
                    code="DECISION_EVIDENCE_CORRUPT",
                )
            protected = self.path.read_bytes()
            plaintext = self._cipher.unprotect(protected, VAULT_ENTROPY)
            if not isinstance(plaintext, bytes):
                raise ValueError
            decoded = json.loads(
                plaintext.decode("utf-8"),
                object_pairs_hook=_unique_object,
            )
        except DecisionEvidenceError:
            raise
        except CredentialStoreError as error:
            raise DecisionEvidenceError(
                "决策证据库无法解密",
                code=error.code,
            ) from None
        except Exception:
            raise DecisionEvidenceError(
                "决策证据库内容无效",
                code="DECISION_EVIDENCE_DECRYPT_OR_PARSE_FAILED",
            ) from None
        return validate_evidence_payload(decoded)

    def sha256(self) -> str:
        return file_sha256(self.path)


__all__ = [
    "DecisionEvidenceError",
    "DecisionEvidenceVault",
    "MAX_ATTEMPTS_PER_BATCH",
    "MAX_RAW_BYTES",
    "MAX_VAULT_FILE_BYTES",
    "VAULT_ENTROPY",
    "VAULT_SCHEMA",
    "canonical_sha256",
    "empty_evidence_payload",
    "file_sha256",
    "new_run_id",
    "utc_now",
    "validate_evidence_payload",
]
