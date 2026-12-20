"""Run the v12 persistent adapter workflow and save sanitized artifacts."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import tempfile


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
V10_ROOT = HERE.parent / "v10"
V11_ROOT = HERE.parent / "v11"
for path in (HERE, V7_ROOT, V10_ROOT, V11_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from server import V12Runtime  # noqa: E402
from session_adapter import ACTORS  # noqa: E402
from v10_client import V10AdminClient  # noqa: E402


XU, LU = ACTORS
ROOM_ID = "demo-relationship-v12"


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_demo(output_dir: Path) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    database = output_dir / "demo-v12.sqlite3"
    for target in (
        database,
        Path(str(database) + "-wal"),
        Path(str(database) + "-shm"),
    ):
        target.unlink(missing_ok=True)
    token = secrets.token_urlsafe(32)
    trace: list[dict[str, object]] = []

    with tempfile.TemporaryDirectory(prefix="dormagent-v12-") as temp:
        vault_path = Path(temp) / "demo-v12.dpapi"
        runtime = V12Runtime(
            database=database,
            vault_path=vault_path,
            provisioning_token=token,
            room_id=ROOM_ID,
        )
        api_port = runtime.api_port
        try:
            session = runtime.session
            initial = session.view(XU)
            trace.append(
                {
                    "operation": "state.view",
                    "actor": XU,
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
                        "stage": view["stage"]["id"],
                        "revision": view["revision"],
                    }
                )
                return view

            after_xu = perform(XU, "decide_initiative", {"decision": "accept"})
            after_lu = perform(
                LU,
                "decide_initiative",
                {"decision": "accept", "note": "同意只在合成环境里演练"},
            )
            event_id = after_lu["events"][0]["event_id"]
            perform(XU, "run_event", {"event_id": event_id})
            perform(XU, "run_negotiation", {"event_id": event_id})
            proposed = perform(XU, "propose_rules")
            rule_id = proposed["rules"][0]["rule_id"]
            perform(XU, "approve_rule", {"rule_id": rule_id, "note": "许确认"})
            perform(LU, "approve_rule", {"rule_id": rule_id, "note": "陆确认"})
            final = perform(LU, "re_enact", {"event_id": event_id})
            integrity = runtime.admin.integrity(ROOM_ID)
            final_revision = final["revision"]
        finally:
            runtime.close()

        restarted = V12Runtime(
            database=database,
            vault_path=vault_path,
            provisioning_token=token,
            room_id=ROOM_ID,
            api_port=api_port,
        )
        try:
            resumed = restarted.session.view(LU)
            trace.append(
                {
                    "operation": "service.restart_and_state.view",
                    "actor": LU,
                    "stage": resumed["stage"]["id"],
                    "revision": resumed["revision"],
                }
            )
            resumed_integrity = V10AdminClient(
                restarted.api_base_url,
                token,
            ).integrity(ROOM_ID)
        finally:
            restarted.close()

    result = {
        "schema": "relationship-fitting-room-v12-adapter-demo",
        "room_id": ROOM_ID,
        "fixture_key": "v6-common-power-strip-offline",
        "participants": [XU, LU],
        "initial_stage": initial["stage"]["id"],
        "after_xu_accept_stage": after_xu["stage"]["id"],
        "after_lu_accept_stage": after_lu["stage"]["id"],
        "final_stage": final["stage"]["id"],
        "resumed_stage": resumed["stage"]["id"],
        "final_revision": final_revision,
        "resumed_revision": resumed["revision"],
        "final_rule_status": final["rules"][0]["status"],
        "manual_confirmed_rules": len(final["manual"]["confirmed_rules"]),
        "messages": len(final["messages"]),
        "trajectories": len(final["trajectories"]),
        "integrity_after_flow": integrity,
        "integrity_after_restart": resumed_integrity,
        "credential_vault_removed_with_tempdir": True,
        "external_model_calls": 0,
    }
    _write_json(output_dir / "demo-v12.json", result)
    _write_json(output_dir / "api-trace-v12.json", trace)
    return result


def main() -> None:
    result = run_demo(HERE / "artifacts")
    print(
        f"v12 演示完成：{result['final_stage']}，"
        f"r{result['final_revision']}，"
        f"完整性 {result['integrity_after_restart']['ok']}，外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
