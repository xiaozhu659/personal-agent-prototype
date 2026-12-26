"""Inspect, rehearse offline, or invoke the default-closed v69 live gate."""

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

from v69.runner import (  # noqa: E402
    execute_live,
    plan,
    public_offline_summary,
    run_injected_rehearsal,
    verify_context,
)


def _write_new(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v69 单个人工反事实分支默认关闭运行器"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    commands.add_parser("plan")
    offline = commands.add_parser("offline")
    offline.add_argument("--output", type=Path)
    live = commands.add_parser("live")
    live.add_argument("--run-dir", type=Path, required=True)
    live.add_argument("--authorization")
    live.add_argument("--use-saved-key", action="store_true")
    live.add_argument("--database", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "status":
            context = verify_context(verify_release=True)
            result: dict[str, Any] = {
                "ok": True,
                "schema": "relationship-fitting-room-v69-runner-status-v1",
                "status": context["status"],
                "branch_id": context["branch"]["branch_id"],
                "proposal_sha256": context["proposal"]["proposal_sha256"],
                "owner_review": context["review"]["owner_statement"],
                "live_runner_implemented": True,
                "authorization_marker_required": context[
                    "authorization_marker_required"
                ],
                "real_authorization_granted": False,
                "saved_key_read": False,
                "real_model_calls": 0,
                "network_access": False,
            }
        elif args.command == "plan":
            verify_context(verify_release=True)
            result = plan()
        elif args.command == "offline":
            with tempfile.TemporaryDirectory(prefix="v69-injected-") as temp:
                execution = run_injected_rehearsal(
                    Path(temp),
                    verify_release=True,
                )
                summary = public_offline_summary(execution)
            if args.output is not None:
                _write_new(args.output, summary)
            result = summary
        else:
            execution = execute_live(
                args.run_dir,
                authorization=args.authorization,
                use_saved_key=args.use_saved_key,
                database_path=args.database,
            )
            result = execution.report
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status") in {"ready_default_closed", "prepared", "archived"} or args.command in {"plan", "offline"} else 2
    except Exception as error:
        print(json.dumps({
            "ok": False,
            "code": str(getattr(error, "code", "V69_COMMAND_FAILED")),
            "message": str(error),
        }, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main"]
