"""Run the v34 multi-day synthetic life cases and write public reports."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
for _path in (str(HERE), str(V33_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from life_cases import build_life_cases  # noqa: E402
from life_engine import run_life_simulation  # noqa: E402
from contracts import canonical_sha256  # noqa: E402


ARTIFACTS = HERE / "artifacts"


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_all() -> tuple[dict[str, Any], dict[str, Any]]:
    case_reports: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    action_counts: dict[str, int] = {}

    for case in build_life_cases():
        outcome = run_life_simulation(case)
        report = outcome.to_public_dict()
        case_reports.append({
            "case_id": case.case_id,
            "title": case.title,
            "planned_days": case.planned_days,
            "participant_order": list(case.participant_order),
            "report": report,
        })
        for negotiation in report["negotiations"]:
            for decision in negotiation["decisions"]:
                action = decision["action"]
                action_counts[action] = action_counts.get(action, 0) + 1
        summaries.append({
            "case_id": case.case_id,
            "title": case.title,
            "planned_days": case.planned_days,
            "days_started": report["days_started"],
            "completed_planned_period": report["completed_planned_period"],
            "stopped_by_explicit_exit": report["stopped_by_explicit_exit"],
            "counts": report["counts"],
            "arrangement_statuses": [
                item["status"] for item in report["arrangements"]
            ],
            "final_agent_statuses": {
                item["display_name"]: item["status"]
                for item in report["final_agents"]
            },
            "report_sha256": report["report_sha256"],
        })

    development = {
        "schema": "relationship-fitting-room-v34-development-run-v1",
        "cases": case_reports,
        "external_model_calls": 0,
        "api_key_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
        "generative_model": False,
        "private_memories_omitted_from_artifact": True,
        "simulation_only": True,
    }
    development["artifact_sha256"] = canonical_sha256(development)

    summary = {
        "schema": "relationship-fitting-room-v34-demo-summary-v1",
        "case_count": len(summaries),
        "planned_day_count": sum(
            item["planned_days"] for item in summaries
        ),
        "days_started": sum(
            item["days_started"] for item in summaries
        ),
        "completed_case_count": sum(
            item["completed_planned_period"] for item in summaries
        ),
        "explicit_exit_case_count": sum(
            item["stopped_by_explicit_exit"] for item in summaries
        ),
        "timeline_entry_count": sum(
            item["counts"]["timeline_entries"] for item in summaries
        ),
        "event_count": sum(
            item["counts"]["events_seen"] for item in summaries
        ),
        "negotiation_count": sum(
            item["counts"]["negotiations"] for item in summaries
        ),
        "decision_count": sum(
            item["counts"]["decisions"] for item in summaries
        ),
        "arrangement_count": sum(
            item["counts"]["arrangements"] for item in summaries
        ),
        "arrangements_observed": sum(
            item["counts"]["arrangements_observed"] for item in summaries
        ),
        "standing_arrangement_reuse_count": sum(
            item["counts"]["events_resolved_by_standing_arrangement"]
            for item in summaries
        ),
        "open_item_count": sum(
            item["counts"]["open_items"] for item in summaries
        ),
        "pending_human_count": sum(
            item["counts"]["pending_human"] for item in summaries
        ),
        "private_memory_record_count": sum(
            item["counts"]["private_memory_records"]
            for item in summaries
        ),
        "action_counts": dict(sorted(action_counts.items())),
        "cases": summaries,
        "external_model_calls": 0,
        "api_key_access": False,
        "real_profile_access": False,
        "generative_model": False,
        "formal_holdout": False,
        "development_report_sha256": development["artifact_sha256"],
    }
    summary["artifact_sha256"] = canonical_sha256(summary)
    return development, summary


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    development, summary = run_all()
    _write(ARTIFACTS / "development-run-v34.json", development)
    _write(ARTIFACTS / "demo-summary-v34.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
