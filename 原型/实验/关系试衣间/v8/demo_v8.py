"""Exercise the v8 loopback API through a service restart."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import secrets
import sys
import threading


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
for path in (HERE, V7_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from development_fixture import (  # noqa: E402
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import DurableRelationshipBackend  # noqa: E402
from local_api import make_server  # noqa: E402


def _start(database: Path, provisioning_token: str):
    backend = DurableRelationshipBackend(
        database,
        {FIXTURE_KEY: build_durable_room},
    )
    server = make_server(backend, provisioning_token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop(server, thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    if thread.is_alive():
        raise AssertionError("本机 API 线程未停止")


def _request(
    port: int,
    method: str,
    path: str,
    *,
    token: str | None = None,
    room_id: str | None = None,
    actor_id: str | None = None,
    body: dict[str, object] | None = None,
) -> tuple[int, dict[str, object]]:
    headers = {"Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if room_id is not None:
        headers["X-Room-Id"] = room_id
    if actor_id is not None:
        headers["X-Actor-Id"] = actor_id
    encoded = None
    if body is not None:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, body=encoded, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        return response.status, payload
    finally:
        connection.close()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_scripted_demo(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    database = output_dir / "demo-v8.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        target = Path(str(database) + suffix)
        if target.exists():
            target.unlink()

    provisioning_token = secrets.token_urlsafe(32)
    server, thread = _start(database, provisioning_token)
    trace: list[dict[str, object]] = []
    try:
        port = server.server_address[1]
        status, response = _request(
            port,
            "POST",
            "/v1/rooms",
            token=provisioning_token,
            body={"room_id": ROOM_ID, "fixture_key": FIXTURE_KEY},
        )
        if status != 201:
            raise AssertionError(f"创建房间失败：{status} {response}")
        provisioned = response["provisioned"]
        capabilities = {
            item["actor_id"]: item["token"]
            for item in provisioned["capabilities"]
        }
        trace.append(
            {
                "actor_id": "provisioner",
                "operation": "provision",
                "status": status,
                "revision": 0,
            }
        )
        revision = 0

        def execute(actor_id: str, action: str, payload=None):
            nonlocal revision
            status_code, result_body = _request(
                port,
                "POST",
                "/v1/commands",
                token=capabilities[actor_id],
                room_id=ROOM_ID,
                actor_id=actor_id,
                body={
                    "command_id": f"api-r{revision + 1:03d}-{actor_id}-{action}",
                    "expected_revision": revision,
                    "action": action,
                    "payload": payload or {},
                },
            )
            if status_code != 200:
                raise AssertionError(f"命令失败：{action} {status_code} {result_body}")
            result = result_body["result"]
            revision = result["revision"]
            trace.append(
                {
                    "actor_id": actor_id,
                    "operation": action,
                    "status": status_code,
                    "revision": revision,
                    "replayed": result["replayed"],
                }
            )

        execute(XU, "lifecycle.activate")
        execute(LU, "lifecycle.activate")
    finally:
        _stop(server, thread)

    # A fresh server and backend must continue with the same capabilities.
    server, thread = _start(database, provisioning_token)
    try:
        port = server.server_address[1]
        revision_before_restart = revision
        execute(XU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        execute(LU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        execute(XU, "event.run", {"event_id": EVENT_ID})
        execute(XU, "negotiation.run", {"event_id": EVENT_ID, "max_turns": 8})
        execute(XU, "rules.propose", {"event_id": EVENT_ID})
        execute(XU, "rule.approve", {"rule_id": "rule-001"})
        execute(LU, "rule.approve", {"rule_id": "rule-001"})
        execute(LU, "reenact", {"event_id": EVENT_ID})
        execute(XU, "lifecycle.complete")
        execute(LU, "lifecycle.complete")
        execute(XU, "lifecycle.archive")

        status, me = _request(
            port,
            "GET",
            "/v1/me",
            token=capabilities[LU],
            room_id=ROOM_ID,
            actor_id=LU,
        )
        if status != 200:
            raise AssertionError(f"最终视图读取失败：{status} {me}")
        status, history = _request(
            port,
            "GET",
            "/v1/history",
            token=capabilities[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        if status != 200:
            raise AssertionError(f"历史读取失败：{status} {history}")
        status, initial = _request(
            port,
            "GET",
            "/v1/snapshots/0",
            token=capabilities[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        status_two, confirmed = _request(
            port,
            "GET",
            "/v1/snapshots/9",
            token=capabilities[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        if status != 200 or status_two != 200:
            raise AssertionError("历史快照读取失败")
        status, integrity = _request(
            port,
            "GET",
            f"/v1/admin/rooms/{ROOM_ID}/integrity",
            token=provisioning_token,
        )
        if status != 200:
            raise AssertionError(f"完整性读取失败：{status} {integrity}")

        view = me["view"]
        events = history["events"]
        demo = {
            "schema": "relationship-fitting-room-v8-api-demo",
            "synthetic_only": True,
            "local_only": True,
            "external_model_calls": 0,
            "reopened_service": True,
            "revision_before_restart": revision_before_restart,
            "final_revision": view["revision"],
            "lifecycle_state": view["protocol"]["lifecycle_state"],
            "rule_count": len(view["room"]["rules"]),
            "rule_status": view["room"]["rules"][0]["status"],
            "persisted_commands": len(events),
            "revision_0_state": initial["snapshot"]["protocol"]["lifecycle_state"],
            "revision_9_rule_status": confirmed["snapshot"]["room"]["rules"][0][
                "status"
            ],
            "integrity": integrity["integrity"],
        }
        api_trace = {
            "schema": "relationship-fitting-room-v8-api-trace",
            "local_only": True,
            "external_model_calls": 0,
            "credentials_in_trace": False,
            "requests": trace,
            "command_count": len(trace) - 1,
        }
        _write_json(output_dir / "api-demo-v8.json", demo)
        _write_json(output_dir / "api-trace-v8.json", api_trace)
        return demo, api_trace
    finally:
        _stop(server, thread)


def main() -> None:
    parser = argparse.ArgumentParser(description="关系试衣间 v8 本机 HTTP API 演示")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=HERE / "artifacts",
    )
    args = parser.parse_args()
    demo, trace = run_scripted_demo(args.output_dir)
    print(
        f"本机 API 已通过重启恢复完成 {trace['command_count']} 个命令；"
        f"最终 r{demo['final_revision']}，完整性 {demo['integrity']['ok']}，外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
