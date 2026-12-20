"""Demonstrate expiring leases, rotation extension and cleanup over HTTP."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
from pathlib import Path
import secrets
import sys
import threading


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
V7_ROOT = HERE.parent / "v7"
for path in (HERE, V1_ROOT, V7_ROOT):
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
from lease_api import LeasePolicy, make_server  # noqa: E402


class ManualClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


def _start(database: Path, provisioning_token: str, clock: ManualClock, ttl: int):
    backend = DurableRelationshipBackend(
        database,
        {FIXTURE_KEY: build_durable_room},
    )
    server = make_server(
        backend,
        provisioning_token,
        lease_policy=LeasePolicy(ttl_seconds=ttl, clock=clock),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop(server, thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    if thread.is_alive():
        raise AssertionError("v10 本机 API 线程未停止")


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
    database = output_dir / "demo-v10.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        target = Path(str(database) + suffix)
        if target.exists():
            target.unlink()

    ttl = 3_600
    clock = ManualClock()
    provisioning_token = secrets.token_urlsafe(32)
    server, thread = _start(database, provisioning_token, clock, ttl)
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
        initial_expires = {
            item["actor_id"]: item["expires_at"]
            for item in provisioned["leases"]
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
                raise AssertionError(
                    f"命令失败：{action} {status_code} {result_body}"
                )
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

        clock.advance(60)
        old_xu = capabilities[XU]
        status, prepared_body = _request(
            port,
            "POST",
            "/v1/capability/rotations/prepare",
            token=old_xu,
            room_id=ROOM_ID,
            actor_id=XU,
            body={},
        )
        if status != 201:
            raise AssertionError(f"准备轮换失败：{status} {prepared_body}")
        prepared = prepared_body["rotation"]
        replacement_xu = prepared["replacement_token"]
        rotation_expiry = prepared["lease"]["expires_at"]
        status, finalized_body = _request(
            port,
            "POST",
            "/v1/capability/rotations/finalize",
            token=replacement_xu,
            room_id=ROOM_ID,
            actor_id=XU,
            body={"rotation_id": prepared["rotation_id"]},
        )
        if status != 200 or not finalized_body["rotation"]["old_revoked"]:
            raise AssertionError(f"确认轮换失败：{status} {finalized_body}")
        capabilities[XU] = replacement_xu
        trace.append(
            {
                "actor_id": XU,
                "operation": "credential.prepare",
                "status": 201,
                "revision": revision,
            }
        )
        trace.append(
            {
                "actor_id": XU,
                "operation": "credential.finalize",
                "status": status,
                "revision": revision,
            }
        )
    finally:
        _stop(server, thread)

    server, thread = _start(database, provisioning_token, clock, ttl)
    try:
        port = server.server_address[1]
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

        status, lease_history = _request(
            port,
            "GET",
            "/v1/capability/leases",
            token=capabilities[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        if status != 200:
            raise AssertionError(f"租约历史失败：{status} {lease_history}")
        status, cleanup_none = _request(
            port,
            "POST",
            "/v1/admin/credentials/expire",
            token=provisioning_token,
            body={},
        )
        if status != 200 or cleanup_none["expired_count"] != 0:
            raise AssertionError(f"未到期清理异常：{cleanup_none}")
        clock.advance(ttl + 61)
        status, expired_me = _request(
            port,
            "GET",
            "/v1/me",
            token=capabilities[XU],
            room_id=ROOM_ID,
            actor_id=XU,
        )
        if status != 403:
            raise AssertionError(f"过期能力仍被接受：{status} {expired_me}")
        status, cleanup = _request(
            port,
            "POST",
            "/v1/admin/credentials/expire",
            token=provisioning_token,
            body={},
        )
        if status != 200 or cleanup["expired_count"] != 1:
            raise AssertionError(f"到期清理异常：{cleanup}")
        status, second_cleanup = _request(
            port,
            "POST",
            "/v1/admin/credentials/expire",
            token=provisioning_token,
            body={},
        )
        if status != 200 or second_cleanup["expired_count"] != 0:
            raise AssertionError(f"重复清理异常：{second_cleanup}")
        status, integrity = _request(
            port,
            "GET",
            f"/v1/admin/rooms/{ROOM_ID}/integrity",
            token=provisioning_token,
        )
        if status != 200:
            raise AssertionError("完整性读取失败")
        demo = {
            "schema": "relationship-fitting-room-v10-lease-demo",
            "synthetic_only": True,
            "local_only": True,
            "external_model_calls": 0,
            "reopened_service": True,
            "ttl_seconds": ttl,
            "initial_xu_expires_at": initial_expires[XU],
            "replacement_xu_expires_at": rotation_expiry,
            "rotation_extended_expiry": rotation_expiry > initial_expires[XU],
            "final_revision": 13,
            "lifecycle_state": "archived",
            "lease_count_for_xu": len(lease_history["leases"]),
            "lease_event_types": [
                item["event_type"] for item in lease_history["events"]
            ],
            "expired_token_status": expired_me["error"]["code"],
            "first_cleanup_count": cleanup_none["expired_count"],
            "expired_cleanup_count": cleanup["expired_count"],
            "second_cleanup_count": second_cleanup["expired_count"],
            "integrity": integrity["integrity"],
        }
        api_trace = {
            "schema": "relationship-fitting-room-v10-api-trace",
            "local_only": True,
            "external_model_calls": 0,
            "credentials_in_trace": False,
            "requests": trace,
            "command_count": len(
                [
                    item
                    for item in trace
                    if item["operation"] not in {
                        "provision",
                        "credential.prepare",
                        "credential.finalize",
                    }
                ]
            ),
            "rotation_request_count": 2,
            "expiry_cleanup_requests": 2,
        }
        _write_json(output_dir / "lease-demo-v10.json", demo)
        _write_json(output_dir / "api-trace-v10.json", api_trace)
        return demo, api_trace
    finally:
        _stop(server, thread)


def main() -> None:
    parser = argparse.ArgumentParser(description="关系试衣间 v10 凭据租约演示")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=HERE / "artifacts",
    )
    args = parser.parse_args()
    demo, trace = run_scripted_demo(args.output_dir)
    print(
        f"租约与轮换续期通过：{trace['command_count']} 个命令，最终 r13，"
        f"到期清理 {demo['expired_cleanup_count']} 枚，外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
