"""Demonstrate the durable local protocol backend without network calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from development_fixture import (
    EVENT_ID,
    FIXTURE_KEY,
    LU,
    ROOM_ID,
    XU,
    build_durable_room,
)
from durable_backend import DurableRelationshipBackend


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_scripted_demo(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    database = output_dir / "demo-v7.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        target = Path(str(database) + suffix)
        if target.exists():
            target.unlink()
    fixtures = {FIXTURE_KEY: build_durable_room}
    backend = DurableRelationshipBackend(database, fixtures)
    provisioned = backend.create_room(ROOM_ID, FIXTURE_KEY)
    credentials = {item.actor_id: item for item in provisioned.capabilities}
    command_results: list[dict[str, object]] = []
    revision = provisioned.revision

    def execute(actor_id: str, action: str, payload: dict[str, object] | None = None):
        nonlocal backend, revision
        result = backend.execute(
            credentials[actor_id],
            command_id=f"demo-r{revision + 1:03d}-{actor_id}-{action}",
            expected_revision=revision,
            action=action,
            payload=payload or {},
        )
        command_results.append(
            {
                "actor_id": actor_id,
                "action": action,
                "revision": result.revision,
                "lifecycle_state": result.lifecycle_state,
                "event_hash": result.event_hash,
                "state_digest": result.state_digest,
            }
        )
        revision = result.revision
        return result

    execute(XU, "lifecycle.activate")
    execute(LU, "lifecycle.activate")

    # Reopen the database-backed backend to verify that persisted credentials
    # and room state continue across a fresh service instance.
    backend = DurableRelationshipBackend(database, fixtures)
    fixed_revision = backend.view(credentials[XU])["revision"]
    if fixed_revision != revision:
        raise AssertionError("重启后的版本与已提交版本不一致")

    execute(XU, "initiative.decide", {"initiative_id": "initiative-001", "decision": "accept"})
    execute(LU, "initiative.decide", {"initiative_id": "initiative-001", "decision": "accept"})
    execute(XU, "event.run", {"event_id": EVENT_ID})
    execute(XU, "negotiation.run", {"event_id": EVENT_ID, "max_turns": 8})
    execute(XU, "rules.propose", {"event_id": EVENT_ID})
    execute(XU, "rule.approve", {"rule_id": "rule-001", "note": "仅确认离线模拟"} )
    execute(LU, "rule.approve", {"rule_id": "rule-001", "note": "仅确认离线模拟"} )
    execute(LU, "reenact", {"event_id": EVENT_ID})
    execute(XU, "lifecycle.complete")
    execute(LU, "lifecycle.complete")
    execute(XU, "lifecycle.archive")

    final_view = backend.view(credentials[LU])
    history = backend.history(credentials[LU])
    integrity = backend.verify_integrity(ROOM_ID)
    initial_snapshot = backend.snapshot_at(credentials[XU], 0)
    confirmed_snapshot = backend.snapshot_at(credentials[XU], 9)

    demo = {
        "schema": "relationship-fitting-room-v7-durable-demo",
        "synthetic_only": True,
        "external_model_calls": 0,
        "database_file": database.name,
        "credentials_persisted_as_plaintext": False,
        "fixture_key": FIXTURE_KEY,
        "participants": list(provisioned.participants),
        "commands": command_results,
        "final_protocol": final_view["protocol"],
        "final_revision": final_view["revision"],
        "final_room": final_view["room"],
    }
    durable_history = {
        "schema": "relationship-fitting-room-v7-history",
        "room_id": ROOM_ID,
        "events": history,
        "history_count": len(history),
        "integrity": {
            "ok": integrity.ok,
            "checked_revisions": integrity.checked_revisions,
            "checked_events": integrity.checked_events,
            "failures": list(integrity.failures),
        },
    }
    replay_report = {
        "schema": "relationship-fitting-room-v7-version-replay",
        "room_id": ROOM_ID,
        "reopened_service": True,
        "revision_0": initial_snapshot,
        "revision_9_confirmed_rule": confirmed_snapshot,
    }
    _write_json(output_dir / "durable-demo-v7.json", demo)
    _write_json(output_dir / "durable-history-v7.json", durable_history)
    _write_json(output_dir / "durability-report-v7.json", replay_report)
    return demo, durable_history, replay_report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="关系试衣间 v7 可持久化本机协议后端演示"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "artifacts",
    )
    args = parser.parse_args()
    demo, history, _ = run_scripted_demo(args.output_dir)
    print(f"SQLite 数据库：{args.output_dir / demo['database_file']}")
    print(f"持久化事件：{history['history_count']} 个，完整性校验 {history['integrity']['ok']}")
    print(
        f"汇总：生命周期 {demo['final_protocol']['lifecycle_state']}，"
        f"版本 r{demo['final_revision']}，确认规则 "
        f"{len(demo['final_room']['rules'])} 条，外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
