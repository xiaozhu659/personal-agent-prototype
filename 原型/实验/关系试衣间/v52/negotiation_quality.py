"""Non-subjective convergence evidence for one v52 run.

These counters describe what happened.  They do not declare a run good or
replace the responsible person's review of action quality and wording.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping


SCHEMA = "relationship-fitting-room-v52-negotiation-quality-evidence-v1"
EXPLICIT_DECLINE_ACTIONS = {"defer", "refuse", "exit"}


def build_quality_report(
    *,
    life_report: Mapping[str, Any] | None,
    attempts: list[dict[str, Any]],
    guidance_records: list[dict[str, Any]],
    transport_mode: str,
) -> dict[str, Any]:
    counts = (
        deepcopy(dict(life_report.get("counts", {})))
        if life_report is not None
        else {}
    )
    committed_actions: list[str] = []
    if life_report is not None:
        committed_actions = [
            entry["action"]
            for entry in life_report.get("timeline", [])
            if isinstance(entry, dict)
            and entry.get("kind") == "public_decision"
            and isinstance(entry.get("action"), str)
        ]
    action_counts: dict[str, int] = {}
    for action in committed_actions:
        action_counts[action] = action_counts.get(action, 0) + 1

    delivered = [
        (index, item)
        for index, item in enumerate(attempts)
        if item.get("review_accepted") is True
        and isinstance(item.get("action"), str)
    ]
    aligned = 0
    observed_outside_guidance = 0
    for index, item in delivered:
        if index >= len(guidance_records):
            observed_outside_guidance += 1
            continue
        allowed = guidance_records[index].get("allowed_actions")
        if isinstance(allowed, list) and item["action"] in allowed:
            aligned += 1
        else:
            observed_outside_guidance += 1
    delivered_actions: dict[str, int] = {}
    for _, item in delivered:
        action = item["action"]
        delivered_actions[action] = delivered_actions.get(action, 0) + 1
    phase_counts: dict[str, int] = {}
    for item in guidance_records:
        phase = str(item.get("phase", "unknown"))
        phase_counts[phase] = phase_counts.get(phase, 0) + 1

    negotiations = int(counts.get("negotiations", 0))
    no_progress_stops = int(counts.get("no_progress_stops", 0))
    budget_stopped = int(counts.get("budget_stopped", 0))
    explicit_declines = sum(
        action_counts.get(action, 0)
        for action in EXPLICIT_DECLINE_ACTIONS
    )
    return {
        "schema": SCHEMA,
        "transport_mode": transport_mode,
        "real_model_actions_observed": (
            transport_mode == "real_network"
            and bool(attempts)
            and bool(delivered)
        ),
        "automatic_quality_verdict": "not_assessed_human_review_required",
        "termination": {
            "negotiations": negotiations,
            "no_progress_stops": no_progress_stops,
            "case_budget_exhausted": bool(budget_stopped),
            "arrangements": int(counts.get("arrangements", 0)),
            "open_items": int(counts.get("open_items", 0)),
            "pending_human": int(counts.get("pending_human", 0)),
            "explicit_exits": int(counts.get("explicit_exits", 0)),
            "explicit_decline_or_defer_or_exit_actions": explicit_declines,
            "completed_planned_period": bool(
                life_report.get("completed_planned_period", False)
            ) if life_report is not None else False,
        },
        "delivered_actions_before_host": {
            "count": len(delivered),
            "by_action": delivered_actions,
        },
        "host_committed_actions": {
            "count": len(committed_actions),
            "by_action": action_counts,
        },
        "guidance": {
            "issued": len(guidance_records),
            "by_phase": phase_counts,
            "delivered_actions_within_allowed_set": aligned,
            "delivered_actions_outside_allowed_set": observed_outside_guidance,
            "host_extra_rejections_after_model_review": (
                max(0, len(delivered) - len(committed_actions))
                if life_report is not None
                else None
            ),
            "guidance_was_serialized_into_actual_request_body": True,
        },
        "human_review_required": True,
    }


__all__ = [
    "EXPLICIT_DECLINE_ACTIONS",
    "SCHEMA",
    "build_quality_report",
]
