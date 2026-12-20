"""Run the controlled v8 loopback API without an external model."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
for path in (HERE, V7_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from development_fixture import FIXTURE_KEY, build_durable_room  # noqa: E402
from durable_backend import DurableRelationshipBackend  # noqa: E402
from local_api import ApiSettings, make_server  # noqa: E402


ENV_NAME = "DORMAGENT_V8_PROVISIONING_TOKEN"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v8 受控本机 HTTP API"
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=HERE / "artifacts" / "api-v8.sqlite3",
    )
    parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args()
    provisioning_token = os.environ.get(ENV_NAME, "")
    if len(provisioning_token) < 32:
        parser.error(f"请先通过环境变量 {ENV_NAME} 设置至少 32 个字符的配置方凭据")

    backend = DurableRelationshipBackend(
        args.database,
        {FIXTURE_KEY: build_durable_room},
    )
    server = make_server(
        backend,
        provisioning_token,
        settings=ApiSettings(port=args.port),
    )
    base = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"关系试衣间 v8 本机 API 已启动：{base}/v1/health")
    print("仅绑定 127.0.0.1；配置方凭据只从环境变量读取，不会写入数据库。")
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
