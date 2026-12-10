"""Seal the v19 one-shot fresh fixture after code freeze."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, OPEN_AGENT / "v8", OPEN_AGENT / "v15", OPEN_AGENT / "v16", HERE):
    sys.path.insert(0, str(path))

from dev_fixture import load_dataset
from freeze_core import DEV_DATASET, verify_freeze


SEAL_FORMAT = "v19-full-chain-semantic-fresh-seal-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v19 fresh seal exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        freeze_path = args.freeze.expanduser().resolve()
        dataset_path = args.dataset.expanduser().resolve()
        output = args.output.expanduser().resolve()
        manifest = verify_freeze(freeze_path)
        raw = json.loads(dataset_path.read_text(encoding="utf-8"))
        if raw.get("one_shot") is not True:
            raise ValueError("v19 fresh fixture must be one_shot")
        load_dataset(
            dataset_path,
            comparison_paths=(
                OPEN_AGENT / "v15" / "cases",
                DEV_DATASET,
            ),
        )
        if output.exists():
            raise FileExistsError(f"v19 fresh seal already exists: {output}")
        seal = {
            "format": SEAL_FORMAT,
            "sealed": True,
            "one_shot": True,
            "sealed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "code_freeze": str(freeze_path),
            "code_freeze_sha256": _sha256(freeze_path),
            "code_files": manifest["code_files"],
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "fresh_dataset_created_after_code_freeze": True,
            "fresh_outcomes_evaluated_before_seal": False,
        }
        _write_atomic(output, seal)
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:500],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "status": "sealed",
                "output": str(output),
                "dataset_sha256": seal["dataset_sha256"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

