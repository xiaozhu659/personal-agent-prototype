"""Loopback-only HTTP surface for v67 offline counterfactual branches."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v43.local_server import V43Handler  # noqa: E402
from v67.branch_runtime import (  # noqa: E402
    BRANCH_ID,
    BranchError,
    BranchRuntime,
)


WEB_ROOT = HERE / "web"
MAX_BODY = 8_192
BRANCH_PATH = re.compile(r"^/api/branches/(V67BR-[A-F0-9]{12})$")


class BranchServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        runtime: BranchRuntime,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v67 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        self.static_overrides = {
            "index.html": WEB_ROOT / "index.html",
            "styles.css": WEB_ROOT / "styles.css",
            "app.js": WEB_ROOT / "app.js",
        }
        ThreadingHTTPServer.__init__(self, address, BranchHandler)


class BranchHandler(V43Handler):
    server: BranchServer
    server_version = "DormAgentCounterfactualBranch/67"

    def _branch_error(self, error: BranchError) -> None:
        status = 400
        if error.code in {
            "BRANCH_NOT_FOUND",
            "BRANCH_PARENT_UNAVAILABLE",
        }:
            status = 404
        elif error.code in {
            "BRANCH_PARENT_DRIFT",
            "BRANCH_EXISTS",
            "BRANCH_TAMPERED",
        }:
            status = 409
        self._error(status, error.code, str(error))

    def _read_json(self) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("application/json"):
            raise BranchError(
                "分支请求必须使用 application/json",
                code="BRANCH_JSON_REQUIRED",
            )
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise BranchError(
                "分支请求长度无效",
                code="BRANCH_BODY_INVALID",
            ) from error
        if length < 2 or length > MAX_BODY:
            raise BranchError(
                "分支请求为空或过大",
                code="BRANCH_BODY_INVALID",
            )
        try:
            payload = json.loads(
                self.rfile.read(length).decode("utf-8")
            )
        except (UnicodeDecodeError, ValueError) as error:
            raise BranchError(
                "分支请求不是有效 JSON",
                code="BRANCH_JSON_INVALID",
            ) from error
        if not isinstance(payload, dict):
            raise BranchError(
                "分支请求必须是对象",
                code="BRANCH_JSON_INVALID",
            )
        return payload

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin():
            self._error(
                403,
                "LOCAL_ORIGIN_REQUIRED",
                "只接受本机回环同源请求",
            )
            return
        if parsed.query:
            self._error(
                400,
                "QUERY_NOT_ALLOWED",
                "本接口不接受查询参数",
            )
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
            match = BRANCH_PATH.fullmatch(parsed.path)
            if match:
                record = self.server.runtime.branch(match.group(1))
                self._json(
                    200,
                    {
                        "ok": True,
                        "branch": record,
                        "real_model_output": False,
                    },
                )
                return
        except BranchError as error:
            self._branch_error(error)
            return
        except Exception:
            self._error(
                500,
                "BRANCH_STORE_FAILED",
                "本机分支库暂时无法读取",
            )
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin():
            self._error(
                403,
                "LOCAL_ORIGIN_REQUIRED",
                "只接受本机回环同源请求",
            )
            return
        if parsed.query or parsed.path != "/api/branches":
            self._error(
                405,
                "ONLY_BRANCH_CREATION_IS_WRITABLE",
                "v67 唯一写操作是从已封存检查点创建离线分支",
            )
            return
        try:
            payload = self._read_json()
            if set(payload) != {"parent_case_id", "checkpoint_id", "condition"}:
                raise BranchError(
                    "分支请求字段与固定合同不一致",
                    code="BRANCH_FIELDS_INVALID",
                )
            if payload.get("parent_case_id") != "V65LIVE-COND":
                raise BranchError(
                    "v67 只允许以 V65LIVE-COND 为父案例",
                    code="BRANCH_PARENT_BINDING_INVALID",
                )
            if payload.get("checkpoint_id") != "before:life-entry-0002":
                raise BranchError(
                    "v67 只允许从林乔提议前的已审核检查点分支",
                    code="BRANCH_CHECKPOINT_INVALID",
                )
            result = self.server.runtime.create_branch(
                payload.get("condition"),
                user_supplied=True,
            )
            self._json(200, {
                "ok": True,
                **result,
                "real_model_output": False,
                "parent_archive_changed": False,
            })
        except BranchError as error:
            self._branch_error(error)
        except Exception:
            self._error(
                500,
                "BRANCH_CREATE_FAILED",
                "离线分支没有创建，未写入不完整结果",
            )


def make_server(
    port: int = 8802,
    *,
    runtime: BranchRuntime,
) -> BranchServer:
    if (
        not isinstance(port, int)
        or isinstance(port, bool)
        or not 0 <= port <= 65_535
    ):
        raise ValueError("端口必须是 0 至 65535 的整数")
    return BranchServer(("127.0.0.1", port), runtime=runtime)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v67：离线反事实分支"
    )
    parser.add_argument("--port", type=int, default=8802)
    parser.add_argument("--parent-db", type=Path)
    parser.add_argument("--branch-db", type=Path)
    args = parser.parse_args()
    try:
        runtime = BranchRuntime(
            args.parent_db,
            args.branch_db,
        )
        server = make_server(args.port, runtime=runtime)
    except Exception as error:
        print(
            "关系试衣间 v67 未启动："
            f"{getattr(error, 'code', 'BRANCH_WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"关系试衣间 v67 反事实分支工作台：{base}")
    print("仅绑定 127.0.0.1；父归档只读，新分支使用离线假运输，不调用模型。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


__all__ = ["BranchHandler", "BranchServer", "make_server", "main"]
