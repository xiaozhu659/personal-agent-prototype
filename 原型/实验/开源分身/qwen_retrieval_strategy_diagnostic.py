"""Compare generic Qwen query instructions on a fresh synthetic development set."""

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
THRESHOLDS = (0.54, 0.56, 0.58, 0.60, 0.62)
MARGINS = (0.04, 0.06, 0.08, 0.10)


def _entry(row: dict) -> Entry:
    return Entry(
        id=row["id"], content=row["content"], category=row["category"],
        status=row["status"], source_type="合成资料", source_ref=row["id"],
        recorded_at="2026-12-05", scene=row["scene"], condition=row["condition"],
        confidence="中", sensitivity="低", last_confirmed_at="2026-12-05",
        source_scope="仅本次虚构开发诊断",
    )


def _validate(data: dict) -> None:
    if data.get("synthetic_only") is not True:
        raise ValueError("strategy diagnostic requires synthetic-only data")
    if data.get("purpose") != "development_retrieval_diagnostic_only":
        raise ValueError("strategy diagnostic requires a development-only dataset")
    entries = data.get("entries")
    cases = data.get("cases")
    instructions = data.get("instructions")
    if not isinstance(entries, list) or not isinstance(cases, list) or not isinstance(instructions, list):
        raise ValueError("dataset sections are invalid")
    entry_ids = [row.get("id") for row in entries]
    if len(entry_ids) != len(set(entry_ids)) or not all(
        isinstance(item, str) and item.startswith("QD2-E") for item in entry_ids
    ):
        raise ValueError("entry ids must be unique synthetic development ids")
    if not instructions or not all(
        isinstance(row, dict) and isinstance(row.get("id"), str)
        and isinstance(row.get("instruction"), str) and row["instruction"].strip()
        for row in instructions
    ):
        raise ValueError("instruction candidates are invalid")
    for case in cases:
        expected = case.get("expected_ids") if isinstance(case, dict) else None
        if not isinstance(expected, list) or not set(expected).issubset(entry_ids):
            raise ValueError("case expected ids are invalid")


def _case_scores(
    entries: list[Entry], case: dict, provider, instruction: str,
) -> tuple[list[Entry], list[dict]]:
    provider.query_instruction = instruction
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
    return eligible, scores


def _accept(scores: list[dict], threshold: float, margin: float) -> list[str]:
    if not scores or scores[0]["cosine"] < threshold:
        return []
    top_score = scores[0]["cosine"]
    return [
        row["id"] for row in scores
        if row["cosine"] >= threshold and top_score - row["cosine"] <= margin
    ]


def _summarize_strategy(rows: list[dict], threshold: float, margin: float) -> dict:
    outcomes = []
    for row in rows:
        expected = set(row["expected_ids"])
        actual = set(_accept(row["scores"], threshold, margin))
        outcomes.append({
            "id": row["id"],
            "expected_ids": sorted(expected),
            "returned_ids": sorted(actual, key=lambda item: (
                next(index for index, score in enumerate(row["scores"])
                     if score["id"] == item),
                item,
            )),
            "miss_ids": sorted(expected - actual),
            "false_positive_ids": sorted(actual - expected),
            "exact": actual == expected,
        })
    relevant = [
        next(score["cosine"] for score in row["scores"] if score["id"] == expected)
        for row in rows for expected in row["expected_ids"]
    ]
    negative_maxima = [
        row["scores"][0]["cosine"] if row["scores"] else 0.0
        for row in rows if not row["expected_ids"]
    ]
    return {
        "threshold": threshold,
        "relative_margin": margin,
        "exact_cases": sum(row["exact"] for row in outcomes),
        "miss_cases": sum(bool(row["miss_ids"]) for row in outcomes),
        "false_positive_cases": sum(bool(row["false_positive_ids"]) for row in outcomes),
        "relevant_target_min": round(min(relevant), 6) if relevant else None,
        "relevant_target_mean": round(sum(relevant) / len(relevant), 6) if relevant else None,
        "negative_control_max": round(max(negative_maxima), 6) if negative_maxima else None,
        "outcomes": outcomes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "qwen_retrieval_diagnostic_dev_v2.json",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--threshold", type=float, default=LEGACY_SEMANTIC_ACCEPT_SCORE)
    parser.add_argument("--margin", type=float, default=LEGACY_SEMANTIC_RELATIVE_MARGIN)
    args = parser.parse_args(argv)
    dataset = args.dataset.resolve()
    data = json.loads(dataset.read_text(encoding="utf-8"))
    _validate(data)
    entries = [_entry(row) for row in data["entries"]]
    provider = load_local_embedding_provider()
    strategies = []
    score_rows_by_strategy = {}
    for strategy in data["instructions"]:
        rows = []
        for case in data["cases"]:
            eligible, scores = _case_scores(
                entries, case, provider, strategy["instruction"],
            )
            rows.append({
                **case,
                "gate": {
                    "input_entry_ids": [item.id for item in entries],
                    "eligible_entry_ids": [item.id for item in eligible],
                    "excluded_entry_ids": sorted(
                        item.id for item in entries if item.id not in {row.id for row in eligible}
                    ),
                },
                "scores": scores,
            })
        score_rows_by_strategy[strategy["id"]] = rows
        strategies.append({
            "id": strategy["id"],
            "instruction": strategy["instruction"],
            "rule_sweep": [
                _summarize_strategy(rows, threshold, margin)
                for threshold in THRESHOLDS for margin in MARGINS
            ],
        })

    chosen = next(
        (
            strategy for strategy in strategies
            if any(summary["threshold"] == args.threshold
                   and summary["relative_margin"] == args.margin
                   for summary in strategy["rule_sweep"])
        ),
        None,
    )
    if chosen is None:
        raise ValueError("chosen threshold must be one of the development sweep values")
    chosen_rows = score_rows_by_strategy[chosen["id"]]
    provider.query_instruction = chosen["instruction"]
    case_diagnostics = []
    for row in chosen_rows:
        accepted = search_entries(
            entries, row["question"], "大学宿舍分配",
            category=row["category"], status=row["status"],
            active_condition=row["active_condition"], vector_provider=provider,
        )
        case_diagnostics.append({
            "id": row["id"],
            "topic": row["topic"],
            "variant": row["variant"],
            "question": row["question"],
            "applicability_filter": row["gate"],
            "expected_ids": row["expected_ids"],
            "cosines": row["scores"],
            "threshold": args.threshold,
            "relative_margin": args.margin,
            "accepted_ids": [item.id for item, _score in accepted],
            "accepted_scores": [
                {"id": item.id, "cosine": round(score, 6)} for item, score in accepted
            ],
            "miss_ids": sorted(
                set(row["expected_ids"]) - {item.id for item, _score in accepted}
            ),
            "false_positive_ids": sorted(
                {item.id for item, _score in accepted} - set(row["expected_ids"])
            ),
        })
    selected_summary = next(
        summary for summary in chosen["rule_sweep"]
        if summary["threshold"] == args.threshold
        and summary["relative_margin"] == args.margin
    )
    report = {
        "dataset": str(dataset),
        "version": data["version"],
        "synthetic_only": True,
        "development_only": True,
        "retrieval_mode": "vector",
        "model": "Qwen3-Embedding-0.6B",
        "model_api_requests": 0,
        "network_requests": 0,
        "fallbacks": 0,
        "strategies": strategies,
        "selected_strategy": chosen["id"],
        "selected_threshold": args.threshold,
        "selected_relative_margin": args.margin,
        "selected_summary": selected_summary,
        "cases": case_diagnostics,
        "limitations": [
            "This is a small synthetic development diagnostic, not a final blind set.",
            "It tests candidate retrieval only, not naturalness, inference quality, or personal similarity.",
            "No real profile, interview answer, screenshot, key, external API, or human rating was used.",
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
