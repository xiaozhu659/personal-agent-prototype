"""Loopback JSON service for recoverable v13 rehearsal sessions."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
V10_ROOT = HERE.parent / "v10"
V11_ROOT = HERE.parent / "v11"
V12_ROOT = HERE.parent / "v12"
for path in (V10_ROOT, V11_ROOT, V12_ROOT, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from runtime import V13Runtime, _V12_SERVER  # noqa: E402
from vault import default_vault_path  # noqa: E402


WorkbenchServer = _V12_SERVER.WorkbenchServer
WorkbenchHandler = _V12_SERVER.WorkbenchHandler
SECURITY_HEADERS = _V12_SERVER.SECURITY_HEADERS
ENV_NAME = "DORMAGENT_V13_PROVISIONING_TOKEN"


class V13WorkbenchServer(WorkbenchServer):
    def __init__(self, address: tuple[str, int], runtime: V13Runtime) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v13 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        ThreadingHTTPServer.__init__(self, address, V13WorkbenchHandler)


class V13WorkbenchHandler(WorkbenchHandler):
    server: V13WorkbenchServer
    server_version = "DormAgentRelationshipWorkbench/13"

    def do_GET(self) -> None:
        if urlsplit(self.path).path != "/api/health":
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
                "service": "relationship-fitting-room-v13-backend",
                "local_only": True,
                "persistent_api": True,
                "credential_storage": "windows_dpapi_current_user",
                "workspace_room_pointer": True,
                "lifecycle_controls": True,
                "external_model_calls": 0,
                "room_id": runtime.session.current_room_id,
                "room_selection": runtime.room_selection,
                "restored_room_id": runtime.restored_room_id,
                "restored_api_port": runtime.restored_api_port,
                "ui_connected": False,
            },
        )


def make_workbench_server(
    runtime: V13Runtime,
    port: int = 8781,
) -> V13WorkbenchServer:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65_535:
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V13WorkbenchServer(("127.0.0.1", port), runtime)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v13：可恢复活动房间与生命周期控制的本机后端"
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=HERE / "artifacts" / "service-v13.sqlite3",
    )
    parser.add_argument("--vault", type=Path, default=None)
    parser.add_argument("--workspace-state", type=Path, default=None)
    parser.add_argument("--room-id", default=None)
    parser.add_argument("--port", type=int, default=8781)
    parser.add_argument(
        "--api-port",
        type=int,
        default=None,
        help="内部持久化 API 端口；省略或传 0 时恢复上次保存的端口",
    )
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
    print(f"关系试衣间 v13 后端已启动：{base}/api/health")
    print(f"当前房间：{runtime.session.current_room_id}（{runtime.room_selection}）")
    print(f"许：{base}/api/state?actor=synthetic-xu")
    print(f"陆：{base}/api/state?actor=synthetic-lu")
    print("仅绑定 127.0.0.1；本版只提供 JSON 后端，尚未连接前端；按 Ctrl+C 停止。")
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
    "V13WorkbenchHandler",
    "V13WorkbenchServer",
    "make_workbench_server",
]
