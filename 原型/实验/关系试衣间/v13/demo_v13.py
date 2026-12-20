"""Demonstrate active-room recovery and lifecycle controls with synthetic data."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import tempfile


HERE = Path(__file__).resolve().parent
V12_ROOT = HERE.parent / "v12"
for path in (
    V12_ROOT,
    HERE.parent / "v11",
    HERE.parent / "v10",
    HERE.parent / "v7",
    HERE,
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from runtime import V13Runtime  # noqa: E402
from session_adapter import ACTORS  # noqa: E402
from v10_client import V10ParticipantClient  # noqa: E402


XU, LU = ACTORS
ROOM_ID = "demo-relationship-v13"


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_demo(output_dir: Path) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    database = output_dir / "demo-v13.sqlite3"
    for target in (
        database,
        Path(str(database) + "-wal"),
        Path(str(database) + "-shm"),
    ):
        target.unlink(missing_ok=True)
    token = secrets.token_urlsafe(32)
    trace: list[dict[str, object]] = []

    with tempfile.TemporaryDirectory(prefix="dormagent-v13-") as temp:
        root = Path(temp)
        vault_path = root / "demo-v13.dpapi"
        workspace_path = root / "workspace-state.json"
        runtime = V13Runtime(
            database=database,
            vault_path=vault_path,
            provisioning_token=token,
            room_id=ROOM_ID,
            workspace_state_path=workspace_path,
        )
        try:
            session = runtime.session
            initial = session.view(XU)
            trace.append(
                {
                    "operation": "state.view",
                    "actor": XU,
                    "room_id": session.current_room_id,
                    "stage": initial["stage"]["id"],
                    "revision": initial["revision"],
                }
            )

            def perform(actor: str, action: str, payload=None):
                view = session.perform(actor, action, payload or {})
                trace.append(
                    {
                        "operation": action,
                        "actor": actor,
                        "room_id": session.current_room_id,
                        "stage": view["stage"]["id"],
                        "revision": view["revision"],
                    }
                )
                return view

            perform(XU, "decide_initiative", {"decision": "accept"})
            perform(LU, "decide_initiative", {"decision": "accept"})
            paused = perform(
                XU,
                "pause_protocol",
                {"reason": "先核对合成演练中的一条边界"},
            )
            resume_one = perform(XU, "resume_protocol")
            resumed = perform(LU, "resume_protocol")
            event_id = resumed["events"][0]["event_id"]
            perform(XU, "run_event", {"event_id": event_id})
            perform(XU, "run_negotiation", {"event_id": event_id})
            proposed = perform(XU, "propose_rules")
            rule_id = proposed["rules"][0]["rule_id"]
            perform(XU, "approve_rule", {"rule_id": rule_id, "note": "许确认"})
            perform(LU, "approve_rule", {"rule_id": rule_id, "note": "陆确认"})
            perform(LU, "re_enact", {"event_id": event_id})
            completing = perform(XU, "complete_protocol")
            completed = perform(LU, "complete_protocol")
            archived = perform(LU, "archive_protocol")
            original_port = runtime.api_port
            original_integrity = runtime.admin.integrity(ROOM_ID)
        finally:
            runtime.close()

        restarted = V13Runtime(
            database=database,
            vault_path=vault_path,
            provisioning_token=token,
            workspace_state_path=workspace_path,
        )
        try:
            restored = restarted.session.view(LU)
            trace.append(
                {
                    "operation": "service.restart_and_state.view",
                    "actor": LU,
                    "room_id": restarted.session.current_room_id,
                    "stage": restored["stage"]["id"],
                    "revision": restored["revision"],
                }
            )
            reset_view = restarted.session.perform(XU, "reset")
            new_room_id = restarted.session.current_room_id
            trace.append(
                {
                    "operation": "reset",
                    "actor": XU,
                    "room_id": new_room_id,
                    "stage": reset_view["stage"]["id"],
                    "revision": reset_view["revision"],
                }
            )
        finally:
            restarted.close()

        reopened = V13Runtime(
            database=database,
            vault_path=vault_path,
            provisioning_token=token,
            workspace_state_path=workspace_path,
        )
        try:
            recovered_reset = reopened.session.view(XU)
            trace.append(
                {
                    "operation": "service.restart_after_reset_and_state.view",
                    "actor": XU,
                    "room_id": reopened.session.current_room_id,
                    "stage": recovered_reset["stage"]["id"],
                    "revision": recovered_reset["revision"],
                }
            )
            old_client = V10ParticipantClient(
                reopened.api_base_url,
                ROOM_ID,
                LU,
                reopened.vault,
            )
            old_raw = old_client.view()
            old_protocol = old_raw["protocol"]
            assert isinstance(old_protocol, dict)
            reopened_integrity = reopened.admin.integrity(ROOM_ID)
            new_integrity = reopened.admin.integrity(new_room_id)
            final_port = reopened.api_port
        finally:
            reopened.close()

    result = {
        "schema": "relationship-fitting-room-v13-recovery-demo",
        "original_room_id": ROOM_ID,
        "reset_room_id": new_room_id,
        "participants": [XU, LU],
        "initial_stage": initial["stage"]["id"],
        "paused_stage": paused["stage"]["id"],
        "after_one_resume_stage": resume_one["stage"]["id"],
        "after_two_resumes_stage": resumed["stage"]["id"],
        "after_one_completion_stage": completing["stage"]["id"],
        "completed_stage": completed["stage"]["id"],
        "archived_stage": archived["stage"]["id"],
        "restart_restored_stage": restored["stage"]["id"],
        "restart_restored_room_id": restored["room_id"],
        "reset_pointer_stage": reset_view["stage"]["id"],
        "reopened_after_reset_stage": recovered_reset["stage"]["id"],
        "reopened_after_reset_room_id": recovered_reset["room_id"],
        "historical_room_lifecycle": old_protocol["lifecycle_state"],
        "original_final_revision": archived["revision"],
        "restored_revision": restored["revision"],
        "credential_bound_port_preserved": original_port == final_port,
        "original_room_integrity": original_integrity,
        "original_room_integrity_after_reset_restart": reopened_integrity,
        "reset_room_integrity": new_integrity,
        "credential_vault_removed_with_tempdir": True,
        "external_model_calls": 0,
    }
    _write_json(output_dir / "demo-v13.json", result)
    _write_json(output_dir / "api-trace-v13.json", trace)
    return result


def main() -> None:
    result = run_demo(HERE / "artifacts")
    print(
        f"v13 演示完成：原房间 {result['archived_stage']}，"
        f"重启恢复 {result['restart_restored_stage']}，"
        f"重置后恢复 {result['reopened_after_reset_stage']}，"
        "完整性 "
        f"{result['original_room_integrity_after_reset_restart']['ok']}，"
        "外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
