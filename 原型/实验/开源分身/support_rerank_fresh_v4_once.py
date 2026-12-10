"""Freeze and run the one-shot v4 support-rerank validation.

The development set may be inspected repeatedly. This file intentionally
refuses to run when the output already exists, and refuses to run if any
production retrieval file or the fresh dataset changed after freezing.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import re
import socket
import sys
import time
import urllib.request


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(PROTOTYPE / "实验" / "长期记忆"))

from local_reranker import (
    CONDITION_APPLICABILITY_INSTRUCTION,
    LocalRetrievalProvider,
    load_local_retrieval_provider,
)
from profile_fields import Entry, SCENE
from retrieval import (
    CONDITION_ACCEPT_SCORE,
    SEMANTIC_RECALL_LIMIT,
    SUPPORT_ACCEPT_SCORE,
    search_entries_traced,
)


FRESH_DATASET = HERE / "cases" / "reranker_retrieval_fresh_v4_once.json"
PRODUCTION_FILES = (
    PROTOTYPE / "retrieval.py",
    PROTOTYPE / "local_reranker.py",
    PROTOTYPE / "local_embedding.py",
    PROTOTYPE / "profile_fields.py",
    Path(__file__).resolve(),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


@contextmanager
def _network_disabled():
    def blocked(*_args, **_kwargs):
        raise RuntimeError("network access is disabled for this experiment")

    originals = (
        socket.create_connection,
        socket.getaddrinfo,
        http.client.HTTPConnection.connect,
        urllib.request.urlopen,
    )
    socket.create_connection = blocked
    socket.getaddrinfo = blocked
    http.client.HTTPConnection.connect = blocked
    urllib.request.urlopen = blocked
    try:
        yield
    finally:
        (
            socket.create_connection,
            socket.getaddrinfo,
            http.client.HTTPConnection.connect,
            urllib.request.urlopen,
        ) = originals


def _load_dataset(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True:
        raise ValueError("fresh validation data must be synthetic-only")
    if data.get("purpose") != "reranker_fresh_validation_once":
        raise ValueError("fresh validation purpose is invalid")
    if data.get("version") != "reranker-fresh-v4":
        raise ValueError("fresh validation version is invalid")
    entries = data.get("entries")
    cases = data.get("cases")
    if not isinstance(entries, list) or not entries:
        raise ValueError("fresh validation entries are required")
    if not isinstance(cases, list) or not cases:
        raise ValueError("fresh validation cases are required")
    entry_ids = [row.get("id") for row in entries]
    case_ids = [row.get("id") for row in cases]
    if len(entry_ids) != len(set(entry_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"RFV4-E\d+", item)
        for item in entry_ids
    ):
        raise ValueError("fresh validation entry IDs are invalid")
    if len(case_ids) != len(set(case_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"RFV4-Q\d+", item)
        for item in case_ids
    ):
        raise ValueError("fresh validation case IDs are invalid")
    known_ids = set(entry_ids)
    for case in cases:
        expected = case.get("expected_ids")
        expected_gap = case.get("expected_gap_ids")
        if (
            not isinstance(expected, list)
            or not isinstance(expected_gap, list)
            or not set(expected).issubset(known_ids)
            or not set(expected_gap).issubset(known_ids)
            or set(expected) & set(expected_gap)
        ):
            raise ValueError("fresh validation expected IDs are invalid")
        if case.get("category") != "全部" or case.get("status") != "全部":
            raise ValueError("fresh validation gates must use all categories/statuses")
    return data


def _entry(row: dict) -> Entry:
    return Entry(
        id=row["id"],
        content=row["content"],
        category=row["category"],
        status=row["status"],
        source_type="合成资料",
        source_ref=row["id"],
        recorded_at="2026-12-07",
        scene=row["scene"],
        condition=row["condition"],
        confidence="中",
        sensitivity="低",
        last_confirmed_at="2026-12-07",
        source_scope="仅v4一次性全新复验",
    )


def _production_hashes() -> dict[str, str]:
    return {
        str(path.relative_to(PROTOTYPE)).replace("\\", "/"): _sha256(path)
        for path in PRODUCTION_FILES
    }


def freeze(dataset_path: Path, output_path: Path) -> dict:
    data = _load_dataset(dataset_path)
    if output_path.exists():
        raise FileExistsError(f"freeze file already exists: {output_path}")
    manifest = {
        "format": "support-rerank-fresh-v4-freeze-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": data["version"],
        "synthetic_only": True,
        "one_shot": True,
        "production_files": _production_hashes(),
        "models": {
            "embedding": "Qwen3-Embedding-0.6B",
            "support_reranker": "Qwen3-Reranker-0.6B",
            "condition_instruction": CONDITION_APPLICABILITY_INSTRUCTION,
        },
        "frozen_parameters": {
            "recall_limit": SEMANTIC_RECALL_LIMIT,
            "condition_accept_score": CONDITION_ACCEPT_SCORE,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
        },
        "run_policy": "execute once; do not tune on this set",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _load_freeze(freeze_path: Path, dataset_path: Path) -> dict:
    manifest = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "support-rerank-fresh-v4-freeze-v1":
        raise ValueError("invalid fresh freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("fresh freeze is not one-shot")
    if manifest.get("dataset_sha256") != _sha256(dataset_path):
        raise ValueError("fresh dataset changed after freezing")
    if manifest.get("dataset_version") != "reranker-fresh-v4":
        raise ValueError("fresh freeze uses another dataset version")
    if manifest.get("production_files") != _production_hashes():
        raise ValueError("production retrieval files changed after freezing")
    return manifest


def _trace_by_id(trace: list[dict]) -> dict[str, dict]:
    return {row["id"]: row for row in trace}


def _evaluate_case(case: dict, trace: list[dict]) -> dict:
    by_id = _trace_by_id(trace)
    expected = list(case["expected_ids"])
    expected_gap = list(case["expected_gap_ids"])
    expected_set = set(expected)
    expected_gap_set = set(expected_gap)

    def stage_ids(entry_ids: list[str], stages: set[str]) -> list[str]:
        return sorted(
            entry_id
            for entry_id in entry_ids
            if entry_id in by_id and by_id[entry_id]["stage"] in stages
        )

    gate_miss = stage_ids(expected, {"applicability_gate"})
    candidate_miss = [
        entry_id
        for entry_id in expected
        if entry_id in by_id
        and by_id[entry_id]["stage"] == "embedding_recall"
        and by_id[entry_id].get("cosine") is None
    ]
    support_miss = stage_ids(expected, {"support_rerank"})
    accepted = sorted(
        entry_id
        for entry_id, row in by_id.items()
        if row["stage"] == "accepted"
    )
    accepted_set = set(accepted)
    known_accepted = sorted(
        entry_id
        for entry_id in accepted
        if entry_id not in expected_gap_set
        and entry_id not in {
            item_id
            for item_id, item in by_id.items()
            if item.get("status") == "尚未知晓"
        }
    )
    gap_accepted = sorted(accepted_set & expected_gap_set)
    gap_miss = sorted(expected_gap_set - accepted_set)
    false_accept = sorted(set(known_accepted) - expected_set)
    unexpected_gap = sorted(
        entry_id
        for entry_id in accepted
        if entry_id not in expected_gap_set
        and by_id[entry_id].get("status") == "尚未知晓"
    )
    exact = (
        set(known_accepted) == expected_set
        and set(gap_accepted) == expected_gap_set
    )
    return {
        "expected_ids": expected,
        "expected_gap_ids": expected_gap,
        "gate_miss_ids": gate_miss,
        "candidate_recall_miss_ids": sorted(candidate_miss),
        "support_miss_ids": support_miss,
        "accepted_ids": accepted,
        "known_accepted_ids": known_accepted,
        "gap_accepted_ids": gap_accepted,
        "gap_miss_ids": gap_miss,
        "false_accept_ids": false_accept,
        "unexpected_gap_ids": unexpected_gap,
        "support_scores": [
            {
                "id": row["id"],
                "score": row["support_score"],
            }
            for row in trace
            if row.get("support_score") is not None
        ],
        "exact": exact,
    }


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
            "the one-shot fresh validation output already exists; do not rerun it"
        )
    data = _load_dataset(dataset_path)
    _load_freeze(freeze_path, dataset_path)
    entries = [_entry(row) for row in data["entries"]]
    started = time.perf_counter()
    provider: LocalRetrievalProvider | None = None
    with _network_disabled():
        provider = load_local_retrieval_provider(
            embedding_model_dir,
            reranker_model_dir,
        )
        case_rows = []
        for case in data["cases"]:
            accepted, trace = search_entries_traced(
                entries,
                case["question"],
                scene=SCENE,
                category=case["category"],
                status=case["status"],
                active_condition=case.get("active_condition", ""),
                vector_provider=provider,
            )
            outcome = _evaluate_case(case, trace)
            outcome["id"] = case["id"]
            outcome["question"] = case["question"]
            outcome["accepted_count"] = len(accepted)
            case_rows.append(outcome)
    elapsed = time.perf_counter() - started

    summary = {
        "cases": len(case_rows),
        "exact_cases": sum(row["exact"] for row in case_rows),
        "expected_items": sum(len(row["expected_ids"]) for row in case_rows),
        "expected_gap_items": sum(
            len(row["expected_gap_ids"]) for row in case_rows
        ),
        "gate_miss_items": sum(len(row["gate_miss_ids"]) for row in case_rows),
        "candidate_recall_miss_items": sum(
            len(row["candidate_recall_miss_ids"]) for row in case_rows
        ),
        "support_miss_items": sum(
            len(row["support_miss_ids"]) for row in case_rows
        ),
        "false_accept_items": sum(
            len(row["false_accept_ids"]) for row in case_rows
        ),
        "gap_accepted_items": sum(
            len(row["gap_accepted_ids"]) for row in case_rows
        ),
        "gap_miss_items": sum(len(row["gap_miss_ids"]) for row in case_rows),
        "unexpected_gap_items": sum(
            len(row["unexpected_gap_ids"]) for row in case_rows
        ),
    }
    summary["passed"] = (
        summary["gate_miss_items"] == 0
        and summary["candidate_recall_miss_items"] == 0
        and summary["support_miss_items"] == 0
        and summary["false_accept_items"] == 0
        and summary["gap_miss_items"] == 0
        and summary["unexpected_gap_items"] == 0
    )
    report = {
        "format": "support-rerank-fresh-v4-report-v1",
        "date": date.today().isoformat(),
        "synthetic_only": True,
        "purpose": "fresh_one_shot_validation",
        "dataset_sha256": _sha256(dataset_path),
        "freeze_sha256": _sha256(freeze_path),
        "model": "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B",
        "frozen_parameters": {
            "recall_limit": SEMANTIC_RECALL_LIMIT,
            "condition_accept_score": CONDITION_ACCEPT_SCORE,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
        },
        "runtime": {
            "elapsed_seconds": round(elapsed, 3),
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "summary": summary,
        "cases": case_rows,
        "limitations": [
            "This is one synthetic fresh retrieval validation, not a real-profile similarity score.",
            "The set is retired after this run and must not be used to tune another threshold or rule.",
            "Passing retrieval does not establish natural-language answer quality or personal identity.",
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
    parser.add_argument("phase", choices=("freeze", "run"))
    parser.add_argument("--dataset", type=Path, default=FRESH_DATASET)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--embedding-model-dir", type=Path)
    parser.add_argument("--reranker-model-dir", type=Path)
    args = parser.parse_args(argv)

    dataset = args.dataset.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if args.phase == "freeze":
        report = freeze(dataset, output)
        print(json.dumps({
            "freeze": str(output),
            "dataset_sha256": report["dataset_sha256"],
            "production_files": report["production_files"],
        }, ensure_ascii=False, indent=2))
        return 0

    if args.freeze is None:
        parser.error("--freeze is required for run")
    report = run(
        dataset,
        args.freeze.expanduser().resolve(),
        output,
        embedding_model_dir=args.embedding_model_dir,
        reranker_model_dir=args.reranker_model_dir,
    )
    print(json.dumps({
        "output": str(output),
        "summary": report["summary"],
        "runtime": report["runtime"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
