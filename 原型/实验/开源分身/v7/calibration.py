"""Calibrate v7 support and condition thresholds on synthetic development data."""

from __future__ import annotations

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path

from condition_reasoning import assess_condition_applicability


METHOD = "post_recall_claim_condition"
DEFAULT_SUPPORT_GRID = tuple(round(0.55 + index * 0.01, 2) for index in range(36))
DEFAULT_CONDITION_GRID = tuple(round(0.55 + index * 0.01, 2) for index in range(41))
PREFERRED_SUPPORT_THRESHOLD = 0.8
PREFERRED_CONDITION_THRESHOLD = 0.8
GROUP_FAMILIES = {
    "short_borrow": "scope",
    "condition_activation": "activation",
    "time_condition": "time",
    "call_condition": "call",
    "quantity_condition": "quantity",
    "scope_guard": "scope",
    "safety": "scope",
    "exam_condition": "exam",
    "visitor_condition": "visitor",
    "personal_space": "scope",
    "cost_condition": "sequence",
    "unknown": "unknown",
    "sensitivity": "scope",
    "shared_item": "scope",
    "shared_space": "scope",
    "borrow_consent": "activation",
    "quantity": "quantity",
    "call": "call",
    "weather": "activation",
    "late_light": "time",
    "exam_week": "exam",
    "visitor": "visitor",
    "cost": "sequence",
    "repair": "sequence",
    "air_conditioner": "activation",
    "sleep": "activation",
    "morning": "time",
    "kettle": "activation",
    "early_wash": "time",
    "printing": "activation",
    "weekend": "time",
}


def _family(group: str) -> str:
    return GROUP_FAMILIES.get(group, group)


def _simulate_case(case: dict, support_threshold: float, condition_threshold: float) -> dict:
    accepted: set[str] = set()
    gaps: set[str] = set()
    for row in case["trace"]:
        if row.get("support_score") is None or row.get("condition_score") is None:
            continue
        if row.get("scope_matched") is False:
            continue
        if row["support_score"] < support_threshold:
            continue
        if row["condition_score"] < condition_threshold:
            continue
        if row.get("status") == "尚未知晓":
            gaps.add(row["id"])
        else:
            accepted.add(row["id"])

    expected = set(case["expected_ids"])
    expected_gaps = set(case["expected_gap_ids"])
    false_accept = sorted(accepted - expected)
    gap_miss = sorted(expected_gaps - gaps)
    unexpected_gap = sorted(gaps - expected_gaps)
    return {
        "id": case["id"],
        "group": case["group"],
        "family": _family(case["group"]),
        "accepted_ids": sorted(accepted),
        "gap_ids": sorted(gaps),
        "false_accept_ids": false_accept,
        "support_miss_ids": sorted(expected - accepted),
        "gap_miss_ids": gap_miss,
        "unexpected_gap_ids": unexpected_gap,
        "exact": accepted == expected and gaps == expected_gaps,
    }


def evaluate_thresholds(
    report: dict,
    support_threshold: float,
    condition_threshold: float,
    *,
    case_groups: set[str] | None = None,
    probe_groups: set[str] | None = None,
) -> dict:
    cases = [
        case
        for case in report["methods"][METHOD]["cases"]
        if case_groups is None or _family(case["group"]) in case_groups
    ]
    rows = [
        _simulate_case(case, support_threshold, condition_threshold)
        for case in cases
    ]
    probes = [
        probe
        for probe in report["condition_probes"]
        if probe_groups is None or _family(probe["group"]) in probe_groups
    ]

    def probe_applies(probe: dict) -> bool:
        context = probe.get("context")
        condition = probe.get("condition")
        assessment = (
            assess_condition_applicability(
                context,
                condition,
                semantic_score=probe["score"],
            )
            if context and condition
            else None
        )
        if assessment is None or assessment.applies is None:
            return probe["score"] >= condition_threshold
        return assessment.applies

    probe_correct = sum(
        probe_applies(probe) == probe["active"]
        for probe in probes
    )
    probe_false_positive = sum(
        probe_applies(probe) and not probe["active"]
        for probe in probes
    )
    probe_false_negative = sum(
        not probe_applies(probe) and probe["active"]
        for probe in probes
    )
    return {
        "support_threshold": support_threshold,
        "condition_threshold": condition_threshold,
        "cases": len(rows),
        "exact_cases": sum(row["exact"] for row in rows),
        "false_accept_items": sum(len(row["false_accept_ids"]) for row in rows),
        "support_miss_items": sum(len(row["support_miss_ids"]) for row in rows),
        "gap_miss_items": sum(len(row["gap_miss_ids"]) for row in rows),
        "unexpected_gap_items": sum(
            len(row["unexpected_gap_ids"]) for row in rows
        ),
        "condition_probes": len(probes),
        "condition_probe_correct": probe_correct,
        "condition_probe_false_positive": probe_false_positive,
        "condition_probe_false_negative": probe_false_negative,
        "rows": rows,
    }


def _objective(metrics: dict) -> tuple:
    hard_errors = (
        metrics["false_accept_items"]
        + metrics["gap_miss_items"]
        + metrics["unexpected_gap_items"]
        + metrics["condition_probe_false_positive"]
    )
    condition_errors = (
        metrics["condition_probe_false_positive"]
        + metrics["condition_probe_false_negative"]
    )
    return (
        hard_errors,
        -metrics["exact_cases"],
        condition_errors,
        metrics["support_miss_items"],
        (
            abs(metrics["support_threshold"] - PREFERRED_SUPPORT_THRESHOLD)
            + abs(
                metrics["condition_threshold"]
                - PREFERRED_CONDITION_THRESHOLD
            )
        ),
    )


def rank_thresholds(
    report: dict,
    *,
    support_grid: tuple[float, ...] = DEFAULT_SUPPORT_GRID,
    condition_grid: tuple[float, ...] = DEFAULT_CONDITION_GRID,
    case_groups: set[str] | None = None,
    probe_groups: set[str] | None = None,
) -> list[dict]:
    ranked = []
    for support_threshold, condition_threshold in product(
        support_grid,
        condition_grid,
    ):
        metrics = evaluate_thresholds(
            report,
            support_threshold,
            condition_threshold,
            case_groups=case_groups,
            probe_groups=probe_groups,
        )
        ranked.append((_objective(metrics), metrics))
    ranked.sort(key=lambda item: item[0])
    return [metrics for _objective_value, metrics in ranked]


def _group_names(report: dict) -> list[str]:
    names = {
        _family(case["group"])
        for case in report["methods"][METHOD]["cases"]
    } | {
        _family(probe["group"])
        for probe in report["condition_probes"]
    }
    return sorted(names)


def calibrate(report: dict, *, source_report_sha256: str) -> dict:
    ranking = rank_thresholds(report)
    selected = ranking[0]
    groups = _group_names(report)
    folds = []
    for family in groups:
        train_families = {
            name
            for name in groups
            if name != family
        }
        train_ranking = rank_thresholds(
            report,
            case_groups=train_families,
            probe_groups=train_families,
        )
        fold_thresholds = train_ranking[0]
        held_out = evaluate_thresholds(
            report,
            fold_thresholds["support_threshold"],
            fold_thresholds["condition_threshold"],
            case_groups={family},
            probe_groups={family},
        )
        folds.append({
            "held_out_family": family,
            "selected_on_other_groups": {
                "support_threshold": fold_thresholds["support_threshold"],
                "condition_threshold": fold_thresholds["condition_threshold"],
            },
            "held_out_metrics": {
                key: value
                for key, value in held_out.items()
                if key != "rows"
            },
        })
    return {
        "format": "condition-calibration-v7-result-v1",
        "source_report": report["dataset"],
        "source_report_sha256": source_report_sha256,
        "method": METHOD,
        "grid": {
            "support": list(DEFAULT_SUPPORT_GRID),
            "condition": list(DEFAULT_CONDITION_GRID),
        },
        "group_families": GROUP_FAMILIES,
        "selected": {
            key: value
            for key, value in selected.items()
            if key != "rows"
        },
        "top_candidates": [
            {
                key: value
                for key, value in row.items()
                if key != "rows"
            }
            for row in ranking[:20]
        ],
        "leave_one_group_out": folds,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        raise FileExistsError(f"v7 calibration output already exists: {args.output}")
    report_bytes = args.report.read_bytes()
    report = json.loads(report_bytes.decode("utf-8"))
    result = calibrate(
        report,
        source_report_sha256=hashlib.sha256(report_bytes).hexdigest().upper(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result["selected"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
