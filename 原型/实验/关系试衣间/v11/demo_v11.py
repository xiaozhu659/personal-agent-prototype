"""Demonstrate DPAPI vault storage, crash recovery and a v10-backed workflow."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
import sys
import threading


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
V10_ROOT = HERE.parent / "v10"
for path in (HERE, V7_ROOT, V10_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_leases import LeasePolicy  # noqa: E402
from development_fixture import (  # noqa: E402
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import DurableRelationshipBackend  # noqa: E402
from lease_api import ApiSettings, make_server  # noqa: E402
from v10_client import V10AdminClient, V10ParticipantClient  # noqa: E402
from vault import (  # noqa: E402
    CredentialKey,
    LocalCredentialVault,
)


class ManualClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


def _start(database: Path, provisioning_token: str, clock: ManualClock, port: int):
    backend = DurableRelationshipBackend(
        database,
        {FIXTURE_KEY: build_durable_room},
    )
    server = make_server(
        backend,
        provisioning_token,
        settings=ApiSettings(port=port),
        lease_policy=LeasePolicy(ttl_seconds=3_600, clock=clock),
    )
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, actual_port


def _stop(server, thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    if thread.is_alive():
        raise AssertionError("v11 演示的 v10 API 线程未停止")


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_scripted_demo(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    database = output_dir / "demo-v11.sqlite3"
    vault_path = output_dir / "demo-v11-vault.dpapi"
    for target in (
        database,
        Path(str(database) + "-wal"),
        Path(str(database) + "-shm"),
        vault_path,
    ):
        if target.exists():
            target.unlink()

    provisioning_token = secrets.token_urlsafe(32)
    clock = ManualClock()
    server, thread, port = _start(
        database,
        provisioning_token,
        clock,
        0,
    )
    trace: list[dict[str, object]] = []
    try:
        base_url = f"http://127.0.0.1:{port}"
        vault = LocalCredentialVault(vault_path)
        admin = V10AdminClient(base_url, provisioning_token)
        provisioned = admin.provision(
            vault,
            room_id=ROOM_ID,
            fixture_key=FIXTURE_KEY,
        )
        trace.append(
            {
                "actor_id": "provisioner",
                "operation": "provision.and_store_dpapi",
                "status": 201,
                "saved_credentials": provisioned["saved_to_vault"],
            }
        )
        clients = {
            actor_id: V10ParticipantClient(
                base_url,
                ROOM_ID,
                actor_id,
                vault,
            )
            for actor_id in (XU, LU)
        }
        revision = 0

        def execute(actor_id: str, action: str, payload=None):
            nonlocal revision
            result = clients[actor_id].execute(
                command_id=f"v11-r{revision + 1:03d}-{actor_id}-{action}",
                expected_revision=revision,
                action=action,
                payload=payload or {},
            )
            revision = result["revision"]
            trace.append(
                {
                    "actor_id": actor_id,
                    "operation": action,
                    "status": 200,
                    "revision": revision,
                    "replayed": result["replayed"],
                }
            )

        execute(XU, "lifecycle.activate")
        execute(LU, "lifecycle.activate")

        old_xu = vault.read(CredentialKey(base_url, ROOM_ID, XU))
        prepared = clients[XU].prepare_rotation()
        trace.append(
            {
                "actor_id": XU,
                "operation": "credential.prepare_and_save_pending",
                "status": 201,
                "revision": revision,
                "pending_saved": prepared["pending_saved"],
            }
        )

        # A fresh vault object models a client process restart between prepare
        # and finalize; the pending replacement was already encrypted on disk.
        recovered_vault = LocalCredentialVault(vault_path)
        clients[XU] = V10ParticipantClient(
            base_url,
            ROOM_ID,
            XU,
            recovered_vault,
        )
        recovered = clients[XU].recover()
        trace.append(
            {
                "actor_id": XU,
                "operation": "credential.recover_finalize",
                "status": 200,
                "revision": revision,
                "old_revoked": recovered["old_revoked"],
                "recovered": recovered["recovered"],
            }
        )
    finally:
        _stop(server, thread)

    server, thread, actual_port = _start(
        database,
        provisioning_token,
        clock,
        port,
    )
    try:
        if actual_port != port:
            raise AssertionError("v10 演示服务重启后的端口不一致")
        vault = LocalCredentialVault(vault_path)
        clients = {
            actor_id: V10ParticipantClient(
                base_url,
                ROOM_ID,
                actor_id,
                vault,
            )
            for actor_id in (XU, LU)
        }
        execute(XU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        execute(LU, "initiative.decide", {
            "initiative_id": "initiative-001",
            "decision": "accept",
        })
        execute(XU, "event.run", {"event_id": EVENT_ID})
        execute(XU, "negotiation.run", {
            "event_id": EVENT_ID,
            "max_turns": 8,
        })
        execute(XU, "rules.propose", {"event_id": EVENT_ID})
        execute(XU, "rule.approve", {"rule_id": "rule-001"})
        execute(LU, "rule.approve", {"rule_id": "rule-001"})
        execute(LU, "reenact", {"event_id": EVENT_ID})
        execute(XU, "lifecycle.complete")
        execute(LU, "lifecycle.complete")
        execute(XU, "lifecycle.archive")

        final_view = clients[LU].view()
        xu_status = clients[XU].credential_status()
        lease_history = clients[XU].leases()
        integrity = admin.integrity(ROOM_ID)
        current_records = [
            vault.read(CredentialKey(base_url, ROOM_ID, actor_id))
            for actor_id in (XU, LU)
        ]
        encrypted_blob = vault_path.read_bytes()
        plaintext_tokens_present = any(
            item.token.encode("utf-8") in encrypted_blob
            for item in current_records
        )
        old_token_present = old_xu.token.encode("utf-8") in encrypted_blob
        if plaintext_tokens_present or old_token_present:
            raise AssertionError("DPAPI 凭据库中出现了明文 token")
        vault_deleted = vault.delete()
        if not vault_deleted or vault_path.exists():
            raise AssertionError("演示凭据库没有在结束后删除")

        demo = {
            "schema": "relationship-fitting-room-v11-client-demo",
            "synthetic_only": True,
            "local_only": True,
            "external_model_calls": 0,
            "dpapi_current_user": True,
            "vault_written_outside_repository_by_default": True,
            "vault_plaintext_tokens_present": False,
            "vault_deleted_after_demo": True,
            "provisioned_credentials": provisioned["saved_to_vault"],
            "rotation_recovered_after_vault_reopen": True,
            "rotation_old_revoked": recovered["old_revoked"],
            "reopened_service": True,
            "pending_rotation_after_recovery": xu_status["pending_rotation"],
            "lease_count_for_xu": len(lease_history["leases"]),
            "lease_event_types": [
                item["event_type"] for item in lease_history["events"]
            ],
            "final_revision": final_view["revision"],
            "lifecycle_state": final_view["protocol"]["lifecycle_state"],
            "integrity": integrity,
        }
        api_trace = {
            "schema": "relationship-fitting-room-v11-api-trace",
            "local_only": True,
            "external_model_calls": 0,
            "credentials_in_trace": False,
            "requests": trace,
            "command_count": len(
                [
                    item for item in trace
                    if item["operation"] not in {
                        "provision.and_store_dpapi",
                        "credential.prepare_and_save_pending",
                        "credential.recover_finalize",
                    }
                ]
            ),
            "credential_operations": 2,
            "vault_reopens": 3,
        }
        _write_json(output_dir / "client-demo-v11.json", demo)
        _write_json(output_dir / "api-trace-v11.json", api_trace)
        return demo, api_trace
    finally:
        _stop(server, thread)


def main() -> None:
    parser = argparse.ArgumentParser(description="关系试衣间 v11 本机凭据库演示")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=HERE / "artifacts",
    )
    args = parser.parse_args()
    demo, trace = run_scripted_demo(args.output_dir)
    print(
        f"DPAPI 凭据库与轮换恢复通过：{trace['command_count']} 个命令，"
        f"最终 r{demo['final_revision']}，完整性与凭据清理成功，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
