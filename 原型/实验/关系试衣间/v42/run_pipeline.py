"""CLI for the v42 offline integrated prototype and local diagnostics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
from typing import Any

from contract_tooling import (
    decision_candidate_json_schema,
    diagnose_decision_candidate,
)
from integrated_archive import IntegratedArchive
from integrated_pipeline import (
    RUN_SCHEMA,
    canonical_sha256,
    run_integrated_offline_pipeline,
)


HERE = Path(__file__).resolve().parent
ARTIFACTS = HERE / "artifacts"
SUMMARY_SCHEMA = "relationship-fitting-room-v42-integrated-demo-summary-v1"


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _archive_check(
    run: dict[str, Any],
    database: Path | None,
) -> tuple[dict[str, Any], bool]:
    temporary: tempfile.TemporaryDirectory[str] | None = None
    if database is None:
        temporary = tempfile.TemporaryDirectory(
            prefix="dorm-v42-integrated-"
        )
        database = Path(temporary.name) / "integrated-v42.sqlite3"
    try:
        archive = IntegratedArchive(database)
        saved = archive.save_run(run)
        reopened = IntegratedArchive(database)
        metadata = reopened.list_cases()
        integrity = reopened.integrity_check()
        replay: dict[str, dict[str, Any]] = {}
        for case in run["cases"]:
            replay[case["case_id"]] = reopened.replay(case["case_id"])
        reloaded = reopened.load_all_cases()
        restart_matches = [
            item["artifact_sha256"] for item in reloaded
        ] == [item["artifact_sha256"] for item in run["cases"]]
        if (
            not restart_matches
            or saved["case_count"] != len(run["cases"])
            or len(metadata) != len(run["cases"])
            or integrity["status"] != "ok"
            or integrity["case_count"] != run["counts"]["case_count"]
            or integrity["timeline_entry_count"]
            != run["counts"]["timeline_entry_count"]
            or integrity["dialogue_bubble_count"]
            != run["counts"]["dialogue_bubble_count"]
            or integrity["host_record_count"]
            != run["counts"]["host_record_count"]
            or any(
                item["executes_agents"] is not False
                or item["external_model_calls"] != 0
                or len(item["steps"]) != len(next(
                    case["timeline"]
                    for case in run["cases"]
                    if case["case_id"] == case_id
                ))
                for case_id, item in replay.items()
            )
        ):
            raise RuntimeError("v42 临时 SQLite 重启恢复核对失败")
        return integrity, True
    finally:
        if temporary is not None:
            temporary.cleanup()


def run_all(
    *,
    database: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    run = run_integrated_offline_pipeline()
    integrity, restart_matches = _archive_check(run, database)
    summary: dict[str, Any] = {
        "schema": SUMMARY_SCHEMA,
        "run_schema": RUN_SCHEMA,
        "run_artifact_sha256": run["artifact_sha256"],
        "stage_provider_summary": {
            "v41_decision": run["stages"]["v41_decision"]["provider"],
            "v34_life": "unmodified-v34-engine",
            "v35_expression": {
                "generator": run["stages"]["v35_expression"]["ports"][
                    "generator_id"
                ],
                "reviewer": run["stages"]["v35_expression"]["ports"][
                    "reviewer_id"
                ],
            },
        },
        "counts": run["counts"],
        "action_counts": run["stages"]["v34_life"]["action_counts"],
        "archive": {
            "restart_matches": restart_matches,
            "integrity_status": integrity["status"],
            "case_count": integrity["case_count"],
            "audit_event_count": integrity["audit_event_count"],
            "timeline_entry_count": integrity["timeline_entry_count"],
            "dialogue_bubble_count": integrity["dialogue_bubble_count"],
            "host_record_count": integrity["host_record_count"],
            "persistent_user_database_created": database is not None,
        },
        "boundary": dict(run["boundary"]),
        "real_chain_completed": False,
        "offline_integrated_chain_completed": True,
        "remaining_product_boundary": [
            "真实画像与用户界面尚未接入",
            "真实模型决策仍需新版本冻结、预算和明确授权",
            "离线脚本复核不代表自然语义正确",
            "SQLite 为未加密本机开发归档",
        ],
    }
    summary["artifact_sha256"] = canonical_sha256(summary)
    return run, summary


def _run_command(args: argparse.Namespace) -> int:
    run, summary = run_all(database=args.database)
    if args.output_dir is not None:
        if not args.summary_only:
            _write(args.output_dir / "integrated-run-v42.json", run)
        _write(args.output_dir / "demo-summary-v42.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _diagnose_command(args: argparse.Namespace) -> int:
    request = json.loads(args.request.read_text(encoding="utf-8"))
    raw_candidate = args.candidate.read_text(encoding="utf-8")
    report: dict[str, Any] = {
        "diagnostic": diagnose_decision_candidate(request, raw_candidate),
    }
    if args.schema:
        report["struct_schema"] = decision_candidate_json_schema(request)
    if args.output is not None:
        _write(args.output, report)
    print(json.dumps(
        report if args.output is None else report["diagnostic"],
        ensure_ascii=False,
        indent=2,
    ))
    return 0 if report["diagnostic"]["accepted"] else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="v42 统一离线链路与本机候选诊断"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser(
        "run",
        help="运行 v41->v34->v35->本机归档链路（完全离线）",
    )
    run_parser.add_argument(
        "--output-dir",
        type=Path,
        default=ARTIFACTS,
    )
    run_parser.add_argument("--summary-only", action="store_true")
    run_parser.add_argument("--database", type=Path)
    run_parser.set_defaults(handler=_run_command)

    diagnose_parser = commands.add_parser(
        "diagnose",
        help="对本机请求与候选做字段级诊断，不调用模型",
    )
    diagnose_parser.add_argument("--request", type=Path, required=True)
    diagnose_parser.add_argument("--candidate", type=Path, required=True)
    diagnose_parser.add_argument("--schema", action="store_true")
    diagnose_parser.add_argument("--output", type=Path)
    diagnose_parser.set_defaults(handler=_diagnose_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["SUMMARY_SCHEMA", "run_all"]
