"""Run the seven fresh v33 synthetic dorm cases and write public reports."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from cases import build_cases  # noqa: E402
from contracts import ACTION_KINDS, canonical_sha256  # noqa: E402
from engine import run_negotiation  # noqa: E402
from offline_provider import OfflineDecisionProvider  # noqa: E402


ARTIFACTS = HERE / "artifacts"


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_all() -> tuple[dict[str, Any], dict[str, Any]]:
    cases = build_cases()
    reports = []
    summaries = []
    action_counts = {action: 0 for action in ACTION_KINDS}
    for case in cases:
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        report = result.to_dict()
        reports.append(report)
        for item in result.decisions:
            action_counts[item["action"]] += 1
        summaries.append({
            "scenario_id": case.scenario.scenario_id,
            "title": case.scenario.title,
            "actions": [item["action"] for item in result.decisions],
            "decision_count": result.decision_count,
            "stop_reason": result.stop_reason,
            "rule_draft_count": len(result.rule_drafts),
            "open_item_count": len(result.open_items),
            "pending_human_count": len(result.pending_human),
            "report_sha256": result.report_sha256,
        })

    development = {
        "schema": "relationship-fitting-room-v33-development-run-v1",
        "cases": reports,
        "external_model_calls": 0,
        "api_key_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
        "private_states_omitted_from_artifact": True,
    }
    development["artifact_sha256"] = canonical_sha256(development)
    summary = {
        "schema": "relationship-fitting-room-v33-demo-summary-v1",
        "case_count": len(cases),
        "converged_case_count": sum(
            item["stop_reason"] == "converged" for item in summaries
        ),
        "rule_draft_count": sum(
            len(report["rule_drafts"]) for report in reports
        ),
        "open_item_count": sum(
            len(report["open_items"]) for report in reports
        ),
        "pending_human_count": sum(
            len(report["pending_human"]) for report in reports
        ),
        "decision_count": sum(item["decision_count"] for item in summaries),
        "action_counts": action_counts,
        "actions_covered": [
            action for action, count in action_counts.items() if count
        ],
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
    _write(ARTIFACTS / "development-run-v33.json", development)
    _write(ARTIFACTS / "demo-summary-v33.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
