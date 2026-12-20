"""Exhaustive default-root two-level branch presentation probe for v30.

This is a development audit, not part of the short unit-test suite. It runs
all 44 first-level root/preset combinations and every second-level node/preset
combination beneath them using only offline fixture ports.
"""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

import runtime


HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "artifacts" / "nested-branch-probe-v1.json"
PRESETS = {
    "tang_high_cooperation": [
        {
            "actor_id": "synthetic-tang",
            "traits": {"fairness": 0.85, "generosity": 0.85},
        }
    ],
    "tang_low_cooperation": [
        {
            "actor_id": "synthetic-tang",
            "traits": {"fairness": 0.05, "generosity": 0.05},
        }
    ],
    "tang_high_structure": [
        {
            "actor_id": "synthetic-tang",
            "traits": {"order": 0.95, "planning": 0.95},
        }
    ],
    "shen_low_initiative": [
        {
            "actor_id": "synthetic-shen",
            "traits": {"quiet_sensitivity": 0.12, "initiative": 0.1},
        }
    ],
}


def failure(
    stage: str,
    node: str,
    preset: str,
    error: Exception,
    *,
    parent: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "stage": stage,
        "node": node,
        "preset": preset,
        "error_type": type(error).__name__,
        "code": getattr(error, "code", None),
        "message": str(error),
    }
    if parent is not None:
        item["parent_preset"] = parent
    return item


def main() -> None:
    started = time.monotonic()
    root = runtime.run_offline_timeline(
        "run-0000000030",
        {"proactive_scenario": "discussion-delay-40", "seed": 1},
    )
    failures: list[dict[str, Any]] = []
    first_attempts = 0
    first_presented = 0
    nested_attempts = 0
    nested_presented = 0
    nested_action_counts: list[int] = []
    nested_bubble_counts: list[int] = []

    for node in root["presented_run"]["nodes"][:-1]:
        for preset_name, changes in PRESETS.items():
            first_attempts += 1
            try:
                first = runtime.branch_offline_timeline(
                    runtime.restore_source_artifact(root),
                    run_id=f"branch-{first_attempts:010x}",
                    from_node=node["id"],
                    changes=changes,
                )
                runtime.summarize_presented_run(first["presented_run"])
                first_presented += 1
            except Exception as error:
                failures.append(
                    failure("first_present", node["id"], preset_name, error)
                )
                continue
            for second_node in first["presented_run"]["nodes"][:-1]:
                for second_preset, second_changes in PRESETS.items():
                    nested_attempts += 1
                    try:
                        second = runtime.branch_offline_timeline(
                            runtime.restore_source_artifact(first),
                            run_id=f"branch-{0x80000000 + nested_attempts:010x}",
                            from_node=second_node["id"],
                            changes=second_changes,
                        )
                        summary = runtime.summarize_presented_run(
                            second["presented_run"]
                        )
                        nested_presented += 1
                        nested_action_counts.append(summary["actions"])
                        nested_bubble_counts.append(summary["bubbles"])
                    except Exception as error:
                        failures.append(
                            failure(
                                "second_present",
                                second_node["id"],
                                second_preset,
                                error,
                                parent=preset_name,
                            )
                        )

    artifact = {
        "schema": "relationship-fitting-room-v30-nested-branch-probe-v1",
        "scope": {
            "proactive_scenario": "discussion-delay-40",
            "seed": 1,
            "root_run_id": "run-0000000030",
            "root_nodes_before_last": len(root["presented_run"]["nodes"]) - 1,
            "ui_branch_presets": list(PRESETS),
        },
        "synthetic_only": True,
        "external_model_calls": 0,
        "ordinary_v28_and_v29_files_modified": False,
        "first_level": {
            "attempted": first_attempts,
            "presented": first_presented,
        },
        "second_level": {
            "attempted": nested_attempts,
            "presented": nested_presented,
            "action_count_min": min(nested_action_counts) if nested_action_counts else None,
            "action_count_max": max(nested_action_counts) if nested_action_counts else None,
            "bubble_count_min": min(nested_bubble_counts) if nested_bubble_counts else None,
            "bubble_count_max": max(nested_bubble_counts) if nested_bubble_counts else None,
        },
        "failures": failures,
        "ok": (
            first_attempts == 44
            and first_presented == 44
            and nested_attempts > 0
            and nested_presented == nested_attempts
            and not failures
        ),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "ok": artifact["ok"],
                "first": artifact["first_level"],
                "second": artifact["second_level"],
                "failures": len(failures),
                "seconds": round(time.monotonic() - started, 1),
            },
            ensure_ascii=False,
        )
    )
    if not artifact["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
