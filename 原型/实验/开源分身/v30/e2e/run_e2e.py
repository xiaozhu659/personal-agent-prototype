"""CLI for the isolated v30 end-to-end runner. No API call occurs by default."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
V30 = HERE.parent
PROTOTYPE = V30.parents[2]
for directory in (PROTOTYPE, V30, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from local_credentials import CredentialStoreError
from v30_e2e import (
    AUTHORIZATION, DEFAULT_DIRECTORY, PREVIEW, RESULT, analyze_ratings,
    build_plan, execute_live, preflight_analysis, preflight_live, write_freeze,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("plan", "freeze", "verify", "live", "analyze"),
        default="plan",
    )
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--authorization", choices=(AUTHORIZATION,))
    parser.add_argument("--use-saved-key", action="store_true")
    parser.add_argument("--ratings", type=Path)
    args = parser.parse_args(argv)
    if args.use_saved_key and args.mode != "live":
        parser.error("--use-saved-key requires --live")

    if args.mode == "plan":
        print(json.dumps(build_plan(args.directory), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "freeze":
        print(json.dumps(write_freeze(args.directory), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "verify":
        _prepared, record, inventory = preflight_live(args.directory)
        print(json.dumps({
            "verified": True, "freeze": record,
            "budget": inventory, "external_model_calls": 0,
        }, ensure_ascii=False, indent=2))
        return 0
    if args.mode == "live":
        if args.authorization != AUTHORIZATION:
            print(json.dumps({
                "status": "denied", "fatal_code": "POINT_DENIED",
                "message": (
                    "live 需要显式 --authorization "
                    "V30_REAL_RETRIEVAL_DEVELOPMENT；先生成模型答案，"
                    "队友回执只在评分阶段需要"
                ),
            }, ensure_ascii=False))
            return 2
        try:
            report = execute_live(
                args.directory, authorized=True,
                use_saved_key=args.use_saved_key,
            )
        except (
            ClientError, CredentialStoreError, FileExistsError, ValueError,
        ) as error:
            print(json.dumps({
                "status": "stopped",
                "fatal_code": getattr(error, "code", type(error).__name__),
            }, ensure_ascii=False))
            return 1
        print(json.dumps({
            "status": report["status"],
            "output": str(Path(args.directory) / RESULT),
            "preview": str(Path(args.directory) / PREVIEW),
            "summary": report.get("summary"),
        }, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "completed" else 1
    if args.ratings is None or args.ratings.name != "v30-self-ratings.json":
        parser.error("analyze 只接收 v30-self-ratings.json，不读取私人答案")
    if args.receipt is None:
        parser.error("analyze requires --receipt v30-completion-receipt.json")
    report, _receipt, report_hash = preflight_analysis(
        args.directory, args.receipt
    )
    summary = analyze_ratings(
        json.loads(args.ratings.read_text(encoding="utf-8")),
        report, report_hash,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
