"""Create the v19 code and development-data freeze manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from freeze_core import freeze


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = freeze(args.output.expanduser().resolve())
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
                "status": "frozen",
                "output": str(args.output.expanduser().resolve()),
                "frozen_at": manifest["frozen_at"],
                "development_dataset_sha256": manifest[
                    "development_dataset_sha256"
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

