"""Diagnose semantic condition applicability with the local Qwen reranker."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
LONG_TERM = PROTOTYPE / "实验" / "长期记忆"
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(LONG_TERM))

from graphiti_v4_ab import _load_dataset, _network_disabled
from local_reranker import (
    CONDITION_APPLICABILITY_INSTRUCTION,
    LocalRerankerProvider,
)
from retrieval import CONDITION_ACCEPT_SCORE, _compact


DEFAULT_DATASET = HERE / "cases" / "reranker_retrieval_dev_v4.json"
GENERIC_CONDITIONS = frozenset({"", "无特定条件", "通用", "不限"})


def run(dataset_path: Path, output_path: Path, *, model_dir: Path | None = None) -> dict:
    data = _load_dataset(dataset_path)
    conditional_entries = [
        row for row in data["entries"]
        if row["condition"].strip() not in GENERIC_CONDITIONS
    ]
    reranker = LocalRerankerProvider(model_dir)
    load_started = time.perf_counter()
    with _network_disabled():
        reranker._load()
    load_seconds = time.perf_counter() - load_started

    rows = []
    scoring_started = time.perf_counter()
    with _network_disabled():
        for case in data["cases"]:
            for entry in conditional_entries:
                score = float(reranker._score_support(
                    case["question"],
                    [entry["condition"]],
                    CONDITION_APPLICABILITY_INSTRUCTION,
                )[0])
                active_exact = bool(case.get("active_condition")) and (
                    _compact(entry["condition"])
                    == _compact(case["active_condition"])
                )
                accepted = active_exact or (
                    not case.get("active_condition")
                    and score >= CONDITION_ACCEPT_SCORE
                )
                rows.append({
                    "case_id": case["id"],
                    "entry_id": entry["id"],
                    "condition": entry["condition"],
                    "active_condition": case.get("active_condition", ""),
                    "score": round(score, 8),
                    "accepted_by_active_condition": active_exact,
                    "accepted_at_frozen_boundary": accepted,
                })
    scoring_seconds = time.perf_counter() - scoring_started

    positives = {
        ("R4D-Q10", "R4D-E13"),
        ("R4D-Q19", "R4D-E23"),
        ("R4D-Q13", "R4D-E21"),
    }
    # No v4 development question establishes the "身体不舒服时" condition.
    positives.discard(("R4D-Q13", "R4D-E21"))
    accepted = {
        (row["case_id"], row["entry_id"])
        for row in rows
        if row["accepted_at_frozen_boundary"]
    }
    report = {
        "format": "condition-gate-semantic-diagnostic-v1",
        "date": "2026-12-07",
        "synthetic_only": True,
        "dataset": str(dataset_path),
        "model": "Qwen3-Reranker-0.6B",
        "instruction": CONDITION_APPLICABILITY_INSTRUCTION,
        "accept_boundary": CONDITION_ACCEPT_SCORE,
        "conditional_entries": [row["id"] for row in conditional_entries],
        "runtime": {
            "load_seconds": round(load_seconds, 3),
            "scoring_seconds": round(scoring_seconds, 3),
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "diagnostic": {
            "positive_pairs": sorted(positives),
            "false_rejections": sorted(positives - accepted),
            "false_acceptances": sorted(accepted - positives),
        },
        "rows": rows,
        "limitations": [
            "Development-only diagnostic with synthetic data.",
            "It evaluates condition applicability, not final evidence support.",
            "The later fresh set must remain unopened until production is frozen.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reranker-model-dir", type=Path)
    args = parser.parse_args(argv)
    report = run(
        args.dataset.expanduser().resolve(),
        args.output.expanduser().resolve(),
        model_dir=args.reranker_model_dir,
    )
    print(json.dumps({
        "diagnostic": report["diagnostic"],
        "accepted_rows": [
            row for row in report["rows"] if row["accepted_at_frozen_boundary"]
        ],
        "runtime": report["runtime"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
