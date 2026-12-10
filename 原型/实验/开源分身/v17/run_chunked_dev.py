"""Run the v17 chunked semantic judge on the independent development fixture."""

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
V16 = OPEN_AGENT / "v16"
V8 = OPEN_AGENT / "v8"
for path in (PROTOTYPE, V8, V16, HERE):
    sys.path.insert(0, str(path))

from chunked_judgment import (
    DEFAULT_CHUNK_SIZE,
    DeepSeekChunkedJudgeClient,
)
from deepseek_client import MODEL
from fixtures import DEV_PURPOSE, DEV_VERSION, load_fixture, summarize
from local_credentials import CredentialStoreError, SavedCredentialStore


RUN_FORMAT = "v17-chunked-semantic-development-run-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _default_ledger_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "DormAgent" / "v17_chunked_semantic_dev_ledger.json"


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"chunked-semantic-dev-v17-{stamp}.json"


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary development report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run v17 chunked semantic development validation."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=HERE / "cases" / "chunked_semantic_dev_v17.json",
    )
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)

    try:
        dataset_path = args.dataset.expanduser().resolve()
        fixture = load_fixture(
            dataset_path,
            version=DEV_VERSION,
            purpose=DEV_PURPOSE,
            require_one_shot=False,
        )
        ledger_path = (
            args.ledger or _default_ledger_path()
        ).expanduser().resolve()
        request_count = math.ceil(len(fixture.rows) / args.chunk_size)
        reservation = DeepSeekChunkedJudgeClient.estimate_total_reservation(
            fixture.rows,
            chunk_size=args.chunk_size,
        )
        output = (args.output or _default_output_path()).expanduser().resolve()
        plan = {
            "requested_model_alias": MODEL,
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "ledger": str(ledger_path),
            "row_count": len(fixture.rows),
            "chunk_size": args.chunk_size,
            "request_count": request_count,
            "automatic_retry": False,
            "conservative_reservation_cny": str(reservation),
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
    if not args.live:
        print("dry-run: no Key read, ledger created, or request sent")
        return 0
    if not args.use_saved_key:
        print("live requires --use-saved-key")
        return 1
    if output.exists():
        print(f"blocked: development report already exists: {output}")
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
        outcome = client.judge_all(fixture.rows)
        summary = summarize(outcome.judgments, fixture.expectations)
        report = {
            "format": RUN_FORMAT,
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "synthetic_only": True,
            "real_profile_reads": 0,
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "requested_model_alias": MODEL,
            "chunk_size": args.chunk_size,
            "request_count": outcome.request_count,
            "planned_request_count": request_count,
            "automatic_retry": False,
            "structure_passed": outcome.structure_passed,
            "failure_code": outcome.failure_code,
            "skipped_row_count": outcome.skipped_row_count,
            "summary": {
                **summary,
                "structure_passed": outcome.structure_passed,
                "diagnostic_only": True,
                "fresh_evaluation": False,
            },
            "chunk_audits": list(outcome.chunk_audits),
            "items": [
                {
                    "id": judgment.row_id,
                    "verdict": judgment.verdict,
                    "mismatched_fields": list(judgment.mismatched_fields),
                    "support_quote": judgment.support_quote,
                    "reason": judgment.reason,
                    "accepted": judgment.supported,
                }
                for judgment in outcome.judgments
            ],
            "runtime": {
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "ledger_summary": client.ledger.summary(),
            },
            "claims": {
                "development_only": True,
                "this_proves_generalization": False,
                "this_proves_person_likeness": False,
            },
        }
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
                "status": "completed" if report["structure_passed"] else "failed_closed",
                "output": str(output),
                "summary": report["summary"],
                "failure_code": report["failure_code"],
                "chunk_audits": report["chunk_audits"],
                "ledger_summary": report["runtime"]["ledger_summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["structure_passed"] and report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
