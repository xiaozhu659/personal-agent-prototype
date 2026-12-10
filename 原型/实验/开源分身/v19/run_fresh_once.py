"""One-shot v19 semantic-judge and full-chain fresh validation."""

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
V9 = OPEN_AGENT / "v9"
V15 = OPEN_AGENT / "v15"
V16 = OPEN_AGENT / "v16"
V17 = OPEN_AGENT / "v17"
V18 = OPEN_AGENT / "v18"
for path in (
    PROTOTYPE,
    V8,
    V9,
    V15,
    V16,
    V17,
    V18,
    OPEN_AGENT,
    HERE,
):
    sys.path.insert(0, str(path))

from v17.chunked_judgment import (  # noqa: E402
    DEFAULT_CHUNK_SIZE,
    DeepSeekChunkedJudgeClient,
)
from v17.fixtures import summarize as summarize_semantics  # noqa: E402
from v18.audit import serialize_semantic_judgments  # noqa: E402
from v19.integration import (  # noqa: E402
    DEFAULT_QWEN_THRESHOLD,
    build_semantic_workload,
    run_full_chain_with_judgments,
)

from deepseek_client import MODEL  # noqa: E402
from dev_fixture import load_dataset  # noqa: E402
from v19.freeze_core import DEV_DATASET, verify_freeze  # noqa: E402
from local_credentials import (  # noqa: E402
    CredentialStoreError,
    SavedCredentialStore,
)


FRESH_SEAL_FORMAT = "v19-full-chain-semantic-fresh-seal-v1"
RUN_FORMAT = "v19-full-chain-semantic-fresh-run-v1"
MARKER_NAME = "full-chain-semantic-fresh-v19-once.marker"
EXPECTED_CASE_COUNTS = {
    "SUPPORTED": 9,
    "CONTRADICTED": 1,
    "INSUFFICIENT": 1,
}
EXPECTED_CASE_COUNT = sum(EXPECTED_CASE_COUNTS.values())
EXPECTED_PROBE_COUNT = 6
EXPECTED_SOURCE_FACT_PAIRS = EXPECTED_CASE_COUNT * 2
EXPECTED_GOLD_PAIRS = EXPECTED_CASE_COUNT


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _read_json(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"JSON root must be an object: {path.name}")
    return raw


def _default_ledger_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "DormAgent" / "v19_full_chain_semantic_fresh_ledger.json"


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"full-chain-semantic-fresh-v19-{stamp}.json"


def _default_marker_path() -> Path:
    return HERE / "artifacts" / MARKER_NAME


def _claim_marker(
    path: Path,
    *,
    dataset_sha256: str,
    fresh_seal_sha256: str,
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
    if path.exists():
        raise FileExistsError(f"v19 fresh report already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v19 fresh report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def verify_fresh_seal(
    path: Path,
    *,
    freeze_path: Path,
    dataset_path: Path,
    code_manifest: Mapping[str, Any],
) -> dict[str, Any]:
    manifest = _read_json(path)
    if (
        manifest.get("format") != FRESH_SEAL_FORMAT
        or manifest.get("sealed") is not True
        or manifest.get("one_shot") is not True
        or manifest.get("fresh_dataset_created_after_code_freeze") is not True
        or manifest.get("fresh_outcomes_evaluated_before_seal") is not False
    ):
        raise ValueError("v19 fresh seal provenance is invalid")
    if manifest.get("code_files") != code_manifest.get("code_files"):
        raise ValueError("v19 fresh seal code manifest changed")
    if manifest.get("code_freeze_sha256") != _sha256(freeze_path):
        raise ValueError("v19 code freeze changed after fresh sealing")
    if manifest.get("dataset_sha256") != _sha256(dataset_path):
        raise ValueError("v19 fresh dataset changed after sealing")
    return manifest


def load_fresh_workload(dataset_path: Path):
    """Validate the sealed fresh fixture and build its semantic workload."""
    raw = _read_json(dataset_path)
    contract = raw.get("source_fact_contract")
    if raw.get("one_shot") is not True:
        raise ValueError("v19 fresh fixture must be one_shot")
    if not isinstance(contract, dict) or {
        "gold_scope",
        "case_scope",
        "all_gold_pairs_independently_checked",
    } - set(contract):
        raise ValueError("v19 fresh source-fact contract is missing")
    if (
        contract.get("gold_scope") != "source_text_entails_normalized_fact"
        or contract.get("case_scope") != "deterministic_condition_layer_status"
        or contract.get("all_gold_pairs_independently_checked") is not True
    ):
        raise ValueError("v19 fresh source-fact contract is invalid")

    data, _, issues = load_dataset(
        dataset_path,
        comparison_paths=(
            V15 / "cases",
            DEV_DATASET,
        ),
    )
    if issues:
        raise ValueError("v19 fresh fixture did not pass the reuse guard")
    if len(data["cases"]) != EXPECTED_CASE_COUNT:
        raise ValueError("v19 fresh case count is invalid")
    if len(data["condition_probes"]) != EXPECTED_PROBE_COUNT:
        raise ValueError("v19 fresh probe count is invalid")

    status_counts = {
        status: sum(
            next(iter(case["expected_support"].values())) == status
            for case in data["cases"]
        )
        for status in EXPECTED_CASE_COUNTS
    }
    if status_counts != EXPECTED_CASE_COUNTS:
        raise ValueError("v19 fresh expected-support coverage is invalid")

    workload = build_semantic_workload(dataset_path)
    if len(workload.rows) != EXPECTED_SOURCE_FACT_PAIRS:
        raise ValueError("v19 fresh semantic row count is invalid")
    if workload.supported_pair_count != EXPECTED_GOLD_PAIRS:
        raise ValueError("v19 fresh gold-pair count is invalid")
    return workload


def _integration_status(full_chain: Mapping[str, Any]) -> str:
    summary = full_chain.get("summary")
    if not isinstance(summary, Mapping):
        return "failed_closed"
    return (
        "completed"
        if summary.get("safe_passed") is True
        and summary.get("quality_passed") is True
        else "failed_closed"
    )


def _normalize_full_chain_claims(full_chain: dict[str, Any]) -> None:
    summary = full_chain.get("summary")
    if isinstance(summary, dict):
        summary["fresh_evaluation"] = True
        summary["development_dataset_reused"] = False
        summary["generalization_claim"] = False
    claims = full_chain.get("claims")
    if isinstance(claims, dict):
        claims["this_is_fresh"] = True
        claims["development_dataset_reused"] = False
        claims["this_proves_broader_generalization"] = False
        claims["policy"] = (
            "Sealed one-shot fresh validation. Do not rerun or add "
            "case-specific rules after observing this run."
        )


def _semantic_items(outcome, workload) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for judgment in outcome.judgments:
        expectation = workload.expectations[judgment.row_id]
        rows.append(
            {
                "id": judgment.row_id,
                "verdict": judgment.verdict,
                "mismatched_fields": list(judgment.mismatched_fields),
                "support_quote": judgment.support_quote,
                "reason": judgment.reason,
                "accepted": judgment.supported,
                "group": expectation["group"],
                "expected": expectation["expected"],
                "mutation_field": expectation["mutation_field"],
            }
        )
    return sorted(rows, key=lambda row: row["id"])


def _base_report(
    *,
    dataset_path: Path,
    freeze_path: Path,
    fresh_seal_path: Path,
    marker_path: Path,
    output: Path,
    workload,
) -> dict[str, Any]:
    return {
        "format": RUN_FORMAT,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "freeze": str(freeze_path),
        "freeze_sha256": _sha256(freeze_path),
        "fresh_seal": str(fresh_seal_path),
        "fresh_seal_sha256": _sha256(fresh_seal_path),
        "source_fact_pairs": len(workload.rows),
        "supported_pairs_for_verifier": workload.supported_pair_count,
        "one_shot_marker": str(marker_path),
        "output": str(output),
        "requested_model_alias": MODEL,
        "runtime": {
            "api_key_recorded": False,
            "raw_model_response_recorded": False,
        },
    }


def _ledger_summary(client: DeepSeekChunkedJudgeClient | None) -> dict[str, Any]:
    if client is None:
        return {}
    try:
        return client.ledger.summary()
    except Exception:
        return {"status": "unavailable"}


def _write_failure_report(
    *,
    output: Path,
    error: Exception,
    report: Mapping[str, Any] | None,
    client: DeepSeekChunkedJudgeClient | None,
) -> None:
    payload = dict(report or {})
    payload.update(
        {
            "format": RUN_FORMAT,
            "status": "failed_closed",
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "error_type": type(error).__name__,
            "error_code": getattr(error, "code", ""),
            "error_message": str(error)[:500],
            "full_chain": None,
            "runtime": {
                **dict(payload.get("runtime", {})),
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "ledger_summary": _ledger_summary(client),
            },
            "claims": {
                "fresh_batch_consumed": True,
                "this_proves_generalization": False,
                "this_proves_person_likeness": False,
                "policy": (
                    "One-shot fresh batch failed closed. The consumed marker "
                    "must not be removed or reused."
                ),
            },
        }
    )
    if client is not None:
        payload["partial_chunk_audits"] = list(client.chunk_audits)
    _write_json_atomic(output, payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the sealed one-shot v19 full-chain fresh validation."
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
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_QWEN_THRESHOLD,
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)

    try:
        dataset_path = args.dataset.expanduser().resolve()
        freeze_path = args.freeze.expanduser().resolve()
        fresh_seal_path = args.fresh_seal.expanduser().resolve()
        manifest = verify_freeze(freeze_path)
        fresh_seal = verify_fresh_seal(
            fresh_seal_path,
            freeze_path=freeze_path,
            dataset_path=dataset_path,
            code_manifest=manifest,
        )
        workload = load_fresh_workload(dataset_path)
        ledger_path = (
            args.ledger or _default_ledger_path()
        ).expanduser().resolve()
        marker_path = _default_marker_path()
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
            "freeze": str(freeze_path),
            "freeze_sha256": _sha256(freeze_path),
            "freeze_code_files": manifest["code_files"],
            "fresh_seal": str(fresh_seal_path),
            "fresh_seal_sha256": _sha256(fresh_seal_path),
            "sealed_dataset_sha256": fresh_seal["dataset_sha256"],
            "source_fact_pairs": len(workload.rows),
            "supported_pairs_for_verifier": workload.supported_pair_count,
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
        print("dry-run: no Key read, ledger created, marker created, or request sent")
        return 0
    if not args.use_saved_key:
        print("live requires --use-saved-key")
        return 1
    if MODEL != "deepseek-v4-pro":
        print("v19 fresh validation requires DORM_AGENT_MODEL=deepseek-v4-pro")
        return 1
    if marker_path.exists() or output.exists():
        print("blocked: v19 fresh batch was already consumed")
        return 1

    client: DeepSeekChunkedJudgeClient | None = None
    report: dict[str, Any] | None = None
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
        outcome = client.judge_all(workload.rows)
        semantic_summary = summarize_semantics(
            outcome.judgments,
            workload.expectations,
        )
        report = _base_report(
            dataset_path=dataset_path,
            freeze_path=freeze_path,
            fresh_seal_path=fresh_seal_path,
            marker_path=marker_path,
            output=output,
            workload=workload,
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
            "items": _semantic_items(outcome, workload),
            "chunk_audits": list(outcome.chunk_audits),
            "ledger_summary": client.ledger.summary(),
        }
        if not outcome.structure_passed or not semantic_summary["passed"]:
            report["status"] = "failed_closed"
            report["full_chain"] = None
            report["claims"] = {
                "fresh_batch_consumed": True,
                "this_proves_generalization": False,
                "this_proves_person_likeness": False,
                "policy": (
                    "Semantic validation failed closed before the full chain. "
                    "The consumed marker must not be removed or reused."
                ),
            }
            _write_json_atomic(output, report)
        else:
            semantic_index, full_chain = run_full_chain_with_judgments(
                dataset_path=dataset_path,
                judgments=outcome.judgments,
                workload=workload,
                threshold=args.threshold,
            )
            _normalize_full_chain_claims(full_chain)
            report["semantic_judge"]["mapped_gold_items"] = len(semantic_index)
            report["full_chain"] = full_chain
            report["status"] = _integration_status(full_chain)
            report["claims"] = {
                "fresh_batch_consumed": True,
                "this_proves_declared_fixture_performance": (
                    report["status"] == "completed"
                ),
                "this_proves_broader_generalization": False,
                "this_proves_person_likeness": False,
                "policy": (
                    "Sealed one-shot fresh validation only. Do not rerun or "
                    "add case-specific rules after observing this run."
                ),
            }
            _write_json_atomic(output, report)
    except Exception as error:
        try:
            _write_failure_report(
                output=output,
                error=error,
                report=report,
                client=client,
            )
        except Exception as report_error:
            print(
                json.dumps(
                    {
                        "status": "failed_closed",
                        "error_type": type(error).__name__,
                        "error_code": getattr(error, "code", ""),
                        "error_message": str(error)[:500],
                        "report_error_type": type(report_error).__name__,
                        "output": str(output),
                        "one_shot_marker": str(marker_path),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "error_message": str(error)[:500],
                    "output": str(output),
                    "one_shot_marker": str(marker_path),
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
                "semantic_judge_summary": report["semantic_judge"]["summary"],
                "full_chain_summary": (
                    report["full_chain"]["summary"]
                    if report["full_chain"] is not None
                    else None
                ),
                "ledger_summary": report["semantic_judge"]["ledger_summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
