"""Loopback-only v60 workbench server with local human-review writes."""

from __future__ import annotations

import argparse
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from typing import Any
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v43.local_server import V43Handler, V43Server  # noqa: E402
from v43.workbench_runtime import WorkbenchError  # noqa: E402
from v60.review_store import (  # noqa: E402
    EXPORT_SCHEMA,
    MAX_NOTE_LENGTH,
    ReviewError,
    ReviewStore,
    SCHEMA,
    normalize_review,
)
from v60.workbench_runtime_v60 import WorkbenchRuntimeV60  # noqa: E402


WEB_ROOT = HERE / "web"
MAX_REVIEW_BODY = 16_384


class ReviewServer(V43Server):
    """Reuse the v43 origin and static guards with v60 review endpoints."""

    def __init__(
        self,
        address: tuple[str, int],
        *,
        runtime: Any,
        review_store: ReviewStore,
    ) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("v60 只允许绑定 IPv4 回环地址 127.0.0.1")
        self.runtime = runtime
        self.review_store = review_store
        self.static_overrides = {
            "index.html": WEB_ROOT / "index.html",
            "styles.css": WEB_ROOT / "styles.css",
            "app.js": WEB_ROOT / "app.js",
        }
        ThreadingHTTPServer.__init__(self, address, ReviewHandler)


class ReviewHandler(V43Handler):
    server: ReviewServer
    server_version = "DormAgentHumanReview/58"

    def _review_error(self, error: ReviewError) -> None:
        status = 400
        if error.code in {
            "REVIEW_CASE_DRIFT",
            "REVIEW_ENTRY_DRIFT",
        }:
            status = 409
        self._error(status, error.code, str(error))

    def _read_json(self) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("application/json"):
            raise ReviewError(
                "REVIEW_JSON_REQUIRED",
                "审阅请求必须使用 application/json",
            )
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ReviewError(
                "REVIEW_BODY_INVALID",
                "审阅请求长度无效",
            ) from error
        if length < 2 or length > MAX_REVIEW_BODY:
            raise ReviewError(
                "REVIEW_BODY_INVALID",
                "审阅请求为空或过大",
            )
        try:
            payload = json.loads(
                self.rfile.read(length).decode("utf-8")
            )
        except (UnicodeDecodeError, ValueError) as error:
            raise ReviewError(
                "REVIEW_JSON_INVALID",
                "审阅请求不是有效 JSON",
            ) from error
        if not isinstance(payload, dict):
            raise ReviewError(
                "REVIEW_JSON_INVALID",
                "审阅请求必须是对象",
            )
        return payload

    def _download_reviews(self) -> None:
        document = self.server.review_store.export_document()
        encoded = json.dumps(
            document,
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header(
            "Content-Disposition",
            'attachment; filename="v60-human-reviews.json"',
        )
        self.send_header("Cache-Control", "no-store")
        self._headers()
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path not in {"/api/reviews", "/api/reviews/export"}:
            super().do_GET()
            return
        if not self._same_origin():
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.query:
            self._error(400, "QUERY_NOT_ALLOWED", "本接口不接受查询参数")
            return
        try:
            if parsed.path == "/api/reviews/export":
                self._download_reviews()
                return
            reviews = self.server.review_store.list()
            self._json(200, {
                "ok": True,
                "schema": SCHEMA,
                "export_schema": EXPORT_SCHEMA,
                "local_unencrypted_review_notes": True,
                "does_not_change_archive": True,
                "reviews": reviews,
                "summary": self.server.review_store.summary(reviews),
            })
        except Exception:
            self._error(
                500,
                "REVIEW_STORE_FAILED",
                "本机审阅库暂时无法读取",
            )

    def _bound_review(self, value: dict[str, Any]) -> dict[str, Any]:
        checked = normalize_review(value)
        case = self.server.runtime.case(checked["case_id"])
        if case.get("artifact_sha256") != checked["artifact_sha256"]:
            raise ReviewError(
                "REVIEW_CASE_DRIFT",
                "案例封存摘要已变化，旧审阅不能沿用到新内容",
            )
        entry = next(
            (
                item for item in case.get("timeline", [])
                if item.get("entry_id") == checked["entry_id"]
            ),
            None,
        )
        if entry is None:
            raise ReviewError(
                "REVIEW_ENTRY_NOT_FOUND",
                "当前案例中不存在这个时间线条目",
            )
        if (
            entry.get("channel") != "dialogue"
            or entry.get("source_kind") != "public_decision"
        ):
            raise ReviewError(
                "REVIEW_ENTRY_NOT_REVIEWABLE",
                "只有人物气泡对应的人工判断位置可以审阅",
            )
        if entry.get("entry_sha256") != checked["entry_sha256"]:
            raise ReviewError(
                "REVIEW_ENTRY_DRIFT",
                "条目封存摘要已变化，旧审阅不能沿用到新内容",
            )
        return checked

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        if not self._same_origin():
            self._error(403, "LOCAL_ORIGIN_REQUIRED", "只接受本机回环同源请求")
            return
        if parsed.path != "/api/reviews":
            self._error(
                405,
                "ONLY_REVIEWS_ARE_WRITABLE",
                "v60 只读模拟归档，唯一写接口是人工审阅",
            )
            return
        if parsed.query:
            self._error(405, "QUERY_NOT_ALLOWED", "审阅接口不接受查询参数")
            return
        try:
            checked = self._bound_review(self._read_json())
            saved = self.server.review_store.save(checked)
            reviews = self.server.review_store.list()
            self._json(200, {
                "ok": True,
                "review": saved,
                "reviews": reviews,
                "summary": self.server.review_store.summary(reviews),
                "archive_changed": False,
            })
        except ReviewError as error:
            self._review_error(error)
        except WorkbenchError as error:
            self._runtime_error(error)
        except Exception:
            self._error(
                500,
                "REVIEW_STORE_FAILED",
                "本机审阅库暂时无法保存",
            )


def make_server(
    port: int = 8799,
    *,
    runtime: Any,
    review_store: ReviewStore,
) -> ReviewServer:
    if (
        not isinstance(port, int)
        or isinstance(port, bool)
        or not 0 <= port <= 65_535
    ):
        raise ValueError("端口必须是 0 至 65535 的整数")
    return ReviewServer(
        ("127.0.0.1", port),
        runtime=runtime,
        review_store=review_store,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v60：只读归档与本机人工审阅"
    )
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--review-db", type=Path)
    args = parser.parse_args()
    try:
        runtime = WorkbenchRuntimeV60(args.database)
        store = ReviewStore(args.review_db)
        server = make_server(
            args.port,
            runtime=runtime,
            review_store=store,
        )
    except Exception as error:
        print(
            "关系试衣间 v60 未启动："
            f"{getattr(error, 'code', 'REVIEW_WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v60 人工审阅工作台已启动：{base}")
    print(
        "仅绑定 127.0.0.1；审阅结论与备注写入独立本机 SQLite，"
        "不修改模拟归档，不调用模型或网络。"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


__all__ = [
    "MAX_NOTE_LENGTH",
    "ReviewHandler",
    "ReviewServer",
    "make_server",
]
