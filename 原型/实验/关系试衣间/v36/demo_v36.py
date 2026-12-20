"""Assemble v34 decisions and v35 reviewed wording into a v36 bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from timeline_archive import TimelineArchive  # noqa: E402
from timeline_integration import (  # noqa: E402
    canonical_sha256,
    load_and_assemble,
)


ARTIFACTS = HERE / "artifacts"
SUMMARY_SCHEMA = "relationship-fitting-room-v36-demo-summary-v1"


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_all() -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = load_and_assemble()
    with tempfile.TemporaryDirectory(prefix="dorm-v36-archive-") as temporary:
        database = Path(temporary) / "timeline-v36.sqlite3"
        archive = TimelineArchive(database)
        saved = archive.save_bundle(bundle)
        reopened = TimelineArchive(database)
        metadata = reopened.list_cases()
        integrity = reopened.integrity_check()
        replay_counts = {}
        for case in bundle["cases"]:
            replay = reopened.replay(case["case_id"])
            replay_counts[case["case_id"]] = {
                "steps": len(replay["steps"]),
                "executes_agents": replay["executes_agents"],
                "external_model_calls": replay["external_model_calls"],
            }
        reloaded = reopened.load_all_cases()
        restart_matches = [
            item["artifact_sha256"] for item in reloaded
        ] == [item["artifact_sha256"] for item in bundle["cases"]]
    if (
        not restart_matches
        or integrity["status"] != "ok"
        or integrity["timeline_entry_count"] != 38
        or integrity["dialogue_bubble_count"] != 18
        or integrity["host_record_count"] != 20
        or saved["case_count"] != 3
        or len(metadata) != 3
    ):
        raise RuntimeError("v36 临时 SQLite 重启恢复核对失败")
    summary: dict[str, Any] = {
        "schema": SUMMARY_SCHEMA,
        "source": bundle["source"],
        "bundle_schema": bundle["schema"],
        "development_bundle_sha256": bundle["artifact_sha256"],
        "case_artifact_sha256": {
            case["case_id"]: case["artifact_sha256"]
            for case in bundle["cases"]
        },
        "counts": dict(bundle["counts"]),
        "case_channel_counts": {
            case["case_id"]: {
                "timeline_entries": case["counts"]["timeline_entries"],
                "dialogue_bubbles": case["counts"]["dialogue_bubbles"],
                "host_records": case["counts"]["host_records"],
            }
            for case in bundle["cases"]
        },
        "replay_counts": replay_counts,
        "temporary_sqlite_restart_recovery": restart_matches,
        "temporary_sqlite_integrity": {
            "status": integrity["status"],
            "case_count": integrity["case_count"],
            "audit_event_count": integrity["audit_event_count"],
            "timeline_entry_count": integrity["timeline_entry_count"],
            "dialogue_bubble_count": integrity["dialogue_bubble_count"],
            "host_record_count": integrity["host_record_count"],
            "executes_agents": False,
            "external_model_calls": 0,
        },
        "temporary_database_deleted": True,
        "real_model_output": False,
        "offline_controlled_expression_fixture": True,
        "scripted_reviewer_judges_semantics": False,
        "external_model_calls": 0,
        "api_key_access": False,
        "network_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
        "simulation_only": True,
    }
    summary["artifact_sha256"] = canonical_sha256(summary)
    return bundle, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args(argv)
    bundle, summary = run_all()
    if not args.summary_only:
        _write(args.output_dir / "development-run-v36.json", bundle)
    _write(args.output_dir / "demo-summary-v36.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["SUMMARY_SCHEMA", "run_all"]
