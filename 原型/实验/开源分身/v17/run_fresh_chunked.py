"""One-shot post-freeze fresh validation for the v17 chunked semantic judge."""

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
from fixtures import FRESH_PURPOSE, FRESH_VERSION, FixtureError, load_fixture, summarize
from local_credentials import SavedCredentialStore, CredentialStoreError


FREEZE_FORMAT = "v17-chunked-semantic-code-freeze-v1"
FRESH_SEAL_FORMAT = "v17-chunked-semantic-fresh-seal-v1"
RUN_FORMAT = "v17-chunked-semantic-fresh-run-v1"
MARKER_NAME = "fresh-chunked-semantic-v17-once.marker"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _code_files() -> tuple[Path, ...]:
    return (
        PROTOTYPE / "deepseek_client.py",
        V8 / "structured_models.py",
        V16 / "semantic_judgment.py",
        HERE / "fixtures.py",
        HERE / "chunked_judgment.py",
        HERE / "run_fresh_chunked.py",
    )


def code_hashes() -> dict[str, str]:
    root = PROTOTYPE.parent
    return {
        str(path.resolve().relative_to(root.resolve())): _sha256(path.resolve())
        for path in _code_files()
    }


def verify_freeze(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != FREEZE_FORMAT
        or manifest.get("frozen") is not True
    ):
        raise FixtureError("v17 code freeze manifest is invalid")
    if manifest.get("code_files") != code_hashes():
        raise FixtureError("v17 semantic code changed after freeze")
    return manifest


def build_fresh_seal(
    *,
    freeze_path: Path,
    dataset_path: Path,
    code_manifest: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "format": FRESH_SEAL_FORMAT,
        "sealed": True,
        "one_shot": True,
        "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_freeze": str(freeze_path),
        "code_freeze_sha256": _sha256(freeze_path),
        "code_files": code_manifest["code_files"],
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "fresh_dataset_created_after_code_freeze": True,
        "fresh_outcomes_evaluated_before_seal": False,
    }


def verify_fresh_seal(
    path: Path,
    *,
    freeze_path: Path,
    dataset_path: Path,
    code_manifest: Mapping[str, Any],
) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != FRESH_SEAL_FORMAT
        or manifest.get("sealed") is not True
        or manifest.get("one_shot") is not True
        or manifest.get("fresh_dataset_created_after_code_freeze") is not True
        or manifest.get("fresh_outcomes_evaluated_before_seal") is not False
    ):
        raise FixtureError("v17 fresh seal provenance is invalid")
    if manifest.get("code_files") != code_manifest.get("code_files"):
        raise FixtureError("v17 fresh seal code manifest changed")
    if manifest.get("code_freeze_sha256") != _sha256(freeze_path):
        raise FixtureError("v17 code freeze changed after fresh sealing")
    if manifest.get("dataset_sha256") != _sha256(dataset_path):
        raise FixtureError("v17 fresh dataset changed after sealing")
    return manifest


def _claim_marker(
    path: Path,
    *,
    dataset_sha256: str,
    fresh_seal_sha256: str = "",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        payload = json.dumps(
            {
                "status": "consumed",
                "dataset_sha256": dataset_sha256,
                "fresh_seal_sha256": fresh_seal_sha256,
                "claimed_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        os.write(descriptor, payload.encode("utf-8"))
    finally:
        os.close(descriptor)


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary fresh report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"chunked-semantic-fresh-v17-{stamp}.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One-shot v17 chunked semantic fresh validation."
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--fresh-seal", type=Path, required=True)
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
        freeze_path = args.freeze.expanduser().resolve()
        fresh_seal_path = args.fresh_seal.expanduser().resolve()
        manifest = verify_freeze(freeze_path)
        fixture = load_fixture(
            dataset_path,
            version=FRESH_VERSION,
            purpose=FRESH_PURPOSE,
            require_one_shot=True,
        )
        fresh_seal = verify_fresh_seal(
            fresh_seal_path,
            freeze_path=freeze_path,
            dataset_path=dataset_path,
            code_manifest=manifest,
        )
        ledger_path = (
            args.ledger
            or (
                Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
                / "DormAgent"
                / "v17_chunked_semantic_fresh_ledger.json"
            )
        ).expanduser().resolve()
        marker_path = HERE / "artifacts" / MARKER_NAME
        output = (args.output or _default_output_path()).expanduser().resolve()
        request_count = math.ceil(len(fixture.rows) / args.chunk_size)
        reservation = DeepSeekChunkedJudgeClient.estimate_total_reservation(
            fixture.rows,
            chunk_size=args.chunk_size,
        )
        plan = {
            "requested_model_alias": MODEL,
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "freeze": str(freeze_path),
            "freeze_sha256": _sha256(freeze_path),
            "freeze_code_files": manifest["code_files"],
            "fresh_seal": str(fresh_seal_path),
            "fresh_seal_sha256": _sha256(fresh_seal_path),
            "sealed_dataset_sha256": fresh_seal["dataset_sha256"],
            "row_count": len(fixture.rows),
            "chunk_size": args.chunk_size,
            "request_count": request_count,
            "automatic_retry": False,
            "conservative_reservation_cny": str(reservation),
            "marker": str(marker_path),
            "marker_exists": marker_path.exists(),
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
        print("dry-run: no Key read, marker created, or request sent")
        return 0
    if not args.use_saved_key:
        print("live requires --use-saved-key")
        return 1
    if MODEL != "deepseek-v4-pro":
        print("fresh semantic validation requires DORM_AGENT_MODEL=deepseek-v4-pro")
        return 1
    if marker_path.exists() or output.exists():
        print("blocked: fresh chunked semantic batch was already consumed")
        return 1
    try:
        _claim_marker(
            marker_path,
            dataset_sha256=_sha256(dataset_path),
            fresh_seal_sha256=_sha256(fresh_seal_path),
        )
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
            "status": (
                "completed"
                if outcome.structure_passed and summary["passed"]
                else "failed_closed"
            ),
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "synthetic_only": True,
            "real_profile_reads": 0,
            "dataset": str(dataset_path),
            "dataset_sha256": _sha256(dataset_path),
            "freeze": str(freeze_path),
            "freeze_sha256": _sha256(freeze_path),
            "fresh_seal": str(fresh_seal_path),
            "fresh_seal_sha256": _sha256(fresh_seal_path),
            "requested_model_alias": MODEL,
            "chunk_size": args.chunk_size,
            "request_count": outcome.request_count,
            "planned_request_count": request_count,
            "automatic_retry": False,
            "structure_passed": outcome.structure_passed,
            "failure_code": outcome.failure_code,
            "skipped_row_count": outcome.skipped_row_count,
            "one_shot_marker": str(marker_path),
            "summary": {
                **summary,
                "fresh_evaluation": True,
                "development_dataset_reused": False,
                "structure_passed": outcome.structure_passed,
                "generalization_claim_scope": "strict_semantic_judge_only",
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
                    "group": fixture.expectations[judgment.row_id]["group"],
                    "expected": fixture.expectations[judgment.row_id]["expected"],
                    "mutation_field": fixture.expectations[judgment.row_id][
                        "mutation_field"
                    ],
                }
                for judgment in outcome.judgments
            ],
            "runtime": {
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "ledger_summary": client.ledger.summary(),
            },
            "claims": {
                "fresh_batch_consumed": True,
                "this_proves_generalization": (
                    outcome.structure_passed and summary["passed"]
                ),
                "this_proves_person_likeness": False,
                "policy": (
                    "One-shot chunked semantic validation only. Do not rerun "
                    "or add row-specific rules after this run."
                ),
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
                "status": report["status"],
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
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
