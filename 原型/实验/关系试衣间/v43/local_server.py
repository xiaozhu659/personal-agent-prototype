"""Loopback-only HTTP server for the v43 offline workbench."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from workbench_runtime import (  # noqa: E402
    WorkbenchError,
    WorkbenchRuntime,
)


WEB_ROOT = HERE / "web"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/vendor/lucide.min.js": (
        "vendor/lucide.min.js",
        "text/javascript; charset=utf-8",
    ),
    "/vendor/LUCIDE-LICENSE.txt": (
        "vendor/LUCIDE-LICENSE.txt",
        "text/plain; charset=utf-8",
    ),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
CASE_PATH = re.compile(r"^/api/cases/([A-Z0-9][A-Z0-9-]{1,79})$")
REPLAY_PATH = re.compile(
    r"^/api/cases/([A-Z0-9][A-Z0-9-]{1,79})/replay$"
)


class V43Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        runtime: WorkbenchRuntime,
        app_script: Path | None = None,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v43 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        self.static_overrides = (
            {"app.js": app_script.resolve()} if app_script is not None else {}
        )
        super().__init__(address, V43Handler)


class V43Handler(BaseHTTPRequestHandler):
    server: V43Server
    server_version = "DormAgentOfflineWorkbench/43"

    def log_message(self, format: str, *args: object) -> None:
        return

    def _headers(self) -> None:
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self._headers()
        self.end_headers()
        self.wfile.write(encoded)

    def _error(self, status: int, code: str, message: str) -> None:
        self._json(
            status,
            {"ok": False, "error": {"code": code, "message": message}},
        )

    def _local_host(self) -> bool:
        host = self.headers.get("Host", "")
        parsed = urlsplit(f"http://{host}")
        try:
            port = parsed.port
        except ValueError:
            return False
        return (
            parsed.hostname == "127.0.0.1"
            and parsed.username is None
            and parsed.password is None
            and port == self.server.server_address[1]
        )

    def _same_origin(self) -> bool:
        if not self._local_host():
            return False
        fetch_site = self.headers.get("Sec-Fetch-Site")
        if fetch_site and fetch_site not in {"same-origin", "none"}:
            return False
        origin = self.headers.get("Origin")
        expected = f"http://127.0.0.1:{self.server.server_address[1]}"
        return origin is None or origin == expected

    def _static(self, name: str, content_type: str) -> None:
        try:
            source = self.server.static_overrides.get(name, WEB_ROOT / name)
            body = source.read_bytes()
        except FileNotFoundError:
            self._error(404, "NOT_FOUND", "页面资源不存在")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._headers()
        self.end_headers()
        self.wfile.write(body)

    def _runtime_error(self, error: Exception) -> None:
        if isinstance(error, WorkbenchError):
            status = 404 if error.code == "CASE_NOT_FOUND" else 400
            self._error(status, error.code, str(error))
            return
        code = getattr(error, "code", "WORKBENCH_INTEGRITY_ERROR")
        status = 500
        message = "本机归档完整性校验失败，未返回未经验证的内容"
        self._error(status, str(code), message)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin():
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.query:
            self._error(400, "QUERY_NOT_ALLOWED", "本接口不接受查询参数")
            return
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self._headers()
            self.end_headers()
            return
        if parsed.path in STATIC_FILES:
            name, content_type = STATIC_FILES[parsed.path]
            self._static(name, content_type)
            return
        try:
            if parsed.path == "/api/health":
                self._json(200, self.server.runtime.health())
                return
            if parsed.path == "/api/state":
                self._json(
                    200,
                    {"ok": True, **self.server.runtime.state()},
                )
                return
            if parsed.path == "/api/integrity":
                report = self.server.runtime.integrity()
                self._json(200 if report["ok"] else 500, report)
                return
            replay_match = REPLAY_PATH.fullmatch(parsed.path)
            if replay_match:
                replay = self.server.runtime.replay(replay_match.group(1))
                self._json(200, {"ok": True, **replay})
                return
            case_match = CASE_PATH.fullmatch(parsed.path)
            if case_match:
                case = self.server.runtime.case(case_match.group(1))
                self._json(
                    200,
                    {
                        "ok": True,
                        "case": case,
                        "saved_case": True,
                        "external_model_calls": 0,
                    },
                )
                return
        except Exception as error:
            self._runtime_error(error)
            return
        self._error(404, "NOT_FOUND", "接口不存在")

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin():
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.query or parsed.path != "/api/start":
            self._error(
                405,
                "ONLY_START_IS_WRITABLE",
                "本工作台只允许首次启动离线模拟，其余内容只读",
            )
            return
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("application/json"):
            self._error(
                415,
                "JSON_REQUIRED",
                "启动请求必须使用 application/json",
            )
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0 or length > 1024:
            self._error(413, "BODY_TOO_LARGE", "启动请求正文过大")
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, ValueError):
            self._error(400, "JSON_INVALID", "启动请求不是有效 JSON")
            return
        if payload != {}:
            self._error(
                400,
                "START_FIELDS_NOT_ALLOWED",
                "启动操作不接受路径、模型、网络或凭据字段",
            )
            return
        try:
            state = self.server.runtime.start_or_restore()
        except Exception as error:
            self._runtime_error(error)
            return
        self._json(200, {"ok": True, **state})


def make_server(
    port: int = 8792,
    *,
    runtime: WorkbenchRuntime,
    app_script: Path | None = None,
) -> V43Server:
    if (
        not isinstance(port, int)
        or isinstance(port, bool)
        or not 0 <= port <= 65_535
    ):
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V43Server(
        ("127.0.0.1", port),
        runtime=runtime,
        app_script=app_script,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v43：可操作的离线集成工作台"
    )
    parser.add_argument("--port", type=int, default=8792)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--app-script", type=Path)
    parser.add_argument(
        "--runtime-module",
        help="可选的隔离运行时模块，必须导出 WorkbenchRuntime",
    )
    args = parser.parse_args()
    try:
        runtime_type = WorkbenchRuntime
        if args.runtime_module:
            if str(HERE.parent) not in sys.path:
                sys.path.insert(0, str(HERE.parent))
            runtime_type = importlib.import_module(
                args.runtime_module
            ).WorkbenchRuntime
        runtime = runtime_type(args.database)
        server = make_server(
            args.port,
            runtime=runtime,
            app_script=args.app_script,
        )
    except Exception as error:
        print(
            "关系试衣间 v43 未启动："
            f"{getattr(error, 'code', 'WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v43 离线工作台已启动：{base}")
    print(
        "仅绑定 127.0.0.1；首次启动使用离线确定性夹具；"
        "真实模型调用 0，API Key 访问 0。"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
