"""Freeze and run the selected v6 branch exactly once."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(HERE))

from atomic_memory import AtomicMemoryRecord, load_atomic_records
from experiment import (
    METHOD_CLAIM_MULTIQUERY_SCOPE,
    _network_disabled,
    _run_claim_multiquery,
    _summary,
    load_dataset,
)
from hybrid_recall import DEFAULT_RECALL_LIMIT, HybridRetriever
from local_reranker import load_local_retrieval_provider
from profile_fields import SCENE
from verification import V6_EVIDENCE_ACCEPT_SCORE


FRESH_VERSION = "atomic-scope-fresh-v6"
FRESH_PURPOSE = "atomic_scope_fresh_validation_once_v6"
DEFAULT_DATASET = HERE / "cases" / "atomic_scope_fresh_v6_once.json"
DEFAULT_FREEZE = HERE / "artifacts" / "atomic-scope-fresh-v6-freeze.json"
DEFAULT_OUTPUT = HERE / "artifacts" / "atomic-scope-fresh-v6-once.json"
CODE_FILES = (
    PROTOTYPE / "profile_fields.py",
    PROTOTYPE / "retrieval.py",
    PROTOTYPE / "local_embedding.py",
    PROTOTYPE / "local_reranker.py",
    HERE / "atomic_memory.py",
    HERE / "hybrid_recall.py",
    HERE / "verification.py",
    HERE / "experiment.py",
    Path(__file__).resolve(),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _hashes(paths: tuple[Path, ...]) -> dict[str, str]:
    return {
        str(path.relative_to(HERE.parents[2])).replace("\\", "/"): _sha256(path)
        for path in paths
    }


def freeze(dataset_path: Path, output_path: Path) -> dict:
    if output_path.exists():
        raise FileExistsError(f"v6 freeze already exists: {output_path}")
    data = load_dataset(
        dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    manifest = {
        "format": "atomic-scope-fresh-v6-freeze-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "one_shot": True,
        "synthetic_only": True,
        "selected_method": METHOD_CLAIM_MULTIQUERY_SCOPE,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": data["version"],
        "entry_source": str(data["_entry_source_path"]),
        "entry_source_sha256": _sha256(data["_entry_source_path"]),
        "code_files": _hashes(CODE_FILES),
        "models": {
            "embedding": "Qwen3-Embedding-0.6B",
            "claim_verifier": "Qwen3-Reranker-0.6B",
            "lettuce_detect": "not_run: package and local model unavailable",
        },
        "parameters": {
            "recall_limit": DEFAULT_RECALL_LIMIT,
            "evidence_accept_score": V6_EVIDENCE_ACCEPT_SCORE,
            "lexical": "Chinese unigrams and bigrams plus ASCII runs",
            "query_set": "question plus answer claims",
            "scope_policy": (
                "explicit exclusive scope terms must occur in question or claim"
            ),
        },
        "run_policy": "execute once; do not tune on this dataset",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _load_freeze(freeze_path: Path, dataset_path: Path) -> tuple[dict, dict]:
    manifest = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "atomic-scope-fresh-v6-freeze-v1":
        raise ValueError("invalid v6 freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("v6 freeze is not one-shot")
    if manifest.get("selected_method") != METHOD_CLAIM_MULTIQUERY_SCOPE:
        raise ValueError("v6 freeze selected an unexpected method")
    if manifest.get("dataset_sha256") != _sha256(dataset_path):
        raise ValueError("fresh v6 dataset changed after freezing")
    if manifest.get("code_files") != _hashes(CODE_FILES):
        raise ValueError("v6 code changed after freezing")
    data = load_dataset(
        dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    if manifest.get("entry_source_sha256") != _sha256(data["_entry_source_path"]):
        raise ValueError("v6 entry source changed after freezing")
    return manifest, data


def run(
    dataset_path: Path,
    freeze_path: Path,
    output_path: Path,
    *,
    embedding_model_dir: Path | None = None,
    reranker_model_dir: Path | None = None,
) -> dict:
    if output_path.exists():
        raise FileExistsError(
            "the v6 one-shot output already exists; do not run it again"
        )
    manifest, data = _load_freeze(freeze_path, dataset_path)
    source_scope = "仅原子范围 v6 冻结后一次性复验"
    records: list[AtomicMemoryRecord] = load_atomic_records(data["entries"])
    records_by_id = {record.id: record for record in records}
    entries = [record.to_entry(source_scope=source_scope) for record in records]
    with _network_disabled():
        provider = load_local_retrieval_provider(
            embedding_model_dir,
            reranker_model_dir,
        )
        retriever = HybridRetriever(
            entries,
            provider,
            recall_limit=manifest["parameters"]["recall_limit"],
        )
        started = time.perf_counter()
        case_rows = []
        for case in data["cases"]:
            trace, outcome = _run_claim_multiquery(
                retriever,
                entries,
                case,
                provider,
                records_by_id,
                enforce_scope=True,
            )
            outcome["id"] = case["id"]
            outcome["question"] = case["question"]
            outcome["trace"] = trace
            case_rows.append(outcome)
        elapsed = time.perf_counter() - started
    summary = _summary(case_rows, elapsed)
    report = {
        "format": "atomic-scope-fresh-v6-report-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "date": date.today().isoformat(),
        "synthetic_only": True,
        "purpose": FRESH_PURPOSE,
        "selected_method": METHOD_CLAIM_MULTIQUERY_SCOPE,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "freeze_sha256": _sha256(freeze_path),
        "entry_source_sha256": manifest["entry_source_sha256"],
        "runtime": {
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "summary": summary,
        "cases": case_rows,
        "limitations": [
            "This is one synthetic one-shot recall and scope-validation run.",
            "Answer claims are supplied by the synthetic case for component diagnosis.",
            "It does not establish end-to-end claim generation, naturalness, or personal similarity.",
            "The fresh question set is retired after this run and must not be used for tuning.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    freeze_parser = subparsers.add_parser("freeze")
    freeze_parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    freeze_parser.add_argument("--output", type=Path, default=DEFAULT_FREEZE)
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    run_parser.add_argument("--freeze", type=Path, default=DEFAULT_FREEZE)
    run_parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    run_parser.add_argument("--embedding-model", type=Path)
    run_parser.add_argument("--reranker-model", type=Path)
    args = parser.parse_args(argv)
    if args.command == "freeze":
        manifest = freeze(args.dataset.resolve(), args.output.resolve())
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    report = run(
        args.dataset.resolve(),
        args.freeze.resolve(),
        args.output.resolve(),
        embedding_model_dir=args.embedding_model,
        reranker_model_dir=args.reranker_model,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
