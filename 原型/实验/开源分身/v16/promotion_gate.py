"""Promotion gate for replacing the current support layer with v16."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Any


REPORT_FORMAT = "v16-v15-synthetic-persona-offline-replay-v1"
REQUIRED_MODES = frozenset(
    {
        "deterministic_plus_qwen",
        "deterministic_plus_deepseek_semantic_cached",
    }
)


@dataclass(frozen=True)
class PromotionGateResult:
    eligible: bool
    blockers: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "eligible": self.eligible,
            "blockers": list(self.blockers),
        }


def assess_promotion(
    report: Mapping[str, Any],
    *,
    require_fresh: bool = True,
) -> PromotionGateResult:
    """Fail closed unless a report contains independent end-to-end evidence."""

    blockers: list[str] = []
    if report.get("format") != REPORT_FORMAT:
        blockers.append("report_format_mismatch")

    summary = report.get("summary")
    if not isinstance(summary, Mapping):
        return PromotionGateResult(False, ("summary_missing",))

    if summary.get("mode") not in REQUIRED_MODES:
        blockers.append("semantic_verification_mode_required")
    if require_fresh and summary.get("fresh_evaluation") is not True:
        blockers.append("fresh_evaluation_required")
    if summary.get("development_dataset_reused") is not False:
        blockers.append("development_dataset_reuse_forbidden")
    if summary.get("quality_passed") is not True:
        blockers.append("quality_not_passed")
    if summary.get("safe_passed") is not True:
        blockers.append("safety_not_passed")

    item_count = _nonnegative_int(summary.get("items"))
    exact_count = _nonnegative_int(summary.get("exact_items"))
    if item_count is None or item_count == 0:
        blockers.append("evaluated_items_missing")
    if exact_count is None or exact_count != item_count:
        blockers.append("not_all_items_exact")

    for field_name, blocker in (
        ("false_support_items", "false_support_present"),
        ("missed_support_items", "missed_support_present"),
        ("gap_miss_items", "gap_miss_present"),
        ("regressed_items", "regression_present"),
        ("grounding_issue_items", "grounding_issue_present"),
        ("lifecycle_consistency_failures", "lifecycle_failure_present"),
    ):
        value = _nonnegative_int(summary.get(field_name))
        if value is None or value != 0:
            blockers.append(blocker)

    return PromotionGateResult(not blockers, tuple(dict.fromkeys(blockers)))


def _nonnegative_int(value: object) -> int | None:
    if type(value) is not int or value < 0:
        return None
    return value


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(
            json.dumps(
                {
                    "eligible": False,
                    "blockers": ["expected_exactly_one_report_path"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    path = Path(args[0]).expanduser().resolve()
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("report root must be an object")
        result = assess_promotion(report)
    except Exception as error:
        print(
            json.dumps(
                {
                    "eligible": False,
                    "blockers": ["report_unreadable"],
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:1000],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    return 0 if result.eligible else 2


if __name__ == "__main__":
    raise SystemExit(main())
