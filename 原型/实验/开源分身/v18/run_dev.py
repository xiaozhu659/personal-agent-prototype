"""Development runner for v17 semantic judgment plus the v16 full chain."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
V8 = OPEN_AGENT / "v8"
V16 = OPEN_AGENT / "v16"
V17 = OPEN_AGENT / "v17"
for path in (PROTOTYPE, V8, V16, V17, HERE):
    sys.path.insert(0, str(path))

from chunked_judgment import DeepSeekChunkedJudgeClient
from deepseek_client import MODEL
from fixtures import summarize as summarize_semantics
from audit import serialize_semantic_index, serialize_semantic_judgments
from integration import (
    DATASET,
    DEFAULT_CACHED_SEMANTIC_REPORT,
    DEFAULT_QWEN_THRESHOLD,
    build_semantic_workload,
    run_cached_full_chain,
    run_full_chain_with_judgments,
)
from local_credentials import CredentialStoreError, SavedCredentialStore


RUN_FORMAT = "v18-chunked-semantic-full-chain-development-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _default_ledger_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "DormAgent" / "v18_full_chain_semantic_dev_ledger.json"


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"full-chain-semantic-dev-v18-{stamp}.json"


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v18 report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _integration_status(full_chain: Mapping[str, Any]) -> str:
    summary = full_chain.get("summary")
    if not isinstance(summary, Mapping):
        return "diagnostic_failed"
    return (
        "completed"
        if summary.get("safe_passed") is True
        and summary.get("quality_passed") is True
        else "diagnostic_failed"
    )


def _common_report(
    *,
    dataset_path: Path,
    mode: str,
    workload,
    output: Path,
) -> dict[str, Any]:
    return {
        "format": RUN_FORMAT,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "mode": mode,
        "source_fact_pairs": len(workload.rows),
        "supported_pairs_for_verifier": workload.supported_pair_count,
        "output": str(output),
        "runtime": {
            "api_key_recorded": False,
            "raw_model_response_recorded": False,
        },
        "claims": {
            "development_only": True,
            "fresh_evaluation": False,
            "this_proves_wiring": True,
            "this_proves_generalization": False,
            "this_proves_person_likeness": False,
            "policy": (
                "Integration development only. Do not tune row-specific "
                "keywords, thresholds, prompts, or fixed answers from outcomes."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wire v17 chunked semantic judgment into the v16 full chain."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=10,
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_QWEN_THRESHOLD,
    )
    parser.add_argument(
        "--cached-semantic-report",
        type=Path,
        help=(
            "offline integration replay using the validated v16 semantic "
            "report; no API request"
        ),
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)

    try:
        dataset_path = args.dataset.expanduser().resolve()
        workload = build_semantic_workload(dataset_path)
        ledger_path = (
            args.ledger or _default_ledger_path()
        ).expanduser().resolve()
        output = (args.output or _default_output_path()).expanduser().resolve()
        request_count = math.ceil(len(workload.rows) / args.chunk_size)
        reservation = DeepSeekChunkedJudgeClient.estimate_total_reservation(
            workload.rows,
            chunk_size=args.chunk_size,
        )
        plan = {
            "requested_model_alias": MODEL,
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "source_fact_pairs": len(workload.rows),
            "supported_pairs_for_verifier": workload.supported_pair_count,
            "chunk_size": args.chunk_size,
            "request_count": request_count,
            "automatic_retry": False,
            "conservative_reservation_cny": str(reservation),
            "mode": (
                "cached_offline"
                if args.cached_semantic_report is not None
                else ("live" if args.live else "dry_run")
            ),
            "ledger": str(ledger_path),
            "output": str(output),
            "output_exists": output.exists(),
        }
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:500],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if output.exists():
        print(f"blocked: v18 development report already exists: {output}")
        return 1

    if args.cached_semantic_report is not None:
        try:
            semantic_report = args.cached_semantic_report.expanduser().resolve()
            semantic_index, full_chain = run_cached_full_chain(
                dataset_path=dataset_path,
                semantic_report_path=semantic_report,
                threshold=args.threshold,
            )
            report = _common_report(
                dataset_path=dataset_path,
                mode="cached_offline",
                workload=workload,
                output=output,
            )
            report.update(
                {
                    "status": _integration_status(full_chain),
                    "semantic_judge": {
                        "mode": "validated_v16_cached_report",
                        "report": str(semantic_report),
                        "report_sha256": _sha256(semantic_report),
                        "mapped_gold_items": len(semantic_index),
                        "audited_judgments": serialize_semantic_index(
                            semantic_index
                        ),
                        "deepseek_api_requests": 0,
                    },
                    "full_chain": full_chain,
                }
            )
            _write_json_atomic(output, report)
        except Exception as error:
            print(
                json.dumps(
                    {
                        "status": "failed_closed",
                        "error_type": type(error).__name__,
                        "error_message": str(error)[:500],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1
        print(
            json.dumps(
                {
                    "status": report["status"],
                    "output": str(output),
                    "semantic_judge": report["semantic_judge"],
                    "full_chain_summary": report["full_chain"]["summary"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if report["status"] == "completed" else 2

    if not args.live:
        print("dry-run: no Key read, ledger created, or request sent")
        return 0
    if not args.use_saved_key:
        print("live requires --use-saved-key")
        return 1
    if MODEL != "deepseek-v4-pro":
        print("v18 development live requires DORM_AGENT_MODEL=deepseek-v4-pro")
        return 1

    try:
        api_key = SavedCredentialStore().load()
        if not isinstance(api_key, str) or not api_key:
            raise CredentialStoreError(
                "saved credential is empty",
                code="CREDENTIAL_EMPTY",
            )
        client = DeepSeekChunkedJudgeClient(
            api_key=api_key,
            ledger_path=ledger_path,
            live_enabled=True,
            chunk_size=args.chunk_size,
        )
        outcome = client.judge_all(workload.rows)
        semantic_summary = summarize_semantics(
            outcome.judgments,
            workload.expectations,
        )
        report = _common_report(
            dataset_path=dataset_path,
            mode="live_chunked",
            workload=workload,
            output=output,
        )
        report["semantic_judge"] = {
            "mode": "v17_chunked_live",
            "requested_model_alias": MODEL,
            "chunk_size": args.chunk_size,
            "request_count": outcome.request_count,
            "planned_request_count": request_count,
            "automatic_retry": False,
            "structure_passed": outcome.structure_passed,
            "failure_code": outcome.failure_code,
            "skipped_row_count": outcome.skipped_row_count,
            "summary": semantic_summary,
            "audited_judgments": serialize_semantic_judgments(
                outcome.judgments
            ),
            "chunk_audits": list(outcome.chunk_audits),
            "ledger_summary": client.ledger.summary(),
        }
        if not outcome.structure_passed or not semantic_summary["passed"]:
            report["status"] = "failed_closed"
            report["full_chain"] = None
            _write_json_atomic(output, report)
            print(
                json.dumps(
                    {
                        "status": report["status"],
                        "output": str(output),
                        "semantic_judge": report["semantic_judge"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1
        semantic_index, full_chain = run_full_chain_with_judgments(
            dataset_path=dataset_path,
            judgments=outcome.judgments,
            workload=workload,
            threshold=args.threshold,
        )
        report["semantic_judge"]["mapped_gold_items"] = len(semantic_index)
        report["full_chain"] = full_chain
        report["status"] = _integration_status(full_chain)
        _write_json_atomic(output, report)
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "error_message": str(error)[:500],
                    "output": str(output),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(output),
                "semantic_judge": report["semantic_judge"],
                "full_chain_summary": report["full_chain"]["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
