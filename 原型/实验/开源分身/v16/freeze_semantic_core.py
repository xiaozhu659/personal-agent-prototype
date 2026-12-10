"""Create the immutable code manifest used by the v16 semantic fresh run."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path


HERE = Path(__file__).resolve().parent

from run_fresh_semantic_judge import code_hashes


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary freeze manifest exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"freeze manifest already exists: {output}")
    manifest = {
        "format": "v16-strict-semantic-code-freeze-v1",
        "frozen": True,
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_files": code_hashes(),
        "fresh_dataset_created_after_freeze": True,
        "fresh_outcomes_evaluated_before_freeze": False,
    }
    _write_json_atomic(output, manifest)
    print(json.dumps({"status": "frozen", "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
