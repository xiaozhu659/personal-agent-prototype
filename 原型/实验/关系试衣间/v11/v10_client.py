"""Loopback-only v10 client with crash-recoverable encrypted credential rotation."""

from __future__ import annotations

import http.client
import json
from threading import RLock
from urllib.parse import urlsplit

from vault import (
    CredentialKey,
    CredentialVaultError,
    LeaseWindow,
    LocalCredentialVault,
    StoredCredential,
    normalize_loopback_url,
    validate_safe_id,
    validate_token,
)


MAX_RESPONSE_BYTES = 1_048_576


class V10ClientError(RuntimeError):
    """Definite server rejection with a safe, structured error."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class V10TransportError(RuntimeError):
    """Transport failed before a definite server response was received."""

    def __init__(self, message: str = "本机 API 连接失败或响应无效") -> None:
        super().__init__(message)
        self.code = "transport_error"


class _LoopbackTransport:
    def __init__(self, base_url: str, *, timeout: float = 5.0) -> None:
        self.base_url = normalize_loopback_url(base_url)
        parsed = urlsplit(self.base_url)
        self.port = parsed.port
        if (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or not 0 < timeout <= 30
        ):
            raise ValueError("客户端超时必须在 0 至 30 秒之间")
        self.timeout = float(timeout)

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str,
        room_id: str | None = None,
        actor_id: str | None = None,
        body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        if method not in {"GET", "POST"} or not path.startswith("/v1/"):
            raise ValueError("客户端只接受受控 GET/POST API 路径")
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        }
        if room_id is not None:
            headers["X-Room-Id"] = room_id
        if actor_id is not None:
            headers["X-Actor-Id"] = actor_id
        encoded: bytes | None = None
        if body is not None:
            encoded = json.dumps(
                body,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.port,
            timeout=self.timeout,
        )
        try:
            connection.request(method, path, body=encoded, headers=headers)
            response = connection.getresponse()
            length_value = response.getheader("Content-Length")
            if length_value is not None:
                try:
                    length = int(length_value)
                except ValueError as error:
                    raise V10TransportError("本机 API 响应长度无效") from error
                if length < 0 or length > MAX_RESPONSE_BYTES:
                    raise V10TransportError("本机 API 响应超过客户端上限")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            status = response.status
        except V10TransportError:
            raise
        except (OSError, http.client.HTTPException, TimeoutError):
            raise V10TransportError() from None
        finally:
            connection.close()
        if len(raw) > MAX_RESPONSE_BYTES:
            raise V10TransportError("本机 API 响应超过客户端上限")
        try:
            payload = json.loads(
                raw.decode("utf-8"),
                parse_constant=lambda item: (_ for _ in ()).throw(
                    ValueError(f"invalid constant: {item}")
                ),
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise V10TransportError("本机 API 返回了无效 JSON") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("ok"), bool):
            raise V10TransportError("本机 API 响应结构无效")
        if not 200 <= status < 300 or payload["ok"] is not True:
            error = payload.get("error")
            if not isinstance(error, dict):
                raise V10TransportError("本机 API 错误响应结构无效")
            code = error.get("code")
            message = error.get("message")
            if not isinstance(code, str) or not isinstance(message, str):
                raise V10TransportError("本机 API 错误响应结构无效")
            raise V10ClientError(status, code, message)
        return payload


def _lease_from_response(value: object) -> LeaseWindow:
    if not isinstance(value, dict):
        raise V10TransportError("本机 API 租约响应结构无效")
    try:
        return LeaseWindow(
            value["lease_id"],
            value["issued_at"],
            value["expires_at"],
        ).validated()
    except (KeyError, CredentialVaultError):
        raise V10TransportError("本机 API 租约响应结构无效") from None


def _lease_summary(lease: LeaseWindow) -> dict[str, str]:
    return {
        "lease_id": lease.lease_id,
        "issued_at": lease.issued_at,
        "expires_at": lease.expires_at,
    }


class V10AdminClient:
    """Provisioning and integrity helper. The admin token is never persisted."""

    def __init__(
        self,
        base_url: str,
        provisioning_token: str,
        *,
        timeout: float = 5.0,
    ) -> None:
        try:
            token = validate_token(provisioning_token, "配置方凭据")
        except CredentialVaultError as error:
            raise ValueError(str(error)) from None
        self._transport = _LoopbackTransport(base_url, timeout=timeout)
        self._token = token

    @property
    def base_url(self) -> str:
        return self._transport.base_url

    def provision(
        self,
        vault: LocalCredentialVault,
        *,
        room_id: str,
        fixture_key: str,
    ) -> dict[str, object]:
        validate_safe_id(room_id, "房间编号")
        payload = self._transport.request(
            "POST",
            "/v1/rooms",
            token=self._token,
            body={"room_id": room_id, "fixture_key": fixture_key},
        )
        provisioned = payload.get("provisioned")
        if not isinstance(provisioned, dict):
            raise V10TransportError("创建房间响应结构无效")
        if provisioned.get("room_id") != room_id:
            raise V10TransportError("创建房间响应编号不匹配")
        capabilities = provisioned.get("capabilities")
        leases = provisioned.get("leases")
        if not isinstance(capabilities, list) or not isinstance(leases, list):
            raise V10TransportError("创建房间响应缺少能力或租约")
        lease_by_actor: dict[str, LeaseWindow] = {}
        for value in leases:
            if not isinstance(value, dict) or not isinstance(
                value.get("actor_id"),
                str,
            ):
                raise V10TransportError("创建房间租约响应结构无效")
            actor_id = value["actor_id"]
            if actor_id in lease_by_actor:
                raise V10TransportError("创建房间租约参与者重复")
            lease_by_actor[actor_id] = _lease_from_response(value)
        records: list[StoredCredential] = []
        sanitized_leases: list[dict[str, str]] = []
        seen_actors: set[str] = set()
        for value in capabilities:
            if not isinstance(value, dict):
                raise V10TransportError("创建房间能力响应结构无效")
            actor_value = value.get("actor_id")
            token_value = value.get("token")
            if not isinstance(actor_value, str):
                raise V10TransportError("创建房间能力响应结构无效")
            try:
                actor_id = validate_safe_id(actor_value, "参与者编号")
                token = validate_token(token_value)
            except CredentialVaultError:
                raise V10TransportError("创建房间能力响应结构无效") from None
            if actor_id in seen_actors or actor_id not in lease_by_actor:
                raise V10TransportError("创建房间能力与租约不匹配")
            seen_actors.add(actor_id)
            lease = lease_by_actor[actor_id]
            records.append(
                StoredCredential(
                    CredentialKey(self.base_url, room_id, actor_id),
                    token,
                    lease,
                )
            )
            sanitized_leases.append(
                {"actor_id": actor_id, **_lease_summary(lease)}
            )
        if not records or set(lease_by_actor) != seen_actors:
            raise V10TransportError("创建房间能力与租约不完整")
        vault.store_many(records)
        return {
            "room_id": room_id,
            "participants": sorted(seen_actors),
            "lease_ttl_seconds": provisioned.get("lease_ttl_seconds"),
            "leases": sanitized_leases,
            "saved_to_vault": len(records),
        }

    def expire_credentials(self) -> dict[str, object]:
        payload = self._transport.request(
            "POST",
            "/v1/admin/credentials/expire",
            token=self._token,
            body={},
        )
        return {
            "expired_count": payload.get("expired_count"),
            "expired_lease_ids": payload.get("expired_lease_ids"),
        }

    def integrity(self, room_id: str) -> dict[str, object]:
        room_id = validate_safe_id(room_id, "房间编号")
        payload = self._transport.request(
            "GET",
            f"/v1/admin/rooms/{room_id}/integrity",
            token=self._token,
        )
        integrity = payload.get("integrity")
        if not isinstance(integrity, dict):
            raise V10TransportError("完整性响应结构无效")
        return integrity


class V10ParticipantClient:
    """Participant client whose durable rotation states live only in the vault."""

    def __init__(
        self,
        base_url: str,
        room_id: str,
        actor_id: str,
        vault: LocalCredentialVault,
        *,
        timeout: float = 5.0,
    ) -> None:
        self._transport = _LoopbackTransport(base_url, timeout=timeout)
        self.key = CredentialKey(
            self._transport.base_url,
            validate_safe_id(room_id, "房间编号"),
            validate_safe_id(actor_id, "参与者编号"),
        )
        self.vault = vault
        self.vault.read(self.key)
        self._rotation_lock = RLock()

    def _participant_request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        actual = (
            token
            if token is not None
            else self.vault.read(self.key).token
        )
        return self._transport.request(
            method,
            path,
            token=actual,
            room_id=self.key.room_id,
            actor_id=self.key.actor_id,
            body=body,
        )

    def credential_status(self) -> dict[str, object]:
        record = self.vault.read(self.key)
        pending: dict[str, object] | None = None
        if record.pending is not None:
            pending = {
                "rotation_id": record.pending.rotation_id,
                "intent": record.pending.intent,
                "lease": _lease_summary(record.pending.lease),
            }
        return {
            "base_url": self.key.base_url,
            "room_id": self.key.room_id,
            "actor_id": self.key.actor_id,
            "current_lease": _lease_summary(record.lease),
            "pending_rotation": pending,
        }

    def view(self) -> dict[str, object]:
        payload = self._participant_request("GET", "/v1/me")
        view = payload.get("view")
        if not isinstance(view, dict):
            raise V10TransportError("本人视图响应结构无效")
        return view

    def history(self) -> list[dict[str, object]]:
        payload = self._participant_request("GET", "/v1/history")
        events = payload.get("events")
        if not isinstance(events, list):
            raise V10TransportError("历史响应结构无效")
        return events

    def snapshot(self, revision: int) -> dict[str, object]:
        if (
            not isinstance(revision, int)
            or isinstance(revision, bool)
            or revision < 0
        ):
            raise ValueError("历史版本必须是非负整数")
        payload = self._participant_request(
            "GET",
            f"/v1/snapshots/{revision}",
        )
        snapshot = payload.get("snapshot")
        if not isinstance(snapshot, dict):
            raise V10TransportError("快照响应结构无效")
        return snapshot

    def leases(self) -> dict[str, object]:
        payload = self._participant_request("GET", "/v1/capability/leases")
        return {
            "ttl_seconds": payload.get("ttl_seconds"),
            "leases": payload.get("leases"),
            "events": payload.get("events"),
        }

    def execute(
        self,
        *,
        command_id: str,
        expected_revision: int,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        result = self._participant_request(
            "POST",
            "/v1/commands",
            body={
                "command_id": command_id,
                "expected_revision": expected_revision,
                "action": action,
                "payload": payload or {},
            },
        ).get("result")
        if not isinstance(result, dict):
            raise V10TransportError("命令响应结构无效")
        return result

    def prepare_rotation(self) -> dict[str, object]:
        with self._rotation_lock:
            current = self.vault.read(self.key)
            if current.pending is not None:
                raise CredentialVaultError(
                    "已有尚未处理的轮换，请先恢复或放弃",
                    code="ROTATION_PENDING",
                )
            payload = self._participant_request(
                "POST",
                "/v1/capability/rotations/prepare",
                body={},
            )
            rotation = payload.get("rotation")
            if not isinstance(rotation, dict):
                raise V10TransportError("轮换准备响应结构无效")
            try:
                rotation_id = validate_safe_id(
                    rotation["rotation_id"],
                    "轮换编号",
                )
                replacement_token = validate_token(
                    rotation["replacement_token"],
                    "替代能力凭据",
                )
                lease = _lease_from_response(rotation["lease"])
            except (KeyError, CredentialVaultError):
                raise V10TransportError("轮换准备响应结构无效") from None
            if rotation.get("old_token_still_active") is not True:
                raise V10TransportError("轮换准备响应未确认旧能力仍有效")
            self.vault.begin_rotation(
                self.key,
                rotation_id,
                replacement_token,
                lease,
            )
            return {
                "rotation_id": rotation_id,
                "lease": _lease_summary(lease),
                "pending_saved": True,
            }

    def finalize_pending(self) -> dict[str, object]:
        with self._rotation_lock:
            record = self.vault.read(self.key)
            pending = record.pending
            if pending is None:
                raise CredentialVaultError(
                    "没有待确认的轮换",
                    code="ROTATION_PENDING_MISSING",
                )
            if pending.intent != "finalize":
                raise CredentialVaultError(
                    "待处理轮换已标记为放弃",
                    code="ROTATION_INTENT_CONFLICT",
                )
            payload = self._participant_request(
                "POST",
                "/v1/capability/rotations/finalize",
                token=pending.replacement_token,
                body={"rotation_id": pending.rotation_id},
            )
            rotation = payload.get("rotation")
            if not isinstance(rotation, dict):
                raise V10TransportError("轮换确认响应结构无效")
            promoted = self.vault.promote_rotation(
                self.key,
                pending.rotation_id,
            )
            return {
                "rotation_id": pending.rotation_id,
                "status": rotation.get("status"),
                "old_revoked": rotation.get("old_revoked"),
                "superseded_count": rotation.get("superseded_count"),
                "already_completed": rotation.get("already_completed"),
                "lease": _lease_summary(promoted.lease),
            }

    def request_abort(self) -> dict[str, object]:
        with self._rotation_lock:
            record = self.vault.read(self.key)
            pending = record.pending
            if pending is None:
                raise CredentialVaultError(
                    "没有待放弃的轮换",
                    code="ROTATION_PENDING_MISSING",
                )
            pending_record = self.vault.mark_abort(
                self.key,
                pending.rotation_id,
            )
            pending = pending_record.pending
            assert pending is not None
            payload = self._participant_request(
                "POST",
                "/v1/capability/rotations/abort",
                token=pending.replacement_token,
                body={"rotation_id": pending.rotation_id},
            )
            rotation = payload.get("rotation")
            if not isinstance(rotation, dict):
                raise V10TransportError("放弃轮换响应结构无效")
            self.vault.clear_pending(
                self.key,
                pending.rotation_id,
                intent="abort",
            )
            return {
                "rotation_id": pending.rotation_id,
                "status": rotation.get("status"),
                "old_revoked": rotation.get("old_revoked"),
                "already_aborted": rotation.get("already_aborted"),
                "pending_cleared": True,
            }

    def recover(self) -> dict[str, object]:
        with self._rotation_lock:
            record = self.vault.read(self.key)
            pending = record.pending
            if pending is None:
                return {"recovered": False}
            if pending.intent == "finalize":
                result = self.finalize_pending()
            else:
                result = self.request_abort()
            return {"recovered": True, **result}

    def rotate(self) -> dict[str, object]:
        with self._rotation_lock:
            record = self.vault.read(self.key)
            recovered = record.pending is not None
            recovery_result = self.recover() if recovered else None
            prepared = self.prepare_rotation()
            finalized = self.finalize_pending()
            return {
                **finalized,
                "prepared_lease": prepared["lease"],
                "recovered_before_rotation": recovered,
                "recovery_result": recovery_result,
            }

    def revoke(self) -> dict[str, object]:
        with self._rotation_lock:
            payload = self._participant_request(
                "POST",
                "/v1/capability/revoke",
                body={},
            )
            self.vault.remove(self.key)
            return {"revoked": payload.get("revoked") is True}


__all__ = [
    "MAX_RESPONSE_BYTES",
    "V10AdminClient",
    "V10ClientError",
    "V10ParticipantClient",
    "V10TransportError",
]
