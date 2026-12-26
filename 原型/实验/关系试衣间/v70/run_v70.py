"""Read-only CLI for the completed v69 real counterfactual case."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v70.read_runtime import inspect_real_run  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="只读重载并核验 v69 唯一真实反事实案例；没有运行入口"
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=("status", "inspect"),
        default="inspect",
    )
    args = parser.parse_args(argv)
    try:
        result = inspect_real_run()
    except Exception as error:
        print(json.dumps({
            "ok": False,
            "code": str(getattr(error, "code", "V70_INSPECTION_FAILED")),
            "message": str(error),
        }, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main"]
