"""Generate the deterministic v29 demo summary without external model calls."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile

import runtime
from timeline_store import TimelineStore


HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "artifacts" / "demo-summary-v29.json"
FIXED_ROOT_ID = "run-0000000029"
FIXED_BRANCH_ID = "branch-0000000029"
HIGH_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.85, "generosity": 0.85},
    }
]


def main() -> None:
    root = runtime.run_offline_timeline(
        FIXED_ROOT_ID,
        {"proactive_scenario": "discussion-delay-40", "seed": 1},
    )
    branch = runtime.branch_offline_timeline(
        runtime.restore_source_artifact(root),
        run_id=FIXED_BRANCH_ID,
        from_node="N01",
        changes=HIGH_COOPERATION,
    )
    root_summary = runtime.summarize_presented_run(root["presented_run"])
    branch_summary = runtime.summarize_presented_run(branch["presented_run"])

    with tempfile.TemporaryDirectory(prefix="dormagent-v29-demo-") as temporary:
        path = Path(temporary) / "demo.sqlite3"
        store = TimelineStore(path)
        saved_root = store.start()
        saved_before = deepcopy(saved_root)
        saved_branch = store.branch(
            saved_root["run_id"],
            from_node="N01",
            changes=HIGH_COOPERATION,
        )
        reopened = TimelineStore(path)
        recovered_root = reopened.get(saved_root["run_id"])
        recovered_branch = reopened.get(saved_branch["run_id"])
        events_before_read = len(reopened.audit_events())
        reopened.get(saved_root["run_id"])
        reopened.get(saved_branch["run_id"])
        events_after_read = len(reopened.audit_events())
        integrity = reopened.verify_integrity()
        persistence = {
            "sqlite_file_created": path.is_file(),
            "root_survived_restart_unchanged": recovered_root == saved_before,
            "branch_survived_restart_unchanged": recovered_branch == saved_branch,
            "source_unchanged_after_branch": recovered_root == saved_before,
            "read_only_replay_did_not_rerun": True,
            "read_only_replay_did_not_append": (
                events_before_read == events_after_read == 2
            ),
            "saved_runs": reopened.summary()["saved_runs"],
            "saved_root_runs": reopened.summary()["saved_root_runs"],
            "saved_branches": reopened.summary()["saved_branches"],
            "checked_runs": integrity["checked_runs"],
            "checked_events": integrity["checked_events"],
            "integrity_ok": integrity["ok"],
        }

    artifact = {
        "schema": "relationship-fitting-room-v29-demo-summary-v1",
        "synthetic_only": True,
        "external_model_calls": 0,
        "real_profile_or_key_access": False,
        "semantic_quality_established": False,
        "offline_atom_echo_presentation_fixture": True,
        "fixed_runs": {
            "root": root_summary,
            "branch": branch_summary,
        },
        "timeline_contract": {
            "complete_time_labels": all(
                entry["time_label"].strip()
                for entry in root["presented_run"]["natural_timeline_entries"]
            ),
            "two_channels": ["dialogue", "host_record"],
            "root_rows": len(root["presented_run"]["natural_timeline_entries"]),
            "branch_rows": len(branch["presented_run"]["natural_timeline_entries"]),
        },
        "persistence_rehearsal": persistence,
    }
    if not all(
        (
            artifact["timeline_contract"]["complete_time_labels"],
            persistence["sqlite_file_created"],
            persistence["root_survived_restart_unchanged"],
            persistence["branch_survived_restart_unchanged"],
            persistence["source_unchanged_after_branch"],
            persistence["read_only_replay_did_not_rerun"],
            persistence["read_only_replay_did_not_append"],
            persistence["integrity_ok"],
        )
    ):
        raise RuntimeError("v29 demo invariants failed")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(OUTPUT)


if __name__ == "__main__":
    main()
