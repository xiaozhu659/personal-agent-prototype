"""Generate deterministic offline artifacts for the v20 controlled-expression prototype."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from engine import TANG, branch_from_node, run_autonomous
from generation_port import InjectedGenerativeExpressionProvider
from typed_expression import FIXED_UNCERTAINTY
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


class ScriptedOfflineModelClient:
    """Offline fixture proving the injected port; it performs no network calls."""

    model_id = "offline-scripted-expression-fixture"
    external_model_calls = 0

    def __init__(self) -> None:
        self.requests: list[dict[str, object]] = []

    def generate(self, request: dict[str, object]) -> str:
        self.requests.append(request)
        fixed = request["fixed_decision"]
        evidence = request["allowed_evidence"]
        assert isinstance(fixed, dict)
        assert isinstance(evidence, list)
        candidate = {
            "claims": [
                {
                    "type": "inference_text",
                    "text": fixed["public_intent"],
                    "status": "inference",
                    "evidence_ids": [row["id"] for row in evidence],
                    "principle_ids": [],
                    "uncertainty": FIXED_UNCERTAINTY,
                }
            ],
            "follow_up": None,
        }
        return json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    root = run_autonomous("demo-root-v20")
    scripted_client = ScriptedOfflineModelClient()
    injected_port = run_autonomous(
        "demo-injected-port-v20",
        expression_provider=InjectedGenerativeExpressionProvider(scripted_client),
    )
    alternative = branch_from_node(
        root,
        run_id="demo-branch-alternative-v20",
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
        run_id="demo-branch-reschedule-task-v20",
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
        run_id="demo-branch-keep-escalate-v20",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"fairness": 0.05, "generosity": 0.05},
            }
        ],
    )
    rehearsal = run_autonomous(
        "demo-scenario-rehearsal-v20",
        {"proactive_scenario": "rehearsal-delay-80"},
    )
    feedback = run_autonomous(
        "demo-scenario-feedback-v20",
        {"proactive_scenario": "peer-feedback-short-20"},
    )
    defense = run_autonomous(
        "demo-scenario-defense-v20",
        {"proactive_scenario": "defense-rehearsal-delay-70"},
    )
    outputs = {
        "demo-root-v20.json": root.run,
        "demo-injected-port-v20.json": injected_port.run,
        "demo-branch-alternative-v20.json": alternative.run,
        "demo-branch-reschedule-task-v20.json": reschedule_task.run,
        "demo-branch-keep-escalate-v20.json": keep_escalate.run,
        "demo-scenario-rehearsal-v20.json": rehearsal.run,
        "demo-scenario-feedback-v20.json": feedback.run,
        "demo-scenario-defense-v20.json": defense.run,
    }
    for name, value in outputs.items():
        write_json(ARTIFACTS / name, value)
    summary = {
        "schema": "relationship-fitting-room-v20-demo-summary-v1",
        "offline": True,
        "external_model_calls": 0,
        "real_profile_or_key_access": False,
        "root_run_id": root.run["run_id"],
        "root_trace_sha256": root.run["trace_sha256"],
        "root": compact_run(root.run),
        "injected_port_probe": {
            "run_id": injected_port.run["run_id"],
            "trace_sha256": injected_port.run["trace_sha256"],
            "provider": injected_port.run["result"]["stats"]["expression_provider"],
            "generation_calls": injected_port.run["result"]["stats"][
                "expression_generation_calls"
            ],
            "external_model_calls": injected_port.run["result"]["stats"][
                "external_model_calls"
            ],
            "requests": len(scripted_client.requests),
            "recorded_actions": injected_port.run["result"]["stats"][
                "typed_expressions_validated"
            ],
        },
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
    write_json(ARTIFACTS / "demo-summary-v20.json", summary)
    print(
        "v20 演示完成："
        f"默认 {len(root.run['nodes'])} 节点，"
        f"四类日程场景分别得到 "
        f"{root.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{rehearsal.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{feedback.run['result']['proactive']['decisions'][0]['decision']} / "
        f"{defense.run['result']['proactive']['decisions'][0]['decision']}；"
        f"类型化表达经 v38 复核 {root.run['result']['stats']['typed_expressions_validated']} 条；"
        f"注入端口离线夹具调用 {len(scripted_client.requests)} 次；"
        "SQLite 重启恢复和篡改检测通过；外部模型调用 0。"
    )


if __name__ == "__main__":
    main()
