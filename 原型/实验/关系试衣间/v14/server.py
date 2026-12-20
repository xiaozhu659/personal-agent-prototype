"""Local-only HTTP server for the v14 fixture-aware rehearsal experience."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
WEB_ROOT = HERE / "web"
V13_ROOT = HERE.parent / "v13"
V12_ROOT = HERE.parent / "v12"
for path in (
    HERE.parent / "v7",
    HERE.parent / "v10",
    HERE.parent / "v11",
    V12_ROOT,
    V13_ROOT,
    HERE,
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from runtime import V13Runtime, _V12_SERVER  # noqa: E402
from vault import default_vault_path  # noqa: E402


WorkbenchServer = _V12_SERVER.WorkbenchServer
WorkbenchHandler = _V12_SERVER.WorkbenchHandler
ENV_NAME = "DORMAGENT_V14_PROVISIONING_TOKEN"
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
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class V14WorkbenchServer(WorkbenchServer):
    def __init__(self, address: tuple[str, int], runtime: V13Runtime) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v14 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        ThreadingHTTPServer.__init__(self, address, V14WorkbenchHandler)


class V14WorkbenchHandler(WorkbenchHandler):
    server: V14WorkbenchServer
    server_version = "DormAgentRelationshipWorkbench/14"

    def _static_headers(self, content_type: str, length: int) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()

    def _serve_static(self, entry: tuple[str, str]) -> None:
        filename, content_type = entry
        path = WEB_ROOT / filename
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self._error(404, "页面资源不存在", "NOT_FOUND")
            return
        self._static_headers(content_type, len(body))
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path in STATIC_FILES:
            if not self._local_request():
                self._error(
                    403,
                    "只接受本机回环同源请求",
                    "LOCAL_ORIGIN_REQUIRED",
                )
                return
            self._serve_static(STATIC_FILES[parsed.path])
            return
        if parsed.path != "/api/health":
            super().do_GET()
            return
        if not self._local_request():
            self._error(403, "只接受本机回环同源请求", "LOCAL_ORIGIN_REQUIRED")
            return
        runtime = self.server.runtime
        self._json(
            200,
            {
                "ok": True,
                "service": "relationship-fitting-room-v14-experience",
                "backend_service": "relationship-fitting-room-v13-backend",
                "local_only": True,
                "persistent_api": True,
                "credential_storage": "windows_dpapi_current_user",
                "workspace_room_pointer": True,
                "lifecycle_controls": True,
                "presentation_modes": ["experience", "owner"],
                "external_model_calls": 0,
                "room_id": runtime.session.current_room_id,
                "room_selection": runtime.room_selection,
                "restored_room_id": runtime.restored_room_id,
                "restored_api_port": runtime.restored_api_port,
                "ui_connected": True,
                "fixture_aware_ui": True,
            },
        )


def make_workbench_server(
    runtime: V13Runtime,
    port: int = 8782,
) -> V14WorkbenchServer:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65_535:
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V14WorkbenchServer(("127.0.0.1", port), runtime)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v14：夹具感知的简明过程、结果与负责人详情"
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=HERE / "artifacts" / "service-v14.sqlite3",
    )
    parser.add_argument("--vault", type=Path, default=None)
    parser.add_argument("--workspace-state", type=Path, default=None)
    parser.add_argument("--room-id", default=None)
    parser.add_argument("--port", type=int, default=8782)
    parser.add_argument("--api-port", type=int, default=None)
    parser.add_argument("--ttl-seconds", type=int, default=3_600)
    args = parser.parse_args()
    provisioning_token = os.environ.get(ENV_NAME, "")
    if len(provisioning_token) < 32:
        parser.error(f"请先通过环境变量 {ENV_NAME} 设置至少 32 个字符的配置方凭据")
    runtime = V13Runtime(
        database=args.database,
        vault_path=args.vault or default_vault_path(),
        provisioning_token=provisioning_token,
        room_id=args.room_id,
        workspace_state_path=args.workspace_state,
        api_port=args.api_port,
        ttl_seconds=args.ttl_seconds,
    )
    server = make_workbench_server(runtime, args.port)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v14 已启动：{base}/?actor=synthetic-xu")
    print(f"陆（合成）入口：{base}/?actor=synthetic-lu")
    print(f"当前活动房间：{runtime.session.current_room_id}")
    print("仅绑定 127.0.0.1；本机角色切换不是登录认证；按 Ctrl+C 停止。")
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
    "SECURITY_HEADERS",
    "STATIC_FILES",
    "V14WorkbenchHandler",
    "V14WorkbenchServer",
    "make_workbench_server",
]
