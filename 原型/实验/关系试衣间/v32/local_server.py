"""Loopback-only read mode for the v32 reviewed-expression workbench."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from evidence_runtime import (  # noqa: E402
    EvidenceTimelineStore,
    RunNotFoundError,
    StoreIntegrityError,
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
RUN_PATH = re.compile(r"^/api/runs/(run|branch)-[0-9a-f]{10}$")


class V32Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        store: EvidenceTimelineStore,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v32 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.store = store
        super().__init__(address, V32Handler)


class V32Handler(BaseHTTPRequestHandler):
    server: V32Server
    server_version = "DormAgentReviewedExpressionWorkbench/32"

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
            body = (WEB_ROOT / name).read_bytes()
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
        if parsed.path == "/api/health":
            self._json(
                200,
                {
                    "ok": True,
                    "service": "relationship-fitting-room-v32-reviewed-expression-workbench",
                    "local_only": True,
                    "read_only": True,
                    "reviewed_real_flash_evidence": True,
                    "offline_synthetic_decisions": True,
                    "external_model_calls": 0,
                    "api_key_access": False,
                    "real_profile_access": False,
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
            self._json(
                200,
                {
                    "ok": True,
                    "runs": self.server.store.list_runs(),
                    "external_model_calls": 0,
                },
            )
            return
        if RUN_PATH.fullmatch(parsed.path):
            run_id = parsed.path.rsplit("/", 1)[1]
            try:
                run = self.server.store.get(run_id)
            except RunNotFoundError:
                self._error(404, "RUN_NOT_FOUND", "找不到这条已审轨迹")
                return
            except StoreIntegrityError:
                self._error(
                    500,
                    "STORE_INTEGRITY_ERROR",
                    "证据归档完整性校验失败",
                )
                return
            self._json(
                200,
                {
                    "ok": True,
                    "run": run,
                    "replayed_saved_trace": True,
                    "agent_rerun": False,
                    "external_model_calls": 0,
                },
            )
            return
        self._error(404, "NOT_FOUND", "接口不存在")

    def do_POST(self) -> None:
        if not self._same_origin():
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        self._error(
            405,
            "READ_ONLY_WORKBENCH",
            "本工作台只读重放已审证据，不启动新模拟或新分支",
        )


def make_server(
    port: int = 8791,
    *,
    store: EvidenceTimelineStore,
) -> V32Server:
    if (
        not isinstance(port, int)
        or isinstance(port, bool)
        or not 0 <= port <= 65_535
    ):
        raise ValueError("端口必须是 0 至 65535 的整数")
    return V32Server(("127.0.0.1", port), store=store)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v32：已审真实表达时间线工作台"
    )
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--evidence-directory", type=Path)
    args = parser.parse_args()
    try:
        store = EvidenceTimelineStore(
            archive_path=args.database,
            evidence_directory=args.evidence_directory,
        )
        server = make_server(args.port, store=store)
    except Exception as error:
        print(
            "关系试衣间 v32 未启动："
            f"{getattr(error, 'code', 'WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v32 已审真实表达工作台已启动：{base}")
    print(
        "仅绑定 127.0.0.1；只读重放 13 条真实已审气泡与 27 个位置；"
        "外部模型调用 0。"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
