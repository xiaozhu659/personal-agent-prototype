"""Controlled loopback HTTP API for the v7 durable relationship backend."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import unquote, urlsplit


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
if str(V7_ROOT) not in sys.path:
    sys.path.insert(0, str(V7_ROOT))

from durable_backend import (  # noqa: E402
    ActorCapability,
    BackendError,
    CapabilityError,
    DurableRelationshipBackend,
    IdempotencyConflict,
    LifecycleError,
    StaleRevisionError,
)


MAX_BODY_BYTES = 65_536
MAX_TOKEN_LENGTH = 256
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SNAPSHOT_PATH = re.compile(r"^/v1/snapshots/(0|[1-9][0-9]{0,8})$")
_INTEGRITY_PATH = re.compile(r"^/v1/admin/rooms/([^/]+)/integrity$")
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class ApiProblem(Exception):
    """An HTTP error that is safe to return without internal details."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _auth_token(headers) -> str:
    value = headers.get("Authorization")
    if not isinstance(value, str) or not value:
        raise ApiProblem(401, "authorization_missing", "需要 Bearer 能力凭据")
    scheme, separator, token = value.partition(" ")
    if (
        separator != " "
        or scheme.lower() != "bearer"
        or not token
        or token.strip() != token
        or len(token) > MAX_TOKEN_LENGTH
    ):
        raise ApiProblem(401, "authorization_invalid", "能力凭据格式无效")
    return token


def _header_id(headers, name: str, label: str) -> str:
    value = headers.get(name)
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        raise ApiProblem(401, "capability_context_missing", f"缺少有效的{label}")
    return value


def _strict_object(
    value: object,
    *,
    allowed: set[str],
    required: set[str],
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ApiProblem(400, "invalid_json_shape", "请求体必须是对象")
    extra = set(value) - allowed
    missing = required - set(value)
    if extra:
        raise ApiProblem(
            400,
            "unknown_fields",
            f"请求包含未知字段：{', '.join(sorted(extra))}",
        )
    if missing:
        raise ApiProblem(
            400,
            "missing_fields",
            f"请求缺少字段：{', '.join(sorted(missing))}",
        )
    return value


@dataclass(frozen=True)
class ApiSettings:
    bind_host: str = "127.0.0.1"
    port: int = 0
    max_body_bytes: int = MAX_BODY_BYTES

    def validate(self) -> None:
        if self.bind_host != "127.0.0.1":
            raise ValueError("v8 只允许绑定 IPv4 回环地址 127.0.0.1")
        if (
            not isinstance(self.port, int)
            or isinstance(self.port, bool)
            or not 0 <= self.port <= 65_535
        ):
            raise ValueError("端口必须是 0 至 65535 的整数")
        if (
            not isinstance(self.max_body_bytes, int)
            or isinstance(self.max_body_bytes, bool)
            or not 1_024 <= self.max_body_bytes <= 1_048_576
        ):
            raise ValueError("请求体上限必须在 1024 至 1048576 字节之间")


class LocalProtocolApplication:
    """Authentication and transport adapter over the existing v7 backend."""

    def __init__(
        self,
        backend: DurableRelationshipBackend,
        provisioning_token: str,
    ) -> None:
        if not isinstance(provisioning_token, str) or len(provisioning_token) < 32:
            raise ValueError("配置方凭据至少需要 32 个字符")
        self.backend = backend
        self._provisioning_hash = _token_hash(provisioning_token)

    def _require_provisioner(self, headers) -> None:
        token = _auth_token(headers)
        if not hmac.compare_digest(_token_hash(token), self._provisioning_hash):
            raise ApiProblem(403, "provisioner_invalid", "配置方凭据无效")

    @staticmethod
    def _capability(headers) -> ActorCapability:
        token = _auth_token(headers)
        room_id = _header_id(headers, "X-Room-Id", "房间编号")
        actor_id = _header_id(headers, "X-Actor-Id", "参与者编号")
        return ActorCapability(room_id=room_id, actor_id=actor_id, token=token)

    def provision(self, headers, body: dict[str, object]) -> dict[str, object]:
        self._require_provisioner(headers)
        room = self.backend.create_room(
            body["room_id"],
            body["fixture_key"],
        )
        return {
            "schema": "relationship-fitting-room-v8-provisioned",
            "local_only": True,
            "authentication": "local_provisioning_capability",
            "room_id": room.room_id,
            "fixture_key": room.fixture_key,
            "participants": list(room.participants),
            "revision": room.revision,
            "lifecycle_state": room.lifecycle_state,
            "capabilities": [
                {"actor_id": item.actor_id, "token": item.token}
                for item in room.capabilities
            ],
        }

    def view(self, headers) -> dict[str, object]:
        return self.backend.view(self._capability(headers))

    def history(self, headers) -> list[dict[str, object]]:
        return self.backend.history(self._capability(headers))

    def snapshot(self, headers, revision: int) -> dict[str, object]:
        return self.backend.snapshot_at(self._capability(headers), revision)

    def execute(self, headers, body: dict[str, object]) -> dict[str, object]:
        result = self.backend.execute(
            self._capability(headers),
            command_id=body["command_id"],
            expected_revision=body["expected_revision"],
            action=body["action"],
            payload=body.get("payload", {}),
        )
        return {
            "room_id": result.room_id,
            "command_id": result.command_id,
            "revision": result.revision,
            "lifecycle_state": result.lifecycle_state,
            "event_hash": result.event_hash,
            "state_digest": result.state_digest,
            "replayed": result.replayed,
        }

    def revoke(self, headers) -> dict[str, object]:
        self.backend.revoke_capability(self._capability(headers))
        return {"revoked": True}

    def integrity(self, headers, room_id: str) -> dict[str, object]:
        self._require_provisioner(headers)
        report = self.backend.verify_integrity(room_id)
        return {
            "room_id": report.room_id,
            "ok": report.ok,
            "checked_revisions": report.checked_revisions,
            "checked_events": report.checked_events,
            "failures": list(report.failures),
        }


class LocalApiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        settings: ApiSettings,
        application: LocalProtocolApplication,
    ) -> None:
        settings.validate()
        if address[0] != settings.bind_host:
            raise ValueError("监听地址与受控设置不一致")
        self.settings = settings
        self.application = application
        super().__init__(address, LocalApiHandler)


class LocalApiHandler(BaseHTTPRequestHandler):
    server: LocalApiServer
    server_version = "DormAgentRelationshipAPI/8"
    protocol_version = "HTTP/1.1"

    def _send_json(
        self,
        status: int,
        payload: object,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.close_connection = True
        self.wfile.write(body)

    def _send_problem(self, problem: ApiProblem) -> None:
        error: dict[str, object] = {
            "code": problem.code,
            "message": problem.message,
        }
        if problem.details:
            error["details"] = problem.details
        self._send_json(
            problem.status,
            {"ok": False, "error": error},
            extra_headers=problem.headers,
        )

    def _host_is_allowed(self) -> bool:
        port = self.server.server_address[1]
        value = self.headers.get("Host", "").strip().lower()
        return value in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _origin_is_allowed(self) -> bool:
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        if origin is not None:
            allowed = {
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
            }
            if origin.rstrip("/") not in allowed:
                return False
        fetch_site = self.headers.get("Sec-Fetch-Site")
        return fetch_site is None or fetch_site in {"same-origin", "none"}

    def _guard(self, callback) -> None:
        try:
            if not self._host_is_allowed():
                raise ApiProblem(421, "host_not_allowed", "请求 Host 不是本机回环地址")
            if not self._origin_is_allowed():
                raise ApiProblem(403, "origin_not_allowed", "请求来源不是本机同源页面")
            callback()
        except ApiProblem as problem:
            self._send_problem(problem)
        except StaleRevisionError as error:
            self._send_problem(
                ApiProblem(
                    412,
                    "stale_revision",
                    str(error),
                    details={
                        "expected_revision": error.expected,
                        "current_revision": error.current,
                    },
                )
            )
        except IdempotencyConflict as error:
            self._send_problem(ApiProblem(409, "idempotency_conflict", str(error)))
        except LifecycleError as error:
            self._send_problem(ApiProblem(409, "lifecycle_conflict", str(error)))
        except CapabilityError:
            self._send_problem(
                ApiProblem(403, "capability_invalid", "能力凭据无效、越权或已经撤销")
            )
        except BackendError as error:
            self._send_problem(ApiProblem(400, "request_rejected", str(error)))
        except sqlite3.Error:
            self._send_problem(
                ApiProblem(503, "storage_unavailable", "持久化存储暂时不可用")
            )
        except Exception:
            self._send_problem(
                ApiProblem(500, "internal_error", "服务处理请求失败")
            )

    def _read_json(self) -> dict[str, object]:
        if self.headers.get("Transfer-Encoding"):
            raise ApiProblem(415, "transfer_encoding_unsupported", "不支持流式请求体")
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            raise ApiProblem(415, "content_type_required", "请求体必须是 application/json")
        length_value = self.headers.get("Content-Length")
        if length_value is None:
            raise ApiProblem(411, "content_length_required", "请求缺少 Content-Length")
        try:
            length = int(length_value)
        except ValueError as error:
            raise ApiProblem(400, "content_length_invalid", "请求长度无效") from error
        if length <= 0:
            raise ApiProblem(400, "body_empty", "请求体不能为空")
        if length > self.server.settings.max_body_bytes:
            raise ApiProblem(413, "body_too_large", "请求体超过本机接口上限")
        raw = self.rfile.read(length)
        try:
            value = json.loads(
                raw.decode("utf-8"),
                parse_constant=lambda item: (_ for _ in ()).throw(
                    ValueError(f"invalid constant: {item}")
                ),
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            raise ApiProblem(400, "invalid_json", "请求体不是有效 JSON") from error
        if not isinstance(value, dict):
            raise ApiProblem(400, "invalid_json_shape", "请求体必须是对象")
        return value

    def _path(self) -> str:
        parsed = urlsplit(self.path)
        if parsed.query or parsed.fragment:
            raise ApiProblem(400, "query_not_supported", "接口不接受查询参数")
        return parsed.path

    def do_GET(self) -> None:
        def handle() -> None:
            path = self._path()
            if path in {"/health", "/v1/health"}:
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "relationship-fitting-room-v8",
                        "local_only": True,
                        "external_model_calls": 0,
                    },
                )
                return
            if path == "/v1/me":
                self._send_json(
                    200,
                    {"ok": True, "view": self.server.application.view(self.headers)},
                )
                return
            if path == "/v1/history":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "events": self.server.application.history(self.headers),
                    },
                )
                return
            snapshot = _SNAPSHOT_PATH.fullmatch(path)
            if snapshot:
                revision = int(snapshot.group(1))
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "snapshot": self.server.application.snapshot(
                            self.headers,
                            revision,
                        ),
                    },
                )
                return
            integrity = _INTEGRITY_PATH.fullmatch(path)
            if integrity:
                room_id = unquote(integrity.group(1))
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "integrity": self.server.application.integrity(
                            self.headers,
                            room_id,
                        ),
                    },
                )
                return
            raise ApiProblem(404, "not_found", "接口不存在")

        self._guard(handle)

    def do_POST(self) -> None:
        def handle() -> None:
            path = self._path()
            if path not in {"/v1/rooms", "/v1/commands", "/v1/capability/revoke"}:
                raise ApiProblem(404, "not_found", "接口不存在")
            body = self._read_json()
            if path == "/v1/rooms":
                exact = _strict_object(
                    body,
                    allowed={"room_id", "fixture_key"},
                    required={"room_id", "fixture_key"},
                )
                provisioned = self.server.application.provision(self.headers, exact)
                self._send_json(201, {"ok": True, "provisioned": provisioned})
                return
            if path == "/v1/commands":
                exact = _strict_object(
                    body,
                    allowed={
                        "command_id",
                        "expected_revision",
                        "action",
                        "payload",
                    },
                    required={"command_id", "expected_revision", "action"},
                )
                expected = exact["expected_revision"]
                if (
                    not isinstance(expected, int)
                    or isinstance(expected, bool)
                    or expected < 0
                ):
                    raise ApiProblem(
                        400,
                        "expected_revision_invalid",
                        "expected_revision 必须是非负整数",
                    )
                if "payload" in exact and not isinstance(exact["payload"], dict):
                    raise ApiProblem(
                        400,
                        "payload_invalid",
                        "payload 必须是对象",
                    )
                result = self.server.application.execute(self.headers, exact)
                self._send_json(200, {"ok": True, "result": result})
                return
            _strict_object(body, allowed=set(), required=set())
            revoked = self.server.application.revoke(self.headers)
            self._send_json(200, {"ok": True, **revoked})

        self._guard(handle)

    def _method_not_allowed(self) -> None:
        self._send_problem(
            ApiProblem(
                405,
                "method_not_allowed",
                "接口不支持该请求方法",
                headers={"Allow": "GET, POST"},
            )
        )

    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    def log_message(self, format: str, *args: object) -> None:
        # Request authorization values and bodies must never reach console logs.
        return


def make_server(
    backend: DurableRelationshipBackend,
    provisioning_token: str,
    *,
    settings: ApiSettings | None = None,
) -> LocalApiServer:
    actual = settings or ApiSettings()
    actual.validate()
    application = LocalProtocolApplication(backend, provisioning_token)
    return LocalApiServer(
        (actual.bind_host, actual.port),
        actual,
        application,
    )


__all__ = [
    "ApiProblem",
    "ApiSettings",
    "LocalApiServer",
    "LocalProtocolApplication",
    "MAX_BODY_BYTES",
    "make_server",
]
