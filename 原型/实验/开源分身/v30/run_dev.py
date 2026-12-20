"""CLI for the zero-API v30 audit and independent-answer kit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v30_cases import CASES, cases_sha256, validate_cases
from v30_prepare import (
    AUDIT_FORMAT, DEFAULT_DIRECTORY, RUN_CAP, audit_zero_model,
    external_directory, prepare_kit, read_completion_receipt,
)
from stage_c_formal_eval_hanxu_v3 import profile_path, validate_profile
from topic_profile import load_profile_entries


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("plan", "prepare", "audit", "receipt"),
        default="plan",
    )
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--summary-out", type=Path)
    parser.add_argument("--private-out", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args(argv)

    if args.mode == "plan":
        validate_cases(CASES)
        print(json.dumps({
            "format": "v30-plan-v1",
            "questions": len(CASES),
            "cases_sha256": cases_sha256(),
            "formal_holdout": False,
            "external_model_calls": 0,
            "default_directory": str(DEFAULT_DIRECTORY),
            "future_run_cap_cny": RUN_CAP,
            "note": "未来模型调用尚未授权；本轮先做零 API 检索审计与独立作答包。",
        }, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "prepare":
        prepared = prepare_kit(args.directory)
        print(json.dumps({
            "directory": str(args.directory),
            "format": prepared["format"],
            "questions": len(prepared["items"]),
            "cases_sha256": prepared["cases_sha256"],
            "external_model_calls": 0,
            "participant_answers_read": False,
        }, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "audit":
        profile = profile_path()
        contract = validate_profile(profile)
        entries = load_profile_entries(profile)
        public, private = audit_zero_model(
            entries=entries, contract=contract
        )
        if args.private_out is not None:
            private_path = external_directory(args.private_out.parent)
            if private_path == DEFAULT_DIRECTORY.resolve():
                private_path.mkdir(parents=True, exist_ok=True)
            target = Path(args.private_out)
            target.parent.mkdir(parents=True, exist_ok=True)
            write_new(target, private)
        if args.summary_out is not None:
            summary_target = Path(args.summary_out)
            project = Path(__file__).resolve().parents[4]
            if project.resolve() not in summary_target.resolve().parents:
                raise ValueError("公开检索汇总必须写入当前项目或显式输出")
            write_new(summary_target, public)
        print(json.dumps({
            "format": public["format"],
            "api_requests": 0,
            "cases_sha256": public["cases_sha256"],
            "keyword": public["modes"]["keyword"]["summary"],
            "vector": public["modes"]["vector"]["summary"],
            "comparison": public["mode_comparison"],
        }, ensure_ascii=False, indent=2))
        return 0

    prepared_path = args.directory / "preparation.json"
    if not prepared_path.is_file():
        parser.error("完成回执核验前需要本轮 preparation.json")
    if args.receipt is None:
        parser.error("receipt 模式必须提供 --receipt v30-completion-receipt.json")
    prepared = json.loads(prepared_path.read_text(encoding="utf-8"))
    summary = read_completion_receipt(args.receipt, prepared)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
