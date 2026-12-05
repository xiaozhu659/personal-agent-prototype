"""Offline Qwen retrieval diagnostic over versioned fictional entries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

from local_embedding import load_local_embedding_provider
from profile_fields import Entry
from retrieval import (
    _cosine, _eligible_entries, search_entries,
)


LEGACY_SEMANTIC_ACCEPT_SCORE = 0.58
LEGACY_SEMANTIC_RELATIVE_MARGIN = 0.06


def _entry(row: dict) -> Entry:
    return Entry(
        id=row["id"], content=row["content"], category=row["category"],
        status=row["status"], source_type="合成资料", source_ref=row["id"],
        recorded_at="2026-12-05", scene=row["scene"], condition=row["condition"],
        confidence="中", sensitivity="低", last_confirmed_at="2026-12-05",
        source_scope="仅本次虚构诊断",
    )


def _run_case(entries: list[Entry], provider, case: dict) -> dict:
    eligible = _eligible_entries(
        entries, case["question"], "大学宿舍分配",
        case["category"], case["status"], case["active_condition"],
    )
    query_vector = provider.embed_query(case["question"])
    document_vectors = provider.embed_documents([item.content for item in eligible])
    scores = [
        {
            "id": item.id,
            "cosine": round(_cosine(query_vector, vector), 6),
        }
        for item, vector in zip(eligible, document_vectors)
    ]
    scores.sort(key=lambda row: (-row["cosine"], row["id"]))
    actual = search_entries(
        entries, case["question"], "大学宿舍分配",
        category=case["category"], status=case["status"],
        active_condition=case["active_condition"], vector_provider=provider,
    )
    keyword = search_entries(
        entries, case["question"], "大学宿舍分配",
        category=case["category"], status=case["status"],
        active_condition=case["active_condition"], retrieval_mode="keyword",
    )
    actual_ids = [item.id for item, _score in actual]
    expected = set(case["expected_ids"])
    actual_set = set(actual_ids)
    return {
        "id": case["id"],
        "question": case["question"],
        "active_condition": case["active_condition"],
        "expected_ids": case["expected_ids"],
        "gate": {
            "input_entries": len(entries),
            "eligible_entries": len(eligible),
            "excluded_ids": sorted(
                item.id for item in entries if item.id not in {row.id for row in eligible}
            ),
        },
        "qwen_scores": scores,
        "qwen_returned_ids": actual_ids,
        "keyword_returned_ids": [item.id for item, _score in keyword],
        "hit": actual_set == expected,
        "miss_ids": sorted(expected - actual_set),
        "false_positive_ids": sorted(actual_set - expected),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "qwen_retrieval_diagnostic_dev_v1.json",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    data = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True or data.get("purpose") != "development_retrieval_diagnostic_only":
        raise ValueError("diagnostic requires the versioned fictional development dataset")
    entries = [_entry(row) for row in data["entries"]]
    provider = load_local_embedding_provider()
    results = [_run_case(entries, provider, case) for case in data["cases"]]
    report = {
        "dataset": str(args.dataset.resolve()),
        "version": data["version"],
        "synthetic_only": True,
        "development_only": True,
        "retrieval_mode": "vector",
        "acceptance_rule": {
            "metric": "cosine_similarity",
            "accept_threshold": LEGACY_SEMANTIC_ACCEPT_SCORE,
            "relative_margin": LEGACY_SEMANTIC_RELATIVE_MARGIN,
            "lexical_or_alias_effects": "none",
            "ordering": "accept near-top candidates, then cosine descending and entry id",
        },
        "model_api_requests": 0,
        "network_requests": 0,
        "fallbacks": 0,
        "cases": results,
        "summary": {
            "cases": len(results),
            "expected_nonempty_cases": sum(bool(row["expected_ids"]) for row in results),
            "hits": sum(row["hit"] for row in results),
            "misses": sum(bool(row["miss_ids"]) for row in results),
            "false_positive_cases": sum(bool(row["false_positive_ids"]) for row in results),
            "keyword_exact_cases": sum(
                set(row["keyword_returned_ids"]) == set(row["expected_ids"])
                for row in results
            ),
        },
        "limitations": [
            "This is a small development diagnostic, not a blind or permanent acceptance set.",
            "It checks retrieval wiring and candidate acceptance, not generation quality or personal similarity.",
            "No real profile, interview answer, screenshot, key, or external API was used.",
        ],
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
