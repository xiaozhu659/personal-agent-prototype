"""Run the isolated v7 post-recall condition-calibration experiment."""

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
sys.path.insert(0, str(HERE))

from atomic_memory import AtomicMemoryRecord, load_atomic_records
from condition_reasoning import assess_condition_applicability
from hybrid_recall import DEFAULT_RECALL_LIMIT, HybridRetriever
from local_reranker import load_local_retrieval_provider
from profile_fields import SCENE
from retrieval import search_entries_traced
from verification import (
    V7_CONDITION_ACCEPT_SCORE,
    V7_SUPPORT_ACCEPT_SCORE,
    select_claim_condition_evidence,
)


DEFAULT_DATASET = HERE / "cases" / "condition_calibration_dev_v7.json"
EXPECTED_VERSION = "condition-calibration-dev-v7"
EXPECTED_PURPOSE = "condition_calibration_development_v7"
METHOD_BASELINE_PREGATE = "baseline_pre_recall_condition_gate"
METHOD_POST_RECALL_CONDITION = "post_recall_claim_condition"
METHODS = (METHOD_BASELINE_PREGATE, METHOD_POST_RECALL_CONDITION)
GENERIC_CONDITIONS = ("", "无特定条件", "通用", "不限")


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
        raise ValueError("v7 development data must be synthetic-only")
    if data.get("version") != expected_version:
        raise ValueError("v7 development dataset version is invalid")
    if data.get("purpose") != expected_purpose:
        raise ValueError("v7 development dataset purpose is invalid")

    entry_rows = data.get("entries")
    entry_source_path = path
    if entry_rows is None:
        entries_from = data.get("entries_from")
        if not isinstance(entries_from, str) or not entries_from.strip():
            raise ValueError("v7 development entries or entries_from are required")
        entry_source_path = (path.parent / entries_from).resolve()
        source_data = json.loads(entry_source_path.read_text(encoding="utf-8"))
        if source_data.get("synthetic_only") is not True:
            raise ValueError("v7 entry source must be synthetic-only")
        entry_rows = source_data.get("entries")
    cases = data.get("cases")
    probes = data.get("condition_probes")
    if not isinstance(entry_rows, list) or not entry_rows:
        raise ValueError("v7 development entries are required")
    if not isinstance(cases, list) or not cases:
        raise ValueError("v7 development cases are required")
    if not isinstance(probes, list) or not probes:
        raise ValueError("v7 condition probes are required")

    records = load_atomic_records(entry_rows)
    known_ids = {record.id for record in records}
    case_ids: list[str] = []
    for case in cases:
        case_id = str(case.get("id", "")).strip()
        expected = case.get("expected_ids")
        expected_gap = case.get("expected_gap_ids")
        claims = case.get("answer_claims")
        group = str(case.get("group", "")).strip()
        if not case_id or not group:
            raise ValueError("v7 case ID and group are required")
        case_ids.append(case_id)
        if (
            not isinstance(expected, list)
            or not isinstance(expected_gap, list)
            or not isinstance(claims, list)
            or len(claims) != 1
            or not isinstance(claims[0], str)
            or not claims[0].strip()
            or not set(expected).issubset(known_ids)
            or not set(expected_gap).issubset(known_ids)
            or set(expected) & set(expected_gap)
        ):
            raise ValueError(f"v7 case is invalid: {case_id}")
        if case.get("category") != "全部" or case.get("status") != "全部":
            raise ValueError(f"v7 case gates are invalid: {case_id}")

    probe_ids: list[str] = []
    for probe in probes:
        probe_id = str(probe.get("id", "")).strip()
        context = str(probe.get("context", "")).strip()
        condition = str(probe.get("condition", "")).strip()
        group = str(probe.get("group", "")).strip()
        if (
            not probe_id
            or not context
            or not condition
            or not group
            or not isinstance(probe.get("active"), bool)
        ):
            raise ValueError(f"v7 condition probe is invalid: {probe_id}")
        probe_ids.append(probe_id)

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("duplicate v7 case IDs")
    if len(probe_ids) != len(set(probe_ids)):
        raise ValueError("duplicate v7 condition probe IDs")
    data["entries"] = entry_rows
    data["_entry_source_path"] = entry_source_path
    return data


def _evaluate_case(case: dict, trace: list[dict]) -> dict:
    by_id = {row["id"]: row for row in trace}
    expected = list(case["expected_ids"])
    expected_gap = list(case["expected_gap_ids"])
    expected_set = set(expected)
    expected_gap_set = set(expected_gap)

    def misses(stages: set[str]) -> list[str]:
        return sorted(
            entry_id
            for entry_id in expected
            if entry_id in by_id and by_id[entry_id]["stage"] in stages
        )

    gate_miss = misses({"applicability_gate"})
    candidate_miss = misses(
        {"embedding_recall", "dense_recall", "hybrid_recall"}
    )
    support_miss = misses({"support_rerank", "claim_verify"})
    condition_reject = misses({"condition_rejected"})
    scope_reject = misses({"scope_rejected"})
    accepted = sorted(
        entry_id
        for entry_id, row in by_id.items()
        if row["stage"] == "accepted"
    )
    gap_accepted = sorted(
        {
            entry_id
            for entry_id, row in by_id.items()
            if row["stage"] == "gap_routed"
        }
        | {
            entry_id
            for entry_id in accepted
            if by_id[entry_id].get("status") == "尚未知晓"
        }
    )
    known_accepted = [
        entry_id
        for entry_id in accepted
        if entry_id not in expected_gap_set
        and by_id[entry_id].get("status") != "尚未知晓"
    ]
    false_accept = sorted(set(known_accepted) - expected_set)
    return {
        "expected_ids": expected,
        "expected_gap_ids": expected_gap,
        "gate_miss_ids": gate_miss,
        "candidate_recall_miss_ids": candidate_miss,
        "support_miss_ids": support_miss,
        "condition_reject_ids": condition_reject,
        "scope_reject_ids": scope_reject,
        "accepted_ids": accepted,
        "known_accepted_ids": sorted(known_accepted),
        "gap_accepted_ids": gap_accepted,
        "gap_miss_ids": sorted(expected_gap_set - set(gap_accepted)),
        "false_accept_ids": false_accept,
        "unexpected_gap_ids": sorted(set(gap_accepted) - expected_gap_set),
        "support_scores": [
            {"id": row["id"], "score": row.get("support_score")}
            for row in trace
            if row.get("support_score") is not None
        ],
        "condition_scores": [
            {"id": row["id"], "score": row.get("condition_score")}
            for row in trace
            if row.get("condition_score") is not None
        ],
        "exact": (
            set(known_accepted) == expected_set
            and set(gap_accepted) == expected_gap_set
        ),
    }


def _baseline_case(entries: list, case: dict, provider) -> tuple[list[dict], dict]:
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


def _condition_scope_context(case: dict) -> str:
    return "\n".join([case["question"], *case["answer_claims"]])


def _apply_condition_selection(
    trace: list[dict],
    selection,
    records_by_id: dict[str, AtomicMemoryRecord],
    context: str,
) -> None:
    by_id = {row["id"]: row for row in trace}
    for entry_id, score in selection.best_support_scores.items():
        by_id[entry_id]["support_score"] = round(score, 6)
    for entry_id, score in selection.best_condition_scores.items():
        by_id[entry_id]["condition_score"] = round(score, 6)
    for entry_id, assessment in selection.condition_assessments.items():
        by_id[entry_id]["condition_guard"] = assessment
    for entry_id in selection.accepted_ids:
        by_id[entry_id]["stage"] = "accepted"
    for entry_id in selection.gap_ids:
        by_id[entry_id]["stage"] = "gap_routed"
    for entry_id in selection.scope_rejected_ids:
        if by_id[entry_id]["stage"] not in ("accepted", "gap_routed"):
            by_id[entry_id]["stage"] = "scope_rejected"
    for entry_id in selection.condition_rejected_ids:
        if by_id[entry_id]["stage"] not in ("accepted", "gap_routed"):
            by_id[entry_id]["stage"] = "condition_rejected"
    for row in trace:
        record = records_by_id.get(row["id"])
        if record is None:
            continue
        row["condition_required"] = record.condition not in GENERIC_CONDITIONS
        row["scope_matched"] = record.scope_matches(context)


def _post_recall_case(
    retriever: HybridRetriever,
    entries: list,
    case: dict,
    provider,
    records_by_id: dict[str, AtomicMemoryRecord],
    *,
    support_threshold: float,
    condition_threshold: float,
) -> tuple[list[dict], dict]:
    queries = [case["question"], *case["answer_claims"]]
    context = _condition_scope_context(case)
    candidates, trace = retriever.recall(
        entries,
        queries,
        provider,
        scene=SCENE,
        category=case["category"],
        status=case["status"],
        active_condition="",
        condition_context=context,
    )
    candidate_ids = {candidate.id for candidate in candidates}
    for row in trace:
        if row["id"] in candidate_ids:
            row["stage"] = "claim_verify"
    selection = select_claim_condition_evidence(
        case["question"],
        case["answer_claims"],
        candidates,
        provider,
        records_by_id=records_by_id,
        condition_context=context,
        support_threshold=support_threshold,
        condition_threshold=condition_threshold,
        enforce_scope=True,
    )
    _apply_condition_selection(trace, selection, records_by_id, context)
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
        "condition_reject_items": sum(
            len(row["condition_reject_ids"]) for row in case_rows
        ),
        "scope_reject_items": sum(len(row["scope_reject_ids"]) for row in case_rows),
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
            "condition_reject_items",
            "scope_reject_items",
            "false_accept_items",
            "gap_miss_items",
            "unexpected_gap_items",
        )
    )
    return summary


def _score_condition_probes(provider, probes: list[dict]) -> list[dict]:
    rows = []
    for probe in probes:
        semantic_score = float(
            provider.score_condition_applicability(
                probe["context"],
                [probe["condition"]],
            )[0]
        )
        assessment = assess_condition_applicability(
            probe["context"],
            probe["condition"],
            semantic_score=semantic_score,
        )
        score = (
            semantic_score
            if assessment.applies is None
            else 1.0
            if assessment.applies
            else 0.0
        )
        rows.append({
            "id": probe["id"],
            "group": probe["group"],
            "context": probe["context"],
            "condition": probe["condition"],
            "active": probe["active"],
            "score": round(score, 6),
            "semantic_score": round(semantic_score, 6),
            "condition_guard": {
                "applies": assessment.applies,
                "reason": assessment.reason,
            }
            if assessment.applies is not None
            else None,
        })
    return rows


def run(
    dataset_path: Path,
    output_path: Path,
    *,
    embedding_model_dir: Path | None = None,
    reranker_model_dir: Path | None = None,
    recall_limit: int = DEFAULT_RECALL_LIMIT,
    support_threshold: float = V7_SUPPORT_ACCEPT_SCORE,
    condition_threshold: float = V7_CONDITION_ACCEPT_SCORE,
) -> dict:
    if output_path.exists():
        raise FileExistsError(f"v7 development output already exists: {output_path}")
    data = load_dataset(dataset_path)
    source_scope = "仅 v7 条件校准开发诊断，不可用于一次性复验调参"
    records = load_atomic_records(data["entries"])
    records_by_id = {record.id: record for record in records}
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
        probe_rows = _score_condition_probes(provider, data["condition_probes"])
        runners = {
            METHOD_BASELINE_PREGATE: lambda case: _baseline_case(
                entries, case, provider
            ),
            METHOD_POST_RECALL_CONDITION: lambda case: _post_recall_case(
                retriever,
                entries,
                case,
                provider,
                records_by_id,
                support_threshold=support_threshold,
                condition_threshold=condition_threshold,
            ),
        }
        for method in METHODS:
            method_started = time.perf_counter()
            case_rows = []
            for case in data["cases"]:
                trace, outcome = runners[method](case)
                outcome["id"] = case["id"]
                outcome["group"] = case["group"]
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
        "format": "condition-calibration-v7-development-report-v1",
        "created_at": started_at,
        "date": date.today().isoformat(),
        "synthetic_only": True,
        "purpose": EXPECTED_PURPOSE,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "runtime": {
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "configuration": {
            "recall_limit": recall_limit,
            "support_threshold": support_threshold,
            "condition_threshold": condition_threshold,
            "dense_model": "Qwen3-Embedding-0.6B",
            "claim_verifier": "Qwen3-Reranker-0.6B claim-support instruction",
            "condition_verifier": "Qwen3-Reranker-0.6B condition-applicability instruction",
            "lexical": "Chinese unigrams and bigrams plus ASCII runs",
            "scope_policy": "explicit exclusive scope terms must occur in question or claim",
            "condition_policy": (
                "retain all conditional records until claim verification; "
                "explicit clock/calendar, negation, event-order, and same-predicate "
                "state guards override the semantic score"
            ),
        },
        "condition_probes": probe_rows,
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
    parser.add_argument(
        "--support-threshold",
        type=float,
        default=V7_SUPPORT_ACCEPT_SCORE,
    )
    parser.add_argument(
        "--condition-threshold",
        type=float,
        default=V7_CONDITION_ACCEPT_SCORE,
    )
    args = parser.parse_args(argv)
    report = run(
        args.dataset.resolve(),
        args.output.resolve(),
        embedding_model_dir=args.embedding_model,
        reranker_model_dir=args.reranker_model,
        recall_limit=args.recall_limit,
        support_threshold=args.support_threshold,
        condition_threshold=args.condition_threshold,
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
