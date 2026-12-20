"""Generate the deterministic v30 nested-branch demo summary offline."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile

import runtime
from timeline_store import TimelineStore


HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "artifacts" / "demo-summary-v30.json"
FIXED_ROOT_ID = "run-0000000030"
FIXED_FIRST_BRANCH_ID = "branch-0000000001"
FIXED_NESTED_BRANCH_ID = "branch-8000000001"
LOW_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.05, "generosity": 0.05},
    }
]
HIGH_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.85, "generosity": 0.85},
    }
]
PROHIBITED_BUBBLE_META = ("现实承诺", "这次模拟里的安排")


def _summary(bundle: dict) -> dict:
    return runtime.summarize_presented_run(bundle["presented_run"])


def main() -> None:
    root = runtime.run_offline_timeline(
        FIXED_ROOT_ID,
        {"proactive_scenario": "discussion-delay-40", "seed": 1},
    )
    first = runtime.branch_offline_timeline(
        runtime.restore_source_artifact(root),
        run_id=FIXED_FIRST_BRANCH_ID,
        from_node="N01",
        changes=LOW_COOPERATION,
    )
    nested = runtime.branch_offline_timeline(
        runtime.restore_source_artifact(first),
        run_id=FIXED_NESTED_BRANCH_ID,
        from_node="N06",
        changes=HIGH_COOPERATION,
    )
    root_summary = _summary(root)
    first_summary = _summary(first)
    nested_summary = _summary(nested)

    nested_entries = nested["presented_run"]["natural_timeline_entries"]
    a019 = next(item for item in nested_entries if item["action_id"] == "A-019")
    bubble_texts = [
        item["bubble_text"]
        for item in nested_entries
        if item.get("bubble_text")
    ]

    with tempfile.TemporaryDirectory(prefix="dormagent-v30-demo-") as temporary:
        path = Path(temporary) / "demo.sqlite3"
        store = TimelineStore(path)
        saved_root = store.start()
        saved_root_before = deepcopy(saved_root)
        saved_first = store.branch(
            saved_root["run_id"],
            from_node="N01",
            changes=LOW_COOPERATION,
        )
        saved_first_before = deepcopy(saved_first)
        saved_nested = store.branch(
            saved_first["run_id"],
            from_node="N06",
            changes=HIGH_COOPERATION,
        )
        reopened = TimelineStore(path)
        recovered_root = reopened.get(saved_root["run_id"])
        recovered_first = reopened.get(saved_first["run_id"])
        recovered_nested = reopened.get(saved_nested["run_id"])
        events_before_read = len(reopened.audit_events())
        reopened.get(saved_root["run_id"])
        reopened.get(saved_first["run_id"])
        reopened.get(saved_nested["run_id"])
        events_after_read = len(reopened.audit_events())
        integrity = reopened.verify_integrity()
        persistence = {
            "sqlite_file_created": path.is_file(),
            "root_survived_restart_unchanged": recovered_root == saved_root_before,
            "first_branch_survived_restart_unchanged": (
                recovered_first == saved_first_before
            ),
            "nested_branch_survived_restart_unchanged": (
                recovered_nested == saved_nested
            ),
            "source_root_unchanged_after_two_level_branch": (
                recovered_root == saved_root_before
            ),
            "source_first_branch_unchanged_after_nested_branch": (
                recovered_first == saved_first_before
            ),
            "read_only_replay_did_not_append": (
                events_before_read == events_after_read == 3
            ),
            "saved_runs": reopened.summary()["saved_runs"],
            "saved_root_runs": reopened.summary()["saved_root_runs"],
            "saved_branches": reopened.summary()["saved_branches"],
            "checked_runs": integrity["checked_runs"],
            "checked_events": integrity["checked_events"],
            "integrity_schema": integrity["schema"],
            "integrity_ok": integrity["ok"],
        }

    artifact = {
        "schema": "relationship-fitting-room-v30-demo-summary-v1",
        "synthetic_only": True,
        "external_model_calls": 0,
        "real_profile_or_key_access": False,
        "semantic_quality_established": False,
        "offline_atom_echo_presentation_fixture": True,
        "fixed_runs": {
            "root": root_summary,
            "first_branch": first_summary,
            "nested_branch": nested_summary,
        },
        "nested_branch_presentation": {
            "parent_run_id": nested["presented_run"]["parent"]["run_id"],
            "branch_from_node_id": nested["presented_run"]["parent"][
                "branch_from_node_id"
            ],
            "a019_bubble_text": a019["bubble_text"],
            "a019_labels": [label["text"] for label in a019["labels"]],
            "bubble_count": len(bubble_texts),
            "bubbles_without_host_boundary_meta": all(
                token not in text
                for text in bubble_texts
                for token in PROHIBITED_BUBBLE_META
            ),
            "complete_time_labels": all(
                entry["time_label"].strip() for entry in nested_entries
            ),
        },
        "persistence_rehearsal": persistence,
    }
    if not all(
        (
            root_summary["actions"] == 20,
            first_summary["actions"] == 24,
            nested_summary["actions"] == 24,
            nested_summary["nodes"] == 14,
            nested_summary["bubbles"] == 11,
            nested_summary["host_records"] == 13,
            nested_summary["open_items"] == 2,
            nested_summary["simulated_arrangements"] == 2,
            a019["bubble_text"]
            == "可以，试行：工作日晚九点后线上活动默认戴耳机，确需外放先说明。",
            artifact["nested_branch_presentation"][
                "bubbles_without_host_boundary_meta"
            ],
            artifact["nested_branch_presentation"]["complete_time_labels"],
            persistence["sqlite_file_created"],
            persistence["root_survived_restart_unchanged"],
            persistence["first_branch_survived_restart_unchanged"],
            persistence["nested_branch_survived_restart_unchanged"],
            persistence["source_root_unchanged_after_two_level_branch"],
            persistence["source_first_branch_unchanged_after_nested_branch"],
            persistence["read_only_replay_did_not_append"],
            persistence["integrity_ok"],
        )
    ):
        raise RuntimeError("v30 demo invariants failed")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(OUTPUT)


if __name__ == "__main__":
    main()
