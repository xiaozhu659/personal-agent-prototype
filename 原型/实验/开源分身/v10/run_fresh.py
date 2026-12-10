"""Run the sealed v10 time-window fixture exactly once."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# Import the local freeze module first.  Some shared experiment modules place
# the v9 directory on sys.path, so importing evaluate first would make the
# generic name ``freeze`` resolve to v9 instead of this isolated v10 module.
from freeze import (
    DEFAULT_CODE_FREEZE,
    DEFAULT_FRESH,
    DEFAULT_FRESH_FREEZE,
    _marker_path,
    claim_one_shot,
    verify_fresh_seal,
)
from evaluate import (
    DEFAULT_DEV_DATASET,
    RETIRED_COMPARISON_PATHS,
    evaluate_dataset,
)


DEFAULT_OUTPUT = HERE / "artifacts" / "fresh-time-window-v10-once.json"


def run_fresh(
    *,
    fresh_freeze_path: Path = DEFAULT_FRESH_FREEZE,
    fresh_dataset: Path = DEFAULT_FRESH,
    code_freeze_path: Path = DEFAULT_CODE_FREEZE,
    development_dataset: Path = DEFAULT_DEV_DATASET,
    output: Path = DEFAULT_OUTPUT,
) -> dict:
    fresh_freeze_path = fresh_freeze_path.expanduser().resolve()
    fresh_dataset = fresh_dataset.expanduser().resolve()
    development_dataset = development_dataset.expanduser().resolve()
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"v10 fresh output already exists: {output}")
    if _marker_path(fresh_freeze_path).exists():
        raise ValueError("v10 fresh one-shot was already consumed")
    manifest = verify_fresh_seal(
        fresh_freeze_path=fresh_freeze_path,
        fresh_dataset=fresh_dataset,
        code_freeze_path=code_freeze_path,
        development_dataset=development_dataset,
    )
    marker = claim_one_shot(fresh_freeze_path=fresh_freeze_path)
    try:
        report = evaluate_dataset(
            fresh_dataset,
            comparison_paths=(
                *RETIRED_COMPARISON_PATHS,
                development_dataset,
            ),
        )
        report["fresh_freeze"] = {
            "path": str(fresh_freeze_path),
            "sha256": manifest["fresh_dataset_sha256"],
        }
        report["one_shot_claim"] = marker
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except BaseException:
        raise
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh-freeze", type=Path, default=DEFAULT_FRESH_FREEZE)
    parser.add_argument("--fresh", type=Path, default=DEFAULT_FRESH)
    parser.add_argument("--code-freeze", type=Path, default=DEFAULT_CODE_FREEZE)
    parser.add_argument("--development", type=Path, default=DEFAULT_DEV_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    report = run_fresh(
        fresh_freeze_path=args.fresh_freeze,
        fresh_dataset=args.fresh,
        code_freeze_path=args.code_freeze,
        development_dataset=args.development,
        output=args.output,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
