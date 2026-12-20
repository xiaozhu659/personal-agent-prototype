"""Run the v35 controlled expression contract over v34 public decisions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from expression_contract import (  # noqa: E402
    canonical_sha256,
    execute_expression,
)
from offline_ports import (  # noqa: E402
    OfflineAtomEchoExpressionGenerator,
    OfflineFaithfulExpressionReviewer,
)
from source_cases import load_expression_cases  # noqa: E402


ARTIFACTS = HERE / "artifacts"
REPORT_SCHEMA = (
    "relationship-fitting-room-v35-controlled-expression-development-run-v1"
)
SUMMARY_SCHEMA = "relationship-fitting-room-v35-demo-summary-v1"


def run_all(
    source_path: str | Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    cases, source = load_expression_cases(source_path)
    generator = OfflineAtomEchoExpressionGenerator()
    reviewer = OfflineFaithfulExpressionReviewer()
    views: list[dict[str, Any]] = []
    action_counts: dict[str, int] = {}
    label_counts: dict[str, int] = {}
    for case in cases:
        view = execute_expression(case, generator, reviewer)
        views.append(view)
        action = case["action_type"]
        action_counts[action] = action_counts.get(action, 0) + 1
        for label in view["labels"]:
            code = label["code"]
            label_counts[code] = label_counts.get(code, 0) + 1

    generator_snapshot = generator.snapshot()
    reviewer_snapshot = reviewer.snapshot()
    if (
        generator_snapshot["generation_calls"] != len(cases)
        or reviewer_snapshot["review_calls"] != len(cases)
        or generator_snapshot["external_model_calls"] != 0
        or reviewer_snapshot["external_model_calls"] != 0
    ):
        raise RuntimeError("v35 离线表达运行的调用计数不符合预期")

    report = {
        "schema": REPORT_SCHEMA,
        "source": source,
        "cases": cases,
        "views": views,
        "case_count": len(cases),
        "decision_count": len({
            case["source_decision_id"] for case in cases
        }),
        "accepted_count": len(views),
        "rejected_count": 0,
        "action_counts": dict(sorted(action_counts.items())),
        "host_label_counts": dict(sorted(label_counts.items())),
        "generation_calls": generator_snapshot["generation_calls"],
        "review_calls": reviewer_snapshot["review_calls"],
        "external_model_calls": 0,
        "api_key_access": False,
        "network_access": False,
        "real_profile_access": False,
        "private_answer_access": False,
        "formal_holdout": False,
        "generative_model": False,
        "real_model_output": False,
        "offline_fixture_text": True,
        "scripted_reviewer_judges_semantics": False,
        "simulation_only": True,
    }
    report["artifact_sha256"] = canonical_sha256(report)
    summary = {
        "schema": SUMMARY_SCHEMA,
        "source_file_sha256": source["source_file_sha256"],
        "source_artifact_sha256": source["source_artifact_sha256"],
        "source_case_count": source["source_case_count"],
        "decision_count": report["decision_count"],
        "expression_count": len(views),
        "accepted_count": report["accepted_count"],
        "rejected_count": report["rejected_count"],
        "action_counts": dict(report["action_counts"]),
        "host_label_counts": dict(report["host_label_counts"]),
        "generation_calls": report["generation_calls"],
        "review_calls": report["review_calls"],
        "external_model_calls": 0,
        "api_key_access": False,
        "network_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
        "generative_model": False,
        "real_model_output": False,
        "offline_fixture_text": True,
        "host_suffix_appended_count": sum(
            bool(view["host_suffix_appended"]) for view in views
        ),
        "model_text_used_to_choose_labels_count": sum(
            bool(view["model_text_used_to_choose_labels"])
            for view in views
        ),
        "development_report_sha256": report["artifact_sha256"],
    }
    summary["artifact_sha256"] = canonical_sha256(summary)
    return report, summary


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source")
    parser.add_argument("--output-dir", default=str(ARTIFACTS))
    args = parser.parse_args(argv)
    report, summary = run_all(args.source)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    _write_json(output / "development-run-v35.json", report)
    _write_json(output / "demo-summary-v35.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
