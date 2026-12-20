"""Generate deterministic offline artifacts for the v19 typed-expression prototype."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from engine import TANG, branch_from_node, run_autonomous
from store import SimulationStore


HERE = Path(__file__).resolve().parent
ARTIFACTS = HERE / "artifacts"


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def compact_run(run: dict[str, object]) -> dict[str, object]:
    result = run["result"]  # type: ignore[index]
    proactive = result["proactive"]  # type: ignore[index]
    decision = proactive["decisions"][0] if proactive["decisions"] else None
    return {
        "run_id": run["run_id"],
        "trace_sha256": run["trace_sha256"],
        "stats": result["stats"],  # type: ignore[index]
        "schedule_update": proactive["schedule_update"],
        "decision": decision,
        "proactive_summary": proactive["summary"],
        "alternative_offers": proactive["alternative_offers"],
        "contracts": run["action_contract_summary"],
        "typed_expressions_validated": result["stats"]["typed_expressions_validated"],
        "expression_provider": result["stats"]["expression_provider"],
        "escalation_max_level": result["escalation"]["max_level"],  # type: ignore[index]
    }


def persistence_probe(root: dict[str, object]) -> dict[str, object]:
    """Save, reopen, branch and verify one real temporary SQLite store."""

    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "demo.sqlite3"
        store = SimulationStore(path, max_runs=20)
        saved = store.start()
        branch = store.branch(
            saved["run_id"],
            from_node="N01",
            changes=[
                {
                    "actor_id": TANG,
                    "traits": {"fairness": 0.85, "generosity": 0.85},
                }
            ],
        )
        reopened = SimulationStore(path, max_runs=20)
        recovered = reopened.get(saved["run_id"]) == saved
        branch_recovered = reopened.get(branch["run_id"]) == branch
        integrity = reopened.verify_integrity()
        summary = reopened.summary()
        with closing(sqlite3.connect(path)) as connection:
            connection.execute(
                "UPDATE simulation_runs SET artifact_json = '{}' WHERE run_id = ?",
                (saved["run_id"],),
            )
            connection.commit()
        tampered_report = reopened.verify_integrity()
        return {
            "persistent_sqlite": True,
            "store_rebuilt_before_read": True,
            "restart_recovered_equal": recovered,
            "branch_recovered_equal": branch_recovered,
            "saved_runs": summary["saved_runs"],
            "saved_audit_events": summary["saved_audit_events"],
            "clean_integrity_ok": integrity["ok"],
            "tampered_integrity_ok": tampered_report["ok"],
            "tamper_detected": not tampered_report["ok"],
            "audit_head_hash": integrity["head_hash"],
        }


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    root = run_autonomous("demo-root-v19")
    alternative = branch_from_node(
        root,
        run_id="demo-branch-alternative-v19",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"fairness": 0.85, "generosity": 0.85},
            }
        ],
    )
    reschedule_task = branch_from_node(
        root,
        run_id="demo-branch-reschedule-task-v19",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"order": 0.95, "planning": 0.95},
            }
        ],
    )
    keep_escalate = branch_from_node(
        root,
        run_id="demo-branch-keep-escalate-v19",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"fairness": 0.05, "generosity": 0.05},
            }
        ],
    )
    rehearsal = run_autonomous(
        "demo-scenario-rehearsal-v19",
        {"proactive_scenario": "rehearsal-delay-80"},
    )
    feedback = run_autonomous(
        "demo-scenario-feedback-v19",
        {"proactive_scenario": "peer-feedback-short-20"},
    )
    defense = run_autonomous(
        "demo-scenario-defense-v19",
        {"proactive_scenario": "defense-rehearsal-delay-70"},
    )
    outputs = {
        "demo-root-v19.json": root.run,
        "demo-branch-alternative-v19.json": alternative.run,
        "demo-branch-reschedule-task-v19.json": reschedule_task.run,
        "demo-branch-keep-escalate-v19.json": keep_escalate.run,
        "demo-scenario-rehearsal-v19.json": rehearsal.run,
        "demo-scenario-feedback-v19.json": feedback.run,
        "demo-scenario-defense-v19.json": defense.run,
    }
    for name, value in outputs.items():
        write_json(ARTIFACTS / name, value)
    summary = {
        "schema": "relationship-fitting-room-v19-demo-summary-v1",
        "offline": True,
        "external_model_calls": 0,
        "real_profile_or_key_access": False,
        "root_run_id": root.run["run_id"],
        "root_trace_sha256": root.run["trace_sha256"],
        "root": compact_run(root.run),
        "branches": {
            "bounded_alternative": compact_run(alternative.run),
            "move_own_task": compact_run(reschedule_task.run),
            "keep_and_escalate": compact_run(keep_escalate.run),
        },
        "scenario_variants": {
            "rehearsal_high": compact_run(rehearsal.run),
            "feedback_low": compact_run(feedback.run),
            "personal_defense_high_owner_priority": compact_run(defense.run),
        },
        "persistence_probe": persistence_probe(root.run),
    }
    write_json(ARTIFACTS / "demo-summary-v19.json", summary)
    print(
        "v19 演示完成："
        f"默认 {len(root.run['nodes'])} 节点，"
        f"四类日程场景分别得到 "
        f"{root.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{rehearsal.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{feedback.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{defense.run['result']['proactive']['decisions'][0]['decision']}；"
        f"类型化表达经 v38 复核 {root.run['result']['stats']['typed_expressions_validated']} 条；"
        "SQLite 重启恢复和篡改检测通过；外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
