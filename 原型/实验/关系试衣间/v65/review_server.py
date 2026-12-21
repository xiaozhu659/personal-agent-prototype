"""Loopback-only v65 review server preserving the v63 presentation layer."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v62.review_store import ReviewStore  # noqa: E402
from v63.review_server import ReviewServer as V63ReviewServer  # noqa: E402
from v65.workbench_runtime_v65 import WorkbenchRuntimeV65  # noqa: E402


class ReviewServer(V63ReviewServer):
    """Inherit all v63 static assets, guards, and review endpoints."""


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
        description="关系试衣间 v65：必要公开条件案例与只读审阅"
    )
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--review-db", type=Path)
    args = parser.parse_args()
    try:
        runtime = WorkbenchRuntimeV65(args.database)
        store = ReviewStore(args.review_db)
        server = make_server(
            args.port,
            runtime=runtime,
            review_store=store,
        )
    except Exception as error:
        print(
            "关系试衣间 v65 未启动："
            f"{getattr(error, 'code', 'REVIEW_WORKBENCH_LOAD_FAILED')}"
        )
        raise SystemExit(2) from None
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v65 人工审阅工作台已启动：{base}")
    print("仅绑定 127.0.0.1；只读归档，人工审阅写入独立本机库。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


__all__ = ["ReviewServer", "make_server", "main"]
