"""Inspect or prepare a non-executable proposal for one human v67 branch."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v68.preparation import PreparationCompiler  # noqa: E402


def _write_new(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)


def prepare(
    *,
    branch_database: Path | None,
    branch_id: str | None,
    output: Path | None,
) -> dict[str, Any]:
    if not isinstance(branch_id, str) or not branch_id:
        raise ValueError("BRANCH_ID_REQUIRED")
    compiler = PreparationCompiler(branch_database)
    proposal = compiler.prepare(branch_id)
    written = None
    if output is not None:
        _write_new(output, proposal)
        written = str(output.expanduser().resolve())
    return {
        "ok": True,
        "status": "prepared_not_authorized",
        "branch_id": proposal["source_branch"]["branch_id"],
        "proposal_sha256": proposal["proposal_sha256"],
        "output": written,
        "scope": "non_executable_authorization_proposal_only",
        "real_authorization_granted": False,
        "live_runner_available": False,
        "saved_key_read": False,
        "real_model_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v68 真实分支运行前准备；本命令没有 live 入口"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status")
    status.add_argument("--branch-db", type=Path)
    propose = commands.add_parser("prepare")
    propose.add_argument("--branch-db", type=Path)
    propose.add_argument("--branch-id")
    propose.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "status":
            result = {
                "ok": True,
                **PreparationCompiler(args.branch_db).status(),
            }
        else:
            result = prepare(
                branch_database=args.branch_db,
                branch_id=args.branch_id,
                output=args.output,
            )
    except Exception as error:
        code = getattr(error, "code", str(error))
        if code == "NO_BRANCH_AVAILABLE":
            code = "NO_HUMAN_BRANCH_AVAILABLE"
        print(json.dumps({
            "ok": False,
            "code": code,
            "message": str(error),
        }, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "prepare"]
