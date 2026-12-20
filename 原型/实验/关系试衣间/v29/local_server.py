"""v29 loopback-only HTTP service for the persistent timeline workspace."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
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
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
RUN_ID = r"(?:run|branch)-[0-9a-f]{10}"
RUN_PATH = re.compile(rf"^/api/runs/({RUN_ID})$")
BRANCH_PATH = re.compile(rf"^/api/runs/({RUN_ID})/branches$")
MAX_BODY = 32_768

from runtime import (  # noqa: E402
    SimulationInputError,
    TimelineRuntimeError,
    scenario_ids,
)
from timeline_store import (  # noqa: E402
    RunNotFoundError,
    StoreCapacityError,
    StoreIntegrityError,
    TimelineStore,
)


class V29Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        store: TimelineStore | None = None,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v29 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.store = store or TimelineStore()
        super().__init__(address, V29Handler)


class V29Handler(BaseHTTPRequestHandler):
    server: V29Server
    server_version = "DormAgentPersistentTimeline/29"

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

    def _static(self, name: str, content_type: str) -> None:
        path = WEB_ROOT / name
        try:
            body = path.read_bytes()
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

    def _same_origin(self, *, required: bool) -> bool:
        if not self._local_host():
            return False
        fetch_site = self.headers.get("Sec-Fetch-Site")
        if fetch_site and fetch_site not in {"same-origin", "none"}:
            return False
        origin = self.headers.get("Origin")
        expected = f"http://127.0.0.1:{self.server.server_address[1]}"
        if required and origin != expected:
            return False
        if origin is not None and origin != expected:
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin(required=False):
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
        if parsed.path == "/api/health":
            self._json(
                200,
                {
                    "ok": True,
                    "service": "relationship-fitting-room-v29-persistent-timeline",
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
                    "complete_time_labels": True,
                    "two_channel_timeline": True,
                    "scenarios": scenario_ids(),
                    "production_ready": False,
                    **self.server.store.summary(),
                },
            )
            return
        if parsed.path == "/api/integrity":
            report = self.server.store.verify_integrity()
            self._json(
                200 if report["ok"] else 500,
                {"ok": report["ok"], "integrity": report},
            )
            return
        if parsed.path == "/api/runs":
            try:
                runs = self.server.store.list_runs()
            except StoreIntegrityError:
                self._error(
                    500,
                    "STORE_INTEGRITY_ERROR",
                    "保存的时间线完整性校验失败",
                )
                return
            self._json(200, {"ok": True, "runs": runs})
            return
        match = RUN_PATH.fullmatch(parsed.path)
        if match:
            try:
                run = self.server.store.get(match.group(1))
            except RunNotFoundError:
                self._error(404, "RUN_NOT_FOUND", "找不到这次模拟记录")
                return
            except StoreIntegrityError:
                self._error(
                    500,
                    "STORE_INTEGRITY_ERROR",
                    "保存的时间线完整性校验失败",
                )
                return
            self._json(
                200,
                {
                    "ok": True,
                    "run": run,
                    "replayed_saved_trace": True,
                    "agent_rerun": False,
                },
            )
            return
        self._error(404, "NOT_FOUND", "接口不存在")

    def _body(self) -> dict[str, Any] | None:
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            self._error(415, "JSON_REQUIRED", "请求体必须是 JSON")
            return None
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "")
        except ValueError:
            self._error(411, "LENGTH_REQUIRED", "请求长度无效")
            return None
        if not 0 < length <= MAX_BODY:
            self._error(413, "BODY_TOO_LARGE", "请求体过大或为空")
            return None
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(400, "INVALID_JSON", "请求体不是合法 JSON")
            return None
        if not isinstance(body, dict):
            self._error(400, "OBJECT_REQUIRED", "请求体必须是 JSON 对象")
            return None
        return body

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin(required=True):
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.query:
            self._error(400, "QUERY_NOT_ALLOWED", "本接口不接受查询参数")
            return
        if parsed.path not in {"/api/runs"} and not BRANCH_PATH.fullmatch(parsed.path):
            self._error(404, "NOT_FOUND", "接口不存在")
            return
        body = self._body()
        if body is None:
            return
        try:
            if parsed.path == "/api/runs":
                if set(body) - {"config"}:
                    raise SimulationInputError("unknown request fields")
                run = self.server.store.start(body.get("config"))
                self._json(201, {"ok": True, "run": run})
                return
            match = BRANCH_PATH.fullmatch(parsed.path)
            assert match is not None
            if set(body) != {"from_node", "changes"}:
                raise SimulationInputError(
                    "branch request requires exactly from_node and changes"
                )
            from_node = body["from_node"]
            changes = body["changes"]
            if not isinstance(from_node, str) or not isinstance(changes, list):
                raise SimulationInputError("invalid branch request shape")
            run = self.server.store.branch(
                match.group(1),
                from_node=from_node,
                changes=changes,
            )
            self._json(201, {"ok": True, "run": run})
        except SimulationInputError as error:
            self._error(400, "SIMULATION_INPUT_INVALID", str(error))
        except RunNotFoundError:
            self._error(404, "RUN_NOT_FOUND", "找不到源模拟记录")
        except StoreCapacityError:
            self._error(507, "STORE_CAPACITY_REACHED", "本机时间线已达到容量上限")
        except StoreIntegrityError:
            self._error(500, "STORE_INTEGRITY_ERROR", "时间线完整性校验失败")
        except TimelineRuntimeError:
            self._error(500, "TIMELINE_RUNTIME_ERROR", "时间线运行器未完成本次操作")
        except Exception:
            self._error(500, "INTERNAL_ERROR", "本机服务遇到未预期错误")


def make_server(
    port: int = 8789,
    *,
    store: TimelineStore | None = None,
) -> V29Server:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65_535:
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V29Server(("127.0.0.1", port), store=store)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v29：可保存、可回顾、可分叉的本机时间线工作台"
    )
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    store = TimelineStore(args.database) if args.database else TimelineStore()
    server = make_server(args.port, store=store)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v29 时间线工作台已启动：{base}")
    print("仅绑定 127.0.0.1；离线合成与离线原子回显夹具；外部模型调用 0；按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
