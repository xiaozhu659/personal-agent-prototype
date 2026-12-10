"""Fail-closed checks that must pass before a v8c one-shot freeze."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V7_DIR = HERE.parent / "v7"
V8_DIR = HERE.parent / "v8"
V8B_DIR = HERE.parent / "v8b"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(V8B_DIR))
sys.path.insert(0, str(HERE))

from dataset_guard import DatasetGuardError, GuardIssue, audit_dataset


RETIRED_COMPARISON_PATHS = (
    V7_DIR,
    V8_DIR / "cases" / "effect_first_dev_v8.json",
    V8_DIR / "cases" / "effect_first_fresh_v8_once.json",
    V8B_DIR / "cases" / "effect_first_dev_v8b.json",
    V8B_DIR / "cases" / "effect_first_fresh_v8b_once.json",
)


def preflight_freeze(
    development_dataset: Path,
    fresh_dataset: Path,
    *,
    similarity_threshold: float = 0.9,
) -> dict[str, Any]:
    """Validate both splits without writing a freeze or running a model."""
    development = audit_dataset(
        development_dataset,
        comparison_paths=RETIRED_COMPARISON_PATHS,
        similarity_threshold=similarity_threshold,
    )
    fresh = audit_dataset(
        fresh_dataset,
        comparison_paths=(
            *RETIRED_COMPARISON_PATHS,
            development_dataset,
        ),
        similarity_threshold=similarity_threshold,
    )
    development_data = json.loads(
        development_dataset.read_text(encoding="utf-8")
    )
    fresh_data = json.loads(
        fresh_dataset.read_text(encoding="utf-8")
    )
    issues: list[GuardIssue] = []
    if fresh_data.get("version") == development_data.get("version"):
        issues.append(
            GuardIssue(
                "development_fresh_version_collision",
                "$.version",
                "development and fresh datasets must use different versions",
            )
        )
    development_ids = {
        str(case.get("id", ""))
        for case in development_data.get("cases", [])
    }
    fresh_ids = {
        str(case.get("id", ""))
        for case in fresh_data.get("cases", [])
    }
    shared_case_ids = sorted(development_ids & fresh_ids)
    if shared_case_ids:
        issues.append(
            GuardIssue(
                "development_fresh_case_id_collision",
                "$.cases",
                f"shared case IDs: {shared_case_ids}",
            )
        )
    development_probe_ids = {
        str(probe.get("id", ""))
        for probe in development_data.get("condition_probes", [])
    }
    fresh_probe_ids = {
        str(probe.get("id", ""))
        for probe in fresh_data.get("condition_probes", [])
    }
    shared_probe_ids = sorted(development_probe_ids & fresh_probe_ids)
    if shared_probe_ids:
        issues.append(
            GuardIssue(
                "development_fresh_probe_id_collision",
                "$.condition_probes",
                f"shared probe IDs: {shared_probe_ids}",
            )
        )
    if issues:
        raise DatasetGuardError(issues)
    return {
        "format": "effect-first-v8c-freeze-preflight-v1",
        "ready_to_freeze": True,
        "development": development,
        "fresh": fresh,
        "run_policy": "freeze once, execute once, never tune on fresh",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--fresh", type=Path, required=True)
    parser.add_argument("--similarity-threshold", type=float, default=0.9)
    args = parser.parse_args(argv)
    try:
        report = preflight_freeze(
            args.development.resolve(),
            args.fresh.resolve(),
            similarity_threshold=args.similarity_threshold,
        )
    except DatasetGuardError as error:
        print(
            json.dumps(
                {
                    "ready_to_freeze": False,
                    "issues": [
                        issue.as_dict() for issue in error.issues
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
