"""Select the frozen v14 fresh model before importing the runner."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))

from model_profiles import MODEL_PROFILE_ENV
from model_policy import STRONG_MODEL_PROFILE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--model-profile",
        choices=(STRONG_MODEL_PROFILE,),
        default=STRONG_MODEL_PROFILE,
    )
    parser.add_argument("-h", "--help", action="store_true")
    selected, remainder = parser.parse_known_args(argv)
    if selected.help:
        print(
            "usage: launch_fresh.py "
            f"[--model-profile {STRONG_MODEL_PROFILE}] "
            "[run_fresh.py options]"
        )
        return 0

    import os

    os.environ[MODEL_PROFILE_ENV] = selected.model_profile
    from run_fresh import main as run_fresh_main

    return run_fresh_main(remainder)


if __name__ == "__main__":
    raise SystemExit(main())
