"""Select a v14 model before importing the model-bound runner."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))

from model_profiles import MODEL_PROFILE_ENV
from model_policy import COMPARISON_MODEL_PROFILES, STRONG_MODEL_PROFILE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--model-profile",
        choices=COMPARISON_MODEL_PROFILES,
        default=STRONG_MODEL_PROFILE,
    )
    parser.add_argument("-h", "--help", action="store_true")
    selected, remainder = parser.parse_known_args(argv)
    if selected.help:
        print(
            "usage: launch_dev.py [--model-profile "
            "{deepseek-flash,deepseek-v4-pro}] "
            "[--live [--use-saved-key] | dry-run] "
            "[run_dev.py options]"
        )
        return 0

    # deepseek_client binds its model, prices, and response validation at
    # import time. Set the reviewed profile before importing the runner.
    import os

    os.environ[MODEL_PROFILE_ENV] = selected.model_profile
    from run_dev import main as run_dev_main

    return run_dev_main(remainder)


if __name__ == "__main__":
    raise SystemExit(main())
