"""Select the reviewed strong model before importing the v15 runner."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))

from model_profiles import MODEL_PROFILE_ENV


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--model-profile",
        choices=("deepseek-v4-pro", "deepseek-flash"),
        default="deepseek-v4-pro",
    )
    parser.add_argument("-h", "--help", action="store_true")
    selected, remainder = parser.parse_known_args(argv)
    if selected.help:
        print(
            "usage: launch_dev.py [--model-profile "
            "{deepseek-v4-pro,deepseek-flash}] "
            "[--live [--use-saved-key] | dry-run] [run_dev.py options]"
        )
        return 0
    os.environ[MODEL_PROFILE_ENV] = selected.model_profile
    from run_dev import main as run_dev_main

    return run_dev_main(remainder)


if __name__ == "__main__":
    raise SystemExit(main())
