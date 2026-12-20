"""Loopback JSON service exposing the v12 API-backed rehearsal session."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
from urllib.parse import parse_qs, urlsplit


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
V10_ROOT = HERE.parent / "v10"
V11_ROOT = HERE.parent / "v11"
for path in (HERE, V7_ROOT, V10_ROOT, V11_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_leases import LeasePolicy  # noqa: E402
from development_fixture import FIXTURE_KEY, build_durable_room  # noqa: E402
from durable_backend import DurableRelationshipBackend  # noqa: E402
from lease_api import ApiSettings, make_server as make_v10_server  # noqa: E402
from session_adapter import (  # noqa: E402
    ApiRehearsalSession,
    ApiSessionError,
    SessionRevisionConflict,
)
from v10_client import V10AdminClient  # noqa: E402
from vault import LocalCredentialVault, default_vault_path  # noqa: E402


ENV_NAME = "DORMAGENT_V12_PROVISIONING_TOKEN"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}


class V12Runtime:
    """Owns the v10 API, encrypted vault and v12 session for one process."""

    def __init__(
        self,
        *,
        database: Path,
        vault_path: Path,
        provisioning_token: str,
        room_id: str = "v12-common-power-strip",
        api_port: int = 0,
        ttl_seconds: int = 3_600,
    ) -> None:
        if not isinstance(provisioning_token, str) or len(provisioning_token) < 32:
            raise ValueError("配置方凭据至少需要 32 个字符")
        self.database = database.expanduser().resolve()
        self.vault_path = vault_path.expanduser().resolve()
        self.backend = DurableRelationshipBackend(
            self.database,
            {FIXTURE_KEY: build_durable_room},
        )
        self.api_server = make_v10_server(
            self.backend,
            provisioning_token,
            settings=ApiSettings(port=api_port),
            lease_policy=LeasePolicy(ttl_seconds=ttl_seconds),
        )
        self.api_port = self.api_server.server_address[1]
        self.api_base_url = f"http://127.0.0.1:{self.api_port}"
        self._api_thread = threading.Thread(
            target=self.api_server.serve_forever,
            name="relationship-v12-api",
            daemon=True,
        )
        self._closed = False
        self._api_thread.start()
        try:
            self.vault = LocalCredentialVault(self.vault_path)
            self.admin = V10AdminClient(self.api_base_url, provisioning_token)
            self.session = ApiRehearsalSession(
                base_url=self.api_base_url,
                room_id=room_id,
                vault=self.vault,
                admin=self.admin,
                fixture_key=FIXTURE_KEY,
                auto_provision=True,
            )
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.api_server.shutdown()
        self.api_server.server_close()
        self._api_thread.join(timeout=5)
        if self._api_thread.is_alive():
            raise RuntimeError("v12 的 v10 API 线程未能停止")


class WorkbenchServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], runtime: V12Runtime) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v12 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        super().__init__(address, WorkbenchHandler)

    def server_close(self) -> None:
        try:
            super().server_close()
        finally:
            self.runtime.close()


class WorkbenchHandler(BaseHTTPRequestHandler):
    server: WorkbenchServer
    server_version = "DormAgentRelationshipWorkbench/12"

    def _json(self, status: int, payload: object) -> None:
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
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str, code: str) -> None:
        self._json(
            status,
            {"ok": False, "error": {"code": code, "message": message}},
        )

    def _local_request(self) -> bool:
        port = self.server.server_address[1]
        expected_host = f"127.0.0.1:{port}"
        if self.headers.get("Host") != expected_host:
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{expected_host}":
            return False
        return True

    def do_GET(self) -> None:
        if not self._local_request():
            self._error(403, "只接受本机回环同源请求", "LOCAL_ORIGIN_REQUIRED")
            return
        parsed = urlsplit(self.path)
        if parsed.path == "/api/health":
            runtime = self.server.runtime
            self._json(
                200,
                {
                    "ok": True,
                    "service": "relationship-fitting-room-v12-backend",
                    "local_only": True,
                    "persistent_api": True,
                    "credential_storage": "windows_dpapi_current_user",
                    "external_model_calls": 0,
                    "room_id": runtime.session.current_room_id,
                    "ui_connected": False,
                },
            )
            return
        if parsed.path == "/api/state":
            if parsed.query:
                actor = parse_qs(parsed.query).get("actor", [""])[0]
            else:
                actor = ""
            try:
                view = self.server.runtime.session.view(actor)
            except PermissionError as error:
                self._error(403, str(error), "ROLE_REQUIRED")
                return
            except ApiSessionError as error:
                self._error(
                    503 if "TRANSPORT" in error.code else 409,
                    str(error),
                    error.code,
                )
                return
            except ValueError as error:
                self._error(400, str(error), "REQUEST_ERROR")
                return
            except Exception:
                self._error(500, "服务器内部错误", "INTERNAL_ERROR")
                return
            self._json(200, {"ok": True, "view": view})
            return
        self._error(404, "接口不存在", "NOT_FOUND")

    def do_POST(self) -> None:
        if not self._local_request():
            self._error(403, "只接受本机回环同源请求", "LOCAL_ORIGIN_REQUIRED")
            return
        if urlsplit(self.path).path != "/api/action":
            self._error(404, "接口不存在", "NOT_FOUND")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "请求长度无效", "REQUEST_ERROR")
            return
        if length <= 0 or length > 65_536:
            self._error(400, "请求体为空或过大", "REQUEST_ERROR")
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(400, "请求体不是有效 JSON", "REQUEST_ERROR")
            return
        if not isinstance(body, dict) or set(body) - {"actor", "action", "payload"}:
            self._error(400, "请求体字段无效", "REQUEST_ERROR")
            return
        actor = body.get("actor")
        action = body.get("action")
        payload = body.get("payload", {})
        if not isinstance(actor, str) or not isinstance(action, str):
            self._error(400, "缺少角色或动作", "REQUEST_ERROR")
            return
        if not isinstance(payload, dict):
            self._error(400, "动作参数必须是对象", "REQUEST_ERROR")
            return
        try:
            view = self.server.runtime.session.perform(actor, action, payload)
        except PermissionError as error:
            self._error(403, str(error), "PERMISSION_DENIED")
            return
        except SessionRevisionConflict as error:
            self._error(409, str(error), error.code)
            return
        except ApiSessionError as error:
            self._error(
                503 if "TRANSPORT" in error.code else 409,
                str(error),
                error.code,
            )
            return
        except ValueError as error:
            self._error(400, str(error), "ACTION_REJECTED")
            return
        except Exception:
            self._error(500, "服务器内部错误", "INTERNAL_ERROR")
            return
        self._json(200, {"ok": True, "view": view})

    def _method_not_allowed(self) -> None:
        self._error(405, "接口不支持该请求方法", "METHOD_NOT_ALLOWED")

    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    def log_message(self, format: str, *args: object) -> None:
        return


def make_workbench_server(
    runtime: V12Runtime,
    port: int = 8780,
) -> WorkbenchServer:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65_535:
        raise ValueError("端口必须是 0 至 65535 的整数")
    return WorkbenchServer(("127.0.0.1", port), runtime)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v12：v10 持久化 API 驱动的本机会话后端"
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=HERE / "artifacts" / "service-v12.sqlite3",
    )
    parser.add_argument("--vault", type=Path, default=None)
    parser.add_argument("--room-id", default="v12-common-power-strip")
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--api-port", type=int, default=0)
    parser.add_argument("--ttl-seconds", type=int, default=3_600)
    args = parser.parse_args()
    provisioning_token = os.environ.get(ENV_NAME, "")
    if len(provisioning_token) < 32:
        parser.error(f"请先通过环境变量 {ENV_NAME} 设置至少 32 个字符的配置方凭据")
    runtime = V12Runtime(
        database=args.database,
        vault_path=args.vault or default_vault_path(),
        provisioning_token=provisioning_token,
        room_id=args.room_id,
        api_port=args.api_port,
        ttl_seconds=args.ttl_seconds,
    )
    server = make_workbench_server(runtime, args.port)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v12 后端已启动：{base}/api/health")
    print(f"许：{base}/api/state?actor=synthetic-xu")
    print(f"陆：{base}/api/state?actor=synthetic-lu")
    print("仅绑定 127.0.0.1；本版只提供 JSON 后端，不提供页面；按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


__all__ = [
    "ENV_NAME",
    "V12Runtime",
    "WorkbenchHandler",
    "WorkbenchServer",
    "make_workbench_server",
]
