"""Loopback-only v63 presentation server over the unchanged v62 archives."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v62.review_server import ReviewServer as V62ReviewServer  # noqa: E402
from v62.review_store import ReviewStore  # noqa: E402
from v63.workbench_runtime_v63 import WorkbenchRuntimeV63  # noqa: E402


WEB_ROOT = HERE / "web"
V62_WEB_ROOT = RELATIONSHIP / "v62" / "web"


class ReviewServer(V62ReviewServer):
    """Serve v63 HTML and JS while inheriting frozen review endpoints."""

    def __init__(
        self,
        address: tuple[str, int],
        *,
        runtime: Any,
        review_store: ReviewStore,
    ) -> None:
        super().__init__(
            address,
            runtime=runtime,
            review_store=review_store,
        )
        self.static_overrides = {
            "index.html": WEB_ROOT / "index.html",
            "styles.css": V62_WEB_ROOT / "styles.css",
            "app.js": WEB_ROOT / "app.js",
        }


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
        description="关系试衣间 v63：完整结果条款与本机人工审阅"
    )
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--review-db", type=Path)
    args = parser.parse_args()
    try:
        runtime = WorkbenchRuntimeV63(args.database)
        store = ReviewStore(args.review_db)
        server = make_server(
            args.port,
            runtime=runtime,
            review_store=store,
        )
    except Exception as error:
        print(
            "关系试衣间 v63 未启动："
            f"{getattr(error, 'code', 'REVIEW_WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v63 人工审阅工作台已启动：{base}")
    print(
        "仅绑定 127.0.0.1；结果卡展示具体动作与公开条件原文，"
        "人工审阅仍写独立本机库，不修改模拟归档。"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


__all__ = ["ReviewServer", "make_server", "main"]
