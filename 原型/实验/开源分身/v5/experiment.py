"""Run the isolated v5 atomic-memory and claim-verification comparison."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import socket
import sys
import time
import urllib.request


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))

from atomic_memory import AtomicMemoryRecord, load_atomic_records
from hybrid_recall import DEFAULT_RECALL_LIMIT, HybridRetriever
from local_reranker import LocalRetrievalProvider, load_local_retrieval_provider
from profile_fields import SCENE
from retrieval import search_entries_traced
from verification import (
    V5_EVIDENCE_ACCEPT_SCORE,
    select_claim_level_evidence,
    select_question_level_evidence,
)


DEFAULT_DATASET = HERE / "cases" / "atomic_claim_dev_v5.json"
EXPECTED_VERSION = "atomic-claim-dev-v5"
EXPECTED_PURPOSE = "atomic_claim_development_diagnostic_v5"
METHOD_BASELINE = "baseline_single_score"
METHOD_HYBRID_QUESTION = "atomic_hybrid_question_score"
METHOD_HYBRID_CLAIM = "atomic_hybrid_claim_verify"
METHODS = (
    METHOD_BASELINE,
    METHOD_HYBRID_QUESTION,
    METHOD_HYBRID_CLAIM,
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


def load_dataset(
    path: Path,
    *,
    expected_version: str = EXPECTED_VERSION,
    expected_purpose: str = EXPECTED_PURPOSE,
) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True:
        raise ValueError("v5 development data must be synthetic-only")
    if data.get("version") != expected_version:
        raise ValueError("v5 development dataset version is invalid")
    if data.get("purpose") != expected_purpose:
        raise ValueError("v5 development dataset purpose is invalid")
    entry_rows = data.get("entries")
    entry_source_path = path
    if entry_rows is None:
        entries_from = data.get("entries_from")
        if not isinstance(entries_from, str) or not entries_from.strip():
            raise ValueError("v5 development entries or entries_from are required")
        entry_source_path = (path.parent / entries_from).resolve()
        source_data = json.loads(entry_source_path.read_text(encoding="utf-8"))
        if source_data.get("synthetic_only") is not True:
            raise ValueError("v5 entry source must be synthetic-only")
        entry_rows = source_data.get("entries")
    cases = data.get("cases")
    if not isinstance(entry_rows, list) or not entry_rows:
        raise ValueError("v5 development entries are required")
    if not isinstance(cases, list) or not cases:
        raise ValueError("v5 development cases are required")
    records = load_atomic_records(entry_rows)
    known_ids = {record.id for record in records}
    case_ids = []
    for case in cases:
        case_id = str(case.get("id", "")).strip()
        if not case_id:
            raise ValueError("v5 development case ID is missing")
        case_ids.append(case_id)
        expected = case.get("expected_ids")
        expected_gap = case.get("expected_gap_ids")
        claims = case.get("answer_claims")
        if (
            not isinstance(expected, list)
            or not isinstance(expected_gap, list)
            or not isinstance(claims, list)
            or not claims
            or not all(isinstance(claim, str) and claim.strip() for claim in claims)
            or not set(expected).issubset(known_ids)
            or not set(expected_gap).issubset(known_ids)
            or set(expected) & set(expected_gap)
        ):
            raise ValueError(f"v5 development case is invalid: {case_id}")
        if case.get("category") != "全部" or case.get("status") != "全部":
            raise ValueError(f"v5 development case gates are invalid: {case_id}")
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("duplicate v5 development case IDs")
    data["entries"] = entry_rows
    data["_entry_source_path"] = entry_source_path
    return data


def _initial_hybrid_trace(entries: list, scene: str) -> dict[str, dict]:
    return {
        entry.id: {
            "id": entry.id,
            "stage": "applicability_gate",
            "status": entry.status,
            "cosine": None,
            "bm25": None,
            "rrf": None,
            "support_score": None,
            "selected_claim_indexes": [],
        }
        for entry in entries
        if entry.scene in ("通用", scene)
    }


def _candidate_miss_ids(expected: list[str], trace: dict[str, dict], stages: set[str]):
    return sorted(
        entry_id
        for entry_id in expected
        if entry_id in trace and trace[entry_id]["stage"] in stages
    )


def _evaluate_case(case: dict, trace: list[dict]) -> dict:
    by_id = {row["id"]: row for row in trace}
    expected = list(case["expected_ids"])
    expected_gap = list(case["expected_gap_ids"])
    expected_set = set(expected)
    expected_gap_set = set(expected_gap)
    gate_miss = _candidate_miss_ids(
        expected,
        by_id,
        {"applicability_gate"},
    )
    candidate_miss = _candidate_miss_ids(
        expected,
        by_id,
        {"embedding_recall", "hybrid_recall"},
    )
    support_miss = _candidate_miss_ids(
        expected,
        by_id,
        {"support_rerank", "claim_verify"},
    )
    accepted = sorted(
        entry_id
        for entry_id, row in by_id.items()
        if row["stage"] == "accepted"
    )
    accepted_set = set(accepted)
    gap_accepted = sorted(
        set(
            entry_id
            for entry_id, row in by_id.items()
            if row["stage"] == "gap_routed"
        )
        | {
            entry_id
            for entry_id in accepted_set
            if by_id[entry_id].get("status") == "尚未知晓"
        }
    )
    known_accepted = [
        entry_id
        for entry_id in accepted
        if entry_id not in expected_gap_set
        and by_id[entry_id].get("status") != "尚未知晓"
    ]
    gap_miss = sorted(expected_gap_set - set(gap_accepted))
    false_accept = sorted(set(known_accepted) - expected_set)
    unexpected_gap = sorted(set(gap_accepted) - expected_gap_set)
    return {
        "expected_ids": expected,
        "expected_gap_ids": expected_gap,
        "gate_miss_ids": gate_miss,
        "candidate_recall_miss_ids": candidate_miss,
        "support_miss_ids": support_miss,
        "accepted_ids": accepted,
        "known_accepted_ids": sorted(known_accepted),
        "gap_accepted_ids": gap_accepted,
        "gap_miss_ids": gap_miss,
        "false_accept_ids": false_accept,
        "unexpected_gap_ids": unexpected_gap,
        "support_scores": [
            {
                "id": row["id"],
                "score": row.get("support_score"),
            }
            for row in trace
            if row.get("support_score") is not None
        ],
        "exact": (
            set(known_accepted) == expected_set
            and set(gap_accepted) == expected_gap_set
        ),
    }


def _run_baseline(
    entries: list,
    case: dict,
    provider: LocalRetrievalProvider,
) -> tuple[list[dict], dict]:
    _accepted, trace = search_entries_traced(
        entries,
        case["question"],
        scene=SCENE,
        category=case["category"],
        status=case["status"],
        active_condition=case.get("active_condition", ""),
        vector_provider=provider,
    )
    return trace, _evaluate_case(case, trace)


def _hybrid_candidate_trace(
    retriever: HybridRetriever,
    entries: list,
    case: dict,
    provider: LocalRetrievalProvider,
    *,
    condition_context: str | None = None,
) -> tuple[list, list[dict]]:
    candidates, recall_trace = retriever.recall(
        entries,
        case["question"],
        provider,
        scene=SCENE,
        category=case["category"],
        status=case["status"],
        active_condition=case.get("active_condition", ""),
        condition_context=condition_context,
    )
    candidate_ids = {entry.id for entry in candidates}
    trace_by_id = {row["id"]: row for row in recall_trace}
    for entry_id in candidate_ids:
        trace_by_id[entry_id]["stage"] = "claim_verify"
    return candidates, list(trace_by_id.values())


def _run_hybrid_question(
    retriever: HybridRetriever,
    entries: list,
    case: dict,
    provider: LocalRetrievalProvider,
) -> tuple[list[dict], dict]:
    candidates, trace = _hybrid_candidate_trace(retriever, entries, case, provider)
    selection = select_question_level_evidence(
        case["question"],
        candidates,
        provider,
    )
    by_id = {row["id"]: row for row in trace}
    for entry_id, score in selection.best_scores.items():
        by_id[entry_id]["support_score"] = round(score, 6)
    for entry_id in selection.accepted_ids:
        by_id[entry_id]["stage"] = "accepted"
    for entry_id in selection.gap_ids:
        by_id[entry_id]["stage"] = "gap_routed"
    return trace, _evaluate_case(case, trace)


def _run_hybrid_claim(
    retriever: HybridRetriever,
    entries: list,
    case: dict,
    provider: LocalRetrievalProvider,
) -> tuple[list[dict], dict]:
    condition_context = "\n".join(
        [case["question"], *case["answer_claims"]]
    )
    candidates, trace = _hybrid_candidate_trace(
        retriever,
        entries,
        case,
        provider,
        condition_context=condition_context,
    )
    selection = select_claim_level_evidence(
        case["answer_claims"],
        candidates,
        provider,
    )
    by_id = {row["id"]: row for row in trace}
    for entry_id, score in selection.best_scores.items():
        by_id[entry_id]["support_score"] = round(score, 6)
    for claim_index, entry_id, _score in selection.selected_by_claim:
        by_id[entry_id]["selected_claim_indexes"].append(claim_index)
    for entry_id in selection.accepted_ids:
        by_id[entry_id]["stage"] = "accepted"
    for entry_id in selection.gap_ids:
        by_id[entry_id]["stage"] = "gap_routed"
    return trace, _evaluate_case(case, trace)


def _summary(case_rows: list[dict], elapsed_seconds: float) -> dict:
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
        "support_miss_items": sum(len(row["support_miss_ids"]) for row in case_rows),
        "false_accept_items": sum(len(row["false_accept_ids"]) for row in case_rows),
        "gap_miss_items": sum(len(row["gap_miss_ids"]) for row in case_rows),
        "unexpected_gap_items": sum(
            len(row["unexpected_gap_ids"]) for row in case_rows
        ),
        "elapsed_seconds": round(elapsed_seconds, 3),
    }
    summary["passed"] = all(
        summary[key] == 0
        for key in (
            "gate_miss_items",
            "candidate_recall_miss_items",
            "support_miss_items",
            "false_accept_items",
            "gap_miss_items",
            "unexpected_gap_items",
        )
    )
    return summary


def run(
    dataset_path: Path,
    output_path: Path,
    *,
    embedding_model_dir: Path | None = None,
    reranker_model_dir: Path | None = None,
    recall_limit: int = DEFAULT_RECALL_LIMIT,
) -> dict:
    if output_path.exists():
        raise FileExistsError(f"v5 development output already exists: {output_path}")
    data = load_dataset(dataset_path)
    source_scope = "仅原子记忆 v5 开发诊断，不可用于一次性复验调参"
    records: list[AtomicMemoryRecord] = load_atomic_records(data["entries"])
    entries = [record.to_entry(source_scope=source_scope) for record in records]
    started_at = datetime.now(timezone.utc).isoformat()
    method_reports: dict[str, dict] = {}
    with _network_disabled():
        provider = load_local_retrieval_provider(
            embedding_model_dir,
            reranker_model_dir,
        )
        retriever = HybridRetriever(
            entries,
            provider,
            recall_limit=recall_limit,
        )
        runners = {
            METHOD_BASELINE: lambda case: _run_baseline(entries, case, provider),
            METHOD_HYBRID_QUESTION: lambda case: _run_hybrid_question(
                retriever, entries, case, provider
            ),
            METHOD_HYBRID_CLAIM: lambda case: _run_hybrid_claim(
                retriever, entries, case, provider
            ),
        }
        for method in METHODS:
            method_started = time.perf_counter()
            case_rows = []
            for case in data["cases"]:
                trace, outcome = runners[method](case)
                outcome["id"] = case["id"]
                outcome["question"] = case["question"]
                outcome["trace"] = trace
                case_rows.append(outcome)
            method_reports[method] = {
                "summary": _summary(
                    case_rows,
                    time.perf_counter() - method_started,
                ),
                "cases": case_rows,
            }
    report = {
        "format": "atomic-claim-v5-development-report-v1",
        "created_at": started_at,
        "date": date.today().isoformat(),
        "synthetic_only": True,
        "purpose": EXPECTED_PURPOSE,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "entry_source": str(data["_entry_source_path"]),
        "entry_source_sha256": _sha256(data["_entry_source_path"]),
        "dataset_version": data["version"],
        "runtime": {
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "configuration": {
            "recall_limit": recall_limit,
            "evidence_accept_score": V5_EVIDENCE_ACCEPT_SCORE,
            "dense_model": "Qwen3-Embedding-0.6B",
            "claim_verifier": "Qwen3-Reranker-0.6B claim-support instruction",
            "lettuce_detect": "not_run: package and local model are unavailable",
        },
        "methods": method_reports,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--embedding-model", type=Path)
    parser.add_argument("--reranker-model", type=Path)
    parser.add_argument("--recall-limit", type=int, default=DEFAULT_RECALL_LIMIT)
    args = parser.parse_args(argv)
    report = run(
        args.dataset.resolve(),
        args.output.resolve(),
        embedding_model_dir=args.embedding_model,
        reranker_model_dir=args.reranker_model,
        recall_limit=args.recall_limit,
    )
    print(json.dumps(
        {
            method: values["summary"]
            for method, values in report["methods"].items()
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
