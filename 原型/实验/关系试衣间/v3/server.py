"""Local-only HTTP server for the v3 relationship rehearsal workbench."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse

V3_ROOT = Path(__file__).resolve().parent
WEB_ROOT = V3_ROOT / "web"
if str(V3_ROOT) not in sys.path:
    sys.path.insert(0, str(V3_ROOT))

from session import RehearsalSession  # noqa: E402


STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class RehearsalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: RehearsalSession) -> None:
        self.app = app
        super().__init__(address, RehearsalHandler)

    def server_close(self) -> None:
        super().server_close()
        self.app.close()


class RehearsalHandler(BaseHTTPRequestHandler):
    server: RehearsalServer
    server_version = "DormAgentRehearsal/3"

    def _headers(self, status: int, content_type: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _error(self, status: int, message: str, code: str = "REQUEST_ERROR") -> None:
        self._json(status, {"ok": False, "error": {"code": code, "message": message}})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._json(
                200,
                {
                    "ok": True,
                    "service": "relationship-fitting-room-v3",
                    "local_only": True,
                    "external_model_calls": 0,
                },
            )
            return
        if parsed.path == "/api/state":
            actor = parse_qs(parsed.query).get("actor", [""])[0]
            try:
                self._json(200, {"ok": True, "view": self.server.app.view(actor)})
            except PermissionError as error:
                self._error(403, str(error), "ROLE_REQUIRED")
            except ValueError as error:
                self._error(400, str(error))
            return
        static = STATIC_FILES.get(parsed.path)
        if static is None:
            self._error(404, "页面不存在", "NOT_FOUND")
            return
        filename, content_type = static
        path = WEB_ROOT / filename
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self._error(404, "页面资源不存在", "NOT_FOUND")
            return
        self._headers(200, content_type, len(body))
        self.wfile.write(body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/action":
            self._error(404, "接口不存在", "NOT_FOUND")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "请求长度无效")
            return
        if length <= 0 or length > 65_536:
            self._error(400, "请求体为空或过大")
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(400, "请求体不是有效 JSON")
            return
        if not isinstance(body, dict):
            self._error(400, "请求体必须是对象")
            return
        actor = body.get("actor")
        action = body.get("action")
        payload = body.get("payload", {})
        if not isinstance(actor, str) or not isinstance(action, str):
            self._error(400, "缺少角色或动作")
            return
        try:
            view = self.server.app.perform(actor, action, payload)
            self._json(200, {"ok": True, "view": view})
        except PermissionError as error:
            self._error(403, str(error), "PERMISSION_DENIED")
        except (ValueError, KeyError) as error:
            self._error(400, str(error), "ACTION_REJECTED")

    def log_message(self, format: str, *args: object) -> None:
        # Keep the local console concise; request bodies are never logged.
        return


def make_server(
    port: int = 8765,
    *,
    session: RehearsalSession | None = None,
) -> RehearsalServer:
    return RehearsalServer(("127.0.0.1", port), session or RehearsalSession())


def main() -> None:
    parser = argparse.ArgumentParser(description="关系试衣间 v3 两人本机演练工作台")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = make_server(args.port)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v3 已启动：{base}/?actor=synthetic-lin")
    print(f"周（合成）入口：{base}/?actor=synthetic-zhou")
    print("仅绑定 127.0.0.1；本机角色切换不是登录认证；按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
