"""Create one sealed offline v67 branch artifact. No live command exists."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v67.branch_runtime import BranchRuntime, SAMPLE_CONDITION  # noqa: E402


def _write_new(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)


def create_artifact(
    *,
    condition: str,
    output: Path,
    parent_database: Path | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="v67-branch-store-") as temp:
        runtime = BranchRuntime(
            parent_database,
            Path(temp) / "branches.sqlite3",
        )
        result = runtime.create_branch(
            condition,
            user_supplied=False,
        )
        _write_new(output, result["record"])
        return {
            "status": "written",
            "output": str(output.expanduser().resolve()),
            "branch_id": result["record"]["branch_id"],
            "artifact_sha256": result["record"]["artifact_sha256"],
            "real_model_output": False,
            "real_model_calls": 0,
            "fixture_requests_reported": result["record"]["execution"][
                "fixture_requests_reported"
            ],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v67 离线反事实分支；本命令不包含真实模型入口"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    offline = commands.add_parser("offline")
    offline.add_argument(
        "--condition",
        default=SAMPLE_CONDITION,
        help="替换的唯一公开模拟条件",
    )
    offline.add_argument(
        "--output",
        type=Path,
        default=HERE / "artifacts" / "offline-branch-v1.json",
    )
    offline.add_argument("--parent-db", type=Path)
    args = parser.parse_args(argv)
    try:
        summary = create_artifact(
            condition=args.condition,
            output=args.output,
            parent_database=args.parent_db,
        )
    except Exception as error:
        print(json.dumps({
            "ok": False,
            "code": getattr(error, "code", "V67_OFFLINE_FAILED"),
            "message": str(error),
        }, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps({"ok": True, **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["create_artifact", "main"]
