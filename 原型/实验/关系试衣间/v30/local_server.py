"""v30 loopback-only workbench service with nested-branch presentation.

The frozen v29 HTTP handler supplies routing, origin checks and JSON bounds.
v30 overrides only its service declaration and serves the v29 page assets
with two checked in-memory changes: version text v29 -> v30, and the branch
button gate enabled for branch runs as well as roots.
"""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import sys
from typing import Any
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer

from runtime import scenario_ids
from timeline_store import TimelineStore


HERE = Path(__file__).resolve().parent
V29_ROOT = HERE.parent / "v29"


def _load_v29_server_private() -> Any:
    module_name = "relationship_v30_server_from_v29_frozen"
    spec = importlib.util.spec_from_file_location(
        module_name,
        V29_ROOT / "local_server.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the frozen v29 local server")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_base = _load_v29_server_private()

_index_source = (V29_ROOT / "web" / "index.html").read_text(encoding="utf-8")
if "v29" not in _index_source:
    raise RuntimeError("v29 page no longer matches the checked v30 UI overlay")
_V30_INDEX = _index_source.replace("v29", "v30")

_APP_GATE = "const canCreateBranch = !run.parent;"
_app_source = (V29_ROOT / "web" / "app.js").read_text(encoding="utf-8")
if _app_source.count(_APP_GATE) != 1:
    raise RuntimeError("v29 page no longer matches the checked v30 branch gate")
_V30_APP = _app_source.replace(
    _APP_GATE,
    "const canCreateBranch = true; // v30 enables nested branch reruns",
)


class V30Handler(_base.V29Handler):
    server_version = "DormAgentNestedBranchTimeline/30"

    def _send_text(self, body: str, content_type: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self._headers()
        self.end_headers()
        self.wfile.write(encoded)

    def _static(self, name: str, content_type: str) -> None:
        if name == "index.html":
            self._send_text(_V30_INDEX, content_type)
            return
        if name == "app.js":
            self._send_text(_V30_APP, content_type)
            return
        super()._static(name, content_type)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path != "/api/health":
            super().do_GET()
            return
        if not self._same_origin(required=False):
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.query:
            self._error(400, "QUERY_NOT_ALLOWED", "本接口不接受查询参数")
            return
        self._json(
            200,
            {
                "ok": True,
                "service": "relationship-fitting-room-v30-nested-branch-timeline",
                "local_only": True,
                "offline_synthetic_engine": True,
                "offline_atom_echo_presentation_fixture": True,
                "external_model_calls": 0,
                "real_profile_or_key_access": False,
                "autonomous_loop": True,
                "persistent_sqlite": True,
                "audit_hash_chain": True,
                "saved_replay_without_rerun": True,
                "branch_rerun": True,
                "nested_branch_rerun": True,
                "extended_host_boundary_projection": True,
                "reused_v29_workbench_ui_with_v30_branch_flag": True,
                "complete_time_labels": True,
                "two_channel_timeline": True,
                "scenarios": scenario_ids(),
                "production_ready": False,
                **self.server.store.summary(),
            },
        )


class V30Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        store: TimelineStore | None = None,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v30 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.store = store or TimelineStore()
        super().__init__(address, V30Handler)


def make_server(
    port: int = 8790,
    *,
    store: TimelineStore | None = None,
) -> V30Server:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65_535:
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V30Server(("127.0.0.1", port), store=store)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v30：支持嵌套分支的持久化时间线工作台"
    )
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    store = TimelineStore(args.database)
    server = make_server(args.port, store=store)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v30 时间线工作台已启动：{base}")
    print("仅绑定 127.0.0.1；离线合成与离线原子回显夹具；支持嵌套分支；外部模型调用 0。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
