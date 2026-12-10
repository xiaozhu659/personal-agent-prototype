"""Seal the post-freeze v17 fresh fixture before its one-shot live run."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from fixtures import FRESH_PURPOSE, FRESH_VERSION, load_fixture
from run_fresh_chunked import (
    build_fresh_seal,
    code_hashes,
    verify_freeze,
)


HERE = Path(__file__).resolve().parent


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v17 fresh seal exists: {temporary}")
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

    freeze_path = args.freeze.expanduser().resolve()
    dataset_path = args.dataset.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"fresh seal already exists: {output}")
    manifest = verify_freeze(freeze_path)
    if manifest["code_files"] != code_hashes():
        raise SystemExit("v17 semantic code changed after freeze")
    load_fixture(
        dataset_path,
        version=FRESH_VERSION,
        purpose=FRESH_PURPOSE,
        require_one_shot=True,
    )
    seal = build_fresh_seal(
        freeze_path=freeze_path,
        dataset_path=dataset_path,
        code_manifest=manifest,
    )
    _write_json_atomic(output, seal)
    print(
        json.dumps(
            {
                "status": "sealed",
                "output": str(output),
                "dataset_sha256": seal["dataset_sha256"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
