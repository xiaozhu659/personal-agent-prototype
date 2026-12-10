"""Compare cosine acceptance with embedding recall plus local support reranking."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

from local_reranker import load_local_retrieval_provider
from profile_fields import SCENE, Entry
from retrieval import (
    SEMANTIC_RECALL_LIMIT, SUPPORT_ACCEPT_SCORE, _cosine, _eligible_entries,
    _support_scores, search_entries,
)


LEGACY_ACCEPT_SCORE = 0.58
LEGACY_RELATIVE_MARGIN = 0.06
THRESHOLD_SWEEP = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
PRODUCTION_FILES = {
    "retrieval.py": PROTOTYPE / "retrieval.py",
    "local_reranker.py": PROTOTYPE / "local_reranker.py",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _freeze_payload() -> dict:
    return {
        "date": "2026-12-05",
        "scope": "dormitory_retrieval_stage_attribution",
        "production_files": {
            name: _sha256(path.resolve()).upper()
            for name, path in PRODUCTION_FILES.items()
        },
        "diagnostic_script": _sha256(Path(__file__).resolve()).upper(),
        "parameters": {
            "semantic_recall_limit": SEMANTIC_RECALL_LIMIT,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
        },
        "rule": (
            "Production retrieval and this diagnostic script are frozen after "
            "v3 development diagnosis; the fresh validation runs once and its "
            "result is not used to change thresholds, prompts, or rules."
        ),
    }


def _verify_freeze(path: Path) -> dict:
    frozen = json.loads(path.read_text(encoding="utf-8"))
    expected = frozen.get("production_files")
    if not isinstance(expected, dict):
        raise ValueError("freeze file has no production file hashes")
    current = {
        name: _sha256(file_path.resolve()).upper()
        for name, file_path in PRODUCTION_FILES.items()
    }
    if expected != current:
        raise ValueError("production retrieval hashes differ from the freeze file")
    if frozen.get("diagnostic_script") != _sha256(Path(__file__).resolve()).upper():
        raise ValueError("diagnostic script differs from the freeze file")
    if frozen.get("parameters") != {
        "semantic_recall_limit": SEMANTIC_RECALL_LIMIT,
        "support_accept_score": SUPPORT_ACCEPT_SCORE,
    }:
        raise ValueError("retrieval parameters differ from the freeze file")
    return frozen


def _claim_one_shot_marker(output: Path, dataset_sha256: str) -> Path:
    marker = Path(str(output) + ".started")
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        with marker.open("x", encoding="utf-8") as handle:
            json.dump({
                "date": "2026-12-05",
                "dataset_sha256": dataset_sha256.upper(),
                "diagnostic_script_sha256": _sha256(Path(__file__).resolve()).upper(),
            }, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except FileExistsError as error:
        raise ValueError("one-shot validation marker already exists") from error
    return marker


@contextmanager
def _network_disabled():
    def blocked(*_args, **_kwargs):
        raise RuntimeError("network access is disabled for this diagnostic")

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


def _entry(row: dict) -> Entry:
    return Entry(
        id=row["id"],
        content=row["content"],
        category=row["category"],
        status=row["status"],
        source_type="合成资料",
        source_ref=row["id"],
        recorded_at="2026-12-05",
        scene=row["scene"],
        condition=row["condition"],
        confidence="中",
        sensitivity="低",
        last_confirmed_at="2026-12-05",
        source_scope="仅本次虚构检索诊断",
    )


def _load_dataset(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True:
        raise ValueError("dataset must be explicitly synthetic-only")
    if data.get("purpose") not in (
        "reranker_development_diagnostic_only",
        "reranker_validation_once_only",
        "reranker_validation_once_v2_only",
        "reranker_validation_once_v3_only",
    ):
        raise ValueError("dataset purpose is invalid")
    entries = data.get("entries")
    cases = data.get("cases")
    if not isinstance(entries, list) or not entries or not isinstance(cases, list) or not cases:
        raise ValueError("dataset entries and cases are required")
    entry_ids = [row.get("id") for row in entries]
    case_ids = [row.get("id") for row in cases]
    if len(entry_ids) != len(set(entry_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"R[A-Z0-9]+-E\d+", item)
        for item in entry_ids
    ):
        raise ValueError("entry IDs must be unique diagnostic identifiers")
    if len(case_ids) != len(set(case_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"R[A-Z0-9]+-Q\d+", item)
        for item in case_ids
    ):
        raise ValueError("case IDs must be unique diagnostic identifiers")
    for case in cases:
        expected = case.get("expected_ids")
        if not isinstance(expected, list) or not set(expected).issubset(entry_ids):
            raise ValueError("case expected IDs are invalid")
    return data


def _legacy_accept(scores: list[tuple[Entry, float]]) -> list[Entry]:
    if not scores:
        return []
    top = scores[0][1]
    return [
        entry for entry, score in scores
        if score >= LEGACY_ACCEPT_SCORE
        and top - score <= LEGACY_RELATIVE_MARGIN
    ]


def _accept_at(
    recalled: list[tuple[Entry, float]], support_scores: dict[str, float],
    threshold: float,
) -> list[Entry]:
    return [
        entry for entry, _cosine_score in recalled
        if support_scores[entry.id] >= threshold
    ]


def _outcome(expected_ids: list[str], actual: list[Entry]) -> dict:
    expected = set(expected_ids)
    actual_ids = [entry.id for entry in actual]
    actual_set = set(actual_ids)
    gap_routed_ids = sorted(
        entry.id for entry in actual if entry.status == "尚未知晓"
    )
    gap_routed = set(gap_routed_ids)
    return {
        "returned_ids": actual_ids,
        "exact": actual_set == expected,
        "miss_ids": sorted(expected - actual_set),
        "false_positive_ids": sorted(actual_set - expected - gap_routed),
        "gap_routed_ids": gap_routed_ids,
    }


def _summarize(rows: list[dict], outcome_key: str) -> dict:
    outcomes = [row[outcome_key] for row in rows]
    return {
        "cases": len(outcomes),
        "exact_cases": sum(row["exact"] for row in outcomes),
        "miss_cases": sum(bool(row["miss_ids"]) for row in outcomes),
        "missed_expected_items": sum(len(row["miss_ids"]) for row in outcomes),
        "false_positive_cases": sum(bool(row["false_positive_ids"]) for row in outcomes),
        "false_positive_items": sum(len(row["false_positive_ids"]) for row in outcomes),
        "gap_routed_cases": sum(bool(row["gap_routed_ids"]) for row in outcomes),
        "gap_routed_items": sum(len(row["gap_routed_ids"]) for row in outcomes),
    }


def _summarize_miss_stages(rows: list[dict]) -> dict:
    expected_items = sum(len(row["expected_ids"]) for row in rows)
    gate_misses = sum(len(row["missed_at_applicability_gate"]) for row in rows)
    recall_misses = sum(len(row["missed_at_embedding_recall"]) for row in rows)
    support_misses = sum(len(row["missed_at_support_rerank"]) for row in rows)
    accepted = sum(
        len(row["expected_ids"])
        - len(row["missed_at_applicability_gate"])
        - len(row["missed_at_embedding_recall"])
        - len(row["missed_at_support_rerank"])
        for row in rows
    )
    return {
        "expected_items": expected_items,
        "accepted_expected_items": accepted,
        "missed_at_applicability_gate": gate_misses,
        "missed_at_embedding_recall": recall_misses,
        "missed_at_support_rerank": support_misses,
    }


def _multi_evidence_summary(rows: list[dict]) -> dict:
    multi = [row for row in rows if len(row["expected_ids"]) >= 2]
    exact = sum(row["two_stage_outcome"]["exact"] for row in multi)
    reported = len(multi) >= 5
    return {
        "reported": reported,
        "case_count": len(multi),
        "exact_cases": exact,
        "pass_rate": round(exact / len(multi), 6) if reported and multi else None,
    }


def _evaluation_summary(rows: list[dict]) -> dict:
    stages = _summarize_miss_stages(rows)
    outcomes = [row["two_stage_outcome"] for row in rows]
    return {
        "recall_miss": {
            "items": (
                stages["missed_at_applicability_gate"]
                + stages["missed_at_embedding_recall"]
            ),
            "by_stage": {
                "applicability_gate": stages["missed_at_applicability_gate"],
                "embedding_top8": stages["missed_at_embedding_recall"],
            },
        },
        "judge_missed_acceptance": {
            "items": stages["missed_at_support_rerank"],
        },
        "judge_false_acceptance": {
            "cases": sum(bool(row["false_positive_ids"]) for row in outcomes),
            "items": sum(len(row["false_positive_ids"]) for row in outcomes),
        },
        "gap_routed": {
            "cases": sum(bool(row["gap_routed_ids"]) for row in outcomes),
            "items": sum(len(row["gap_routed_ids"]) for row in outcomes),
        },
        "multi_evidence": _multi_evidence_summary(rows),
    }


def _run_case(entries: list[Entry], case: dict, provider) -> dict:
    eligible = _eligible_entries(
        entries,
        case["question"],
        SCENE,
        case["category"],
        case["status"],
        case["active_condition"],
    )
    embedding_started = time.perf_counter()
    query_vector = provider.embed_query(case["question"])
    document_vectors = provider.embed_documents([entry.content for entry in eligible])
    embedding_seconds = time.perf_counter() - embedding_started
    cosine_rows = sorted(
        (
            (entry, max(0.0, _cosine(query_vector, vector)))
            for entry, vector in zip(eligible, document_vectors)
        ),
        key=lambda match: (-match[1], match[0].id),
    )
    recalled = cosine_rows[:SEMANTIC_RECALL_LIMIT]

    rerank_started = time.perf_counter()
    support_values = _support_scores(recalled, case["question"], provider)
    reranker_seconds = time.perf_counter() - rerank_started
    support_scores = {
        entry.id: float(score)
        for (entry, _cosine_score), score in zip(recalled, support_values)
    }

    combined = search_entries(
        entries,
        case["question"],
        SCENE,
        case["category"],
        case["status"],
        case["active_condition"],
        vector_provider=provider,
    )
    combined_entries = [entry for entry, _score in combined]
    combined_ids = {entry.id for entry in combined_entries}
    expected_ids = list(case["expected_ids"])
    expected_set = set(expected_ids)
    recalled_set = {entry.id for entry, _score in recalled}
    missed_at_applicability_gate = sorted(
        expected_set - {entry.id for entry in eligible}
    )
    missed_at_embedding_recall = sorted(
        (expected_set & {entry.id for entry in eligible}) - recalled_set
    )
    missed_at_support_rerank = sorted(
        (expected_set & recalled_set) - combined_ids
    )
    expected_diagnostics = []
    eligible_by_id = {entry.id: entry for entry in eligible}
    cosine_by_id = {entry.id: score for entry, score in cosine_rows}
    recall_rank_by_id = {
        entry.id: rank for rank, (entry, _score) in enumerate(recalled, start=1)
    }
    for entry_id in expected_ids:
        if entry_id not in eligible_by_id:
            stage = "applicability_gate"
        elif entry_id not in recalled_set:
            stage = "embedding_recall"
        elif entry_id not in combined_ids:
            stage = "support_rerank"
        else:
            stage = "accepted"
        expected_diagnostics.append({
            "id": entry_id,
            "stage": stage,
            "recall_rank": recall_rank_by_id.get(entry_id),
            "cosine": (
                round(cosine_by_id[entry_id], 6)
                if entry_id in cosine_by_id else None
            ),
            "support_score": (
                round(support_scores[entry_id], 6)
                if entry_id in support_scores else None
            ),
        })
    return {
        "id": case["id"],
        "question": case["question"],
        "category": case["category"],
        "status": case["status"],
        "active_condition": case["active_condition"],
        "expected_ids": expected_ids,
        "expected_diagnostics": expected_diagnostics,
        "missed_at_applicability_gate": missed_at_applicability_gate,
        "missed_at_embedding_recall": missed_at_embedding_recall,
        "missed_at_support_rerank": missed_at_support_rerank,
        "eligible_ids": [entry.id for entry in eligible],
        "cosines": [
            {"id": entry.id, "score": round(score, 6)}
            for entry, score in cosine_rows
        ],
        "recalled_ids": [entry.id for entry, _score in recalled],
        "support_scores": [
            {"id": entry.id, "score": round(support_scores[entry.id], 6)}
            for entry, _score in recalled
        ],
        "embedding_seconds": round(embedding_seconds, 6),
        "reranker_seconds": round(reranker_seconds, 6),
        "legacy_cosine_outcome": _outcome(expected_ids, _legacy_accept(cosine_rows)),
        "two_stage_outcome": _outcome(expected_ids, combined_entries),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "reranker_retrieval_dev_v1.json",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--embedding-model-dir", type=Path)
    parser.add_argument("--reranker-model-dir", type=Path)
    parser.add_argument(
        "--write-freeze", type=Path,
        help="write the production-file freeze and exit without loading models",
    )
    parser.add_argument(
        "--freeze-file", type=Path,
        help="verify production files against this freeze before running",
    )
    parser.add_argument(
        "--one-shot", action="store_true",
        help="run a frozen fresh-validation dataset once and write a start marker",
    )
    args = parser.parse_args(argv)

    if args.write_freeze:
        target = args.write_freeze.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("x", encoding="utf-8") as handle:
                json.dump(_freeze_payload(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        except FileExistsError as error:
            raise ValueError("freeze file already exists") from error
        print(f"freeze={target}")
        return 0

    dataset_path = args.dataset.expanduser().resolve()
    data = _load_dataset(dataset_path)
    dataset_hash = _sha256(dataset_path)
    frozen = _verify_freeze(args.freeze_file) if args.freeze_file else None
    marker = None
    if args.one_shot:
        if args.output is None or frozen is None:
            raise ValueError("--one-shot requires --output and --freeze-file")
        if data["purpose"] != "reranker_validation_once_v3_only":
            raise ValueError("--one-shot requires a v3 fresh-validation dataset")
        marker = _claim_one_shot_marker(
            args.output.expanduser().resolve(), dataset_hash,
        )
    entries = [_entry(row) for row in data["entries"]]

    load_started = time.perf_counter()
    with _network_disabled():
        provider = load_local_retrieval_provider(
            args.embedding_model_dir, args.reranker_model_dir,
        )
    load_seconds = time.perf_counter() - load_started

    with _network_disabled():
        rows = [_run_case(entries, case, provider) for case in data["cases"]]

    sweep = []
    if not args.one_shot:
        gap_entry_ids = {
            entry.id for entry in entries if entry.status == "尚未知晓"
        }
        for threshold in THRESHOLD_SWEEP:
            outcomes = []
            for row in rows:
                expected = set(row["expected_ids"])
                actual_ids = {
                    score["id"] for score in row["support_scores"]
                    if score["score"] >= threshold
                }
                gap_routed_ids = sorted(actual_ids & gap_entry_ids)
                gap_routed = set(gap_routed_ids)
                outcomes.append({
                    "exact": actual_ids == expected,
                    "miss_ids": sorted(expected - actual_ids),
                    "false_positive_ids": sorted(
                        actual_ids - expected - gap_routed
                    ),
                    "gap_routed_ids": gap_routed_ids,
                })
            sweep.append({
                "threshold": threshold,
                **_summarize(
                    [{"outcome": outcome} for outcome in outcomes], "outcome",
                ),
            })

    report = {
        "dataset": str(dataset_path),
        "dataset_sha256": dataset_hash.upper(),
        "version": data["version"],
        "synthetic_only": True,
        "purpose": data["purpose"],
        "one_shot": args.one_shot,
        "one_shot_marker": str(marker) if marker is not None else "",
        "freeze": frozen,
        "frozen_parameters": {
            "semantic_recall_limit": SEMANTIC_RECALL_LIMIT,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
            "legacy_cosine_accept_score": LEGACY_ACCEPT_SCORE,
            "legacy_relative_margin": LEGACY_RELATIVE_MARGIN,
        },
        "runtime": {
            "embedding_model": "Qwen3-Embedding-0.6B",
            "reranker_model": "Qwen3-Reranker-0.6B",
            "embedding_model_dir": str(provider.embedding_provider.model_dir),
            "reranker_model_dir": str(provider.reranker_provider.model_dir),
            "load_seconds": round(load_seconds, 3),
            "total_embedding_seconds": round(
                sum(row["embedding_seconds"] for row in rows), 6,
            ),
            "total_reranker_seconds": round(
                sum(row["reranker_seconds"] for row in rows), 6,
            ),
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "legacy_cosine_summary": _summarize(rows, "legacy_cosine_outcome"),
        "two_stage_summary": _summarize(rows, "two_stage_outcome"),
        "miss_stage_summary": _summarize_miss_stages(rows),
        "evaluation_summary": _evaluation_summary(rows),
        "support_threshold_sweep": sweep,
        "cases": rows,
        "limitations": [
            "Synthetic retrieval diagnostics do not establish natural conversation or personal similarity.",
            "The development batch may guide one parameter freeze and is not independent validation.",
            "Fresh-validation results are reported once and are not used to change production rules.",
            "No real profile, teammate answer, screenshot, API key, or external model API was used.",
        ],
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        target = args.output.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
        print(f"report={target}")
    print(json.dumps({
        "legacy": report["legacy_cosine_summary"],
        "two_stage": report["two_stage_summary"],
        "miss_stages": report["miss_stage_summary"],
        "evaluation": report["evaluation_summary"],
        "load_seconds": report["runtime"]["load_seconds"],
        "embedding_seconds": report["runtime"]["total_embedding_seconds"],
        "reranker_seconds": report["runtime"]["total_reranker_seconds"],
        "network_requests": 0,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
