"""Read-only naturalness audit over already-saved host-valid v36-v38 candidates."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re
import statistics
import sys


HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
SOURCES = (
    (
        "v36",
        SHARED / "v36" / "v36_typed.py",
        SHARED / "v36" / "artifacts" / "synthetic-development-20261219T030421364118Z.json",
    ),
    (
        "v37",
        SHARED / "v37" / "v37_typed.py",
        SHARED / "探针" / "v37-generation-six-v1" / "artifacts"
        / "generation-six-20261219T031716356224Z.json",
    ),
    (
        "v38",
        SHARED / "v38" / "v38_typed.py",
        SHARED / "探针" / "v38-generation-three-v1" / "artifacts"
        / "generation-three-20261219T032435526625Z.json",
    ),
)
_SENTENCE_END = re.compile(r"[。！？!?]+")
_DEFAULT_WORDING = re.compile(r"这只是可纠正的通用默认")


def load_renderer(label: str, path: Path):
    name = f"_audit_{label}_typed"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module.render_candidate


def sentence_count(text: str) -> int:
    return len([item for item in _SENTENCE_END.split(text) if item.strip()])


def analyze_row(version: str, row: dict, rendered: str) -> dict:
    claims = row["candidate"]["claims"]
    kinds = Counter(claim["type"] for claim in claims)
    principles = Counter(
        principle
        for claim in claims
        for principle in claim.get("principle_ids", [])
    )
    uncertainties = [
        claim["uncertainty"]
        for claim in claims
        if isinstance(claim.get("uncertainty"), str) and claim["uncertainty"].strip()
    ]
    follow_up = row["candidate"].get("follow_up")
    return {
        "version": version,
        "id": row["id"],
        "category": row["category"],
        "rendered_chars": len(rendered),
        "sentences": sentence_count(rendered),
        "claims": len(claims),
        "claim_types": dict(sorted(kinds.items())),
        "general_norm_claims": kinds["general_norm_text"],
        "general_default_wording": len(_DEFAULT_WORDING.findall(rendered)),
        "uncertainty_fields": len(uncertainties),
        "principles_total_mentions": sum(principles.values()),
        "distinct_principles": len(principles),
        "repeated_principle_ids": {
            key: value for key, value in sorted(principles.items()) if value > 1
        },
        "follow_up_chars": len(follow_up) if isinstance(follow_up, str) else 0,
        "rendered": rendered,
    }


def compress_candidate(candidate: dict) -> dict:
    """Simulation only: keep at most one general norm and prefer a real proposal."""
    compressed = deepcopy(candidate)
    claims = compressed["claims"]
    has_unknown_conditional = any(
        claim["type"] == "conditional_undecided" and claim.get("status") == "unknown"
        for claim in claims
    )
    proposal_principles = {
        principle
        for claim in claims
        if claim["type"] == "proposal"
        for principle in claim.get("principle_ids", [])
    }
    generic_seen = 0
    kept = []
    for claim in claims:
        if claim["type"] == "unknown_text" and has_unknown_conditional:
            continue
        if claim["type"] != "general_norm_text":
            kept.append(claim)
            continue
        principles = set(claim.get("principle_ids", []))
        if proposal_principles and principles & proposal_principles:
            continue
        if generic_seen:
            continue
        generic_seen += 1
        kept.append(claim)
    compressed["claims"] = kept
    return compressed


def aggregate(rows: list[dict]) -> dict:
    lengths = [row["rendered_chars"] for row in rows]
    claims = [row["claims"] for row in rows]
    return {
        "candidates": len(rows),
        "versions": dict(sorted(Counter(row["version"] for row in rows).items())),
        "rendered_chars": {
            "min": min(lengths),
            "median": statistics.median(lengths),
            "mean": round(statistics.mean(lengths), 1),
            "max": max(lengths),
        },
        "claims": {
            "median": statistics.median(claims),
            "mean": round(statistics.mean(claims), 1),
            "max": max(claims),
        },
        "over_3_claims": sum(value > 3 for value in claims),
        "over_4_claims": sum(value > 4 for value in claims),
        "over_200_chars": sum(value > 200 for value in lengths),
        "over_300_chars": sum(value > 300 for value in lengths),
        "at_least_2_general_norms": sum(
            row["general_norm_claims"] >= 2 for row in rows
        ),
        "at_least_2_default_phrases": sum(
            row["general_default_wording"] >= 2 for row in rows
        ),
        "any_repeated_principle_id": sum(
            bool(row["repeated_principle_ids"]) for row in rows
        ),
        "with_follow_up": sum(row["follow_up_chars"] > 0 for row in rows),
        "claim_type_totals": dict(sorted(Counter(
            kind
            for row in rows
            for kind in row["claim_types"]
            for _ in range(row["claim_types"][kind])
        ).items())),
    }


def compressed_aggregate(rows: list[dict]) -> dict:
    compressed = [row["compressed"] for row in rows]
    lengths = [row["rendered_chars"] for row in compressed]
    claims = [row["claims"] for row in compressed]
    return {
        "rendered_chars": {
            "min": min(lengths),
            "median": statistics.median(lengths),
            "mean": round(statistics.mean(lengths), 1),
            "max": max(lengths),
        },
        "claims": {
            "median": statistics.median(claims),
            "mean": round(statistics.mean(claims), 1),
            "max": max(claims),
        },
        "over_200_chars": sum(value > 200 for value in lengths),
        "over_300_chars": sum(value > 300 for value in lengths),
        "candidates_changed": sum(
            before["claims"] != after["claims"]
            for before, after in zip(rows, compressed)
        ),
        "claims_removed": sum(
            before["claims"] - after["claims"]
            for before, after in zip(rows, compressed)
        ),
    }


def main() -> None:
    rows = []
    for version, renderer_path, report_path in SOURCES:
        render = load_renderer(version, renderer_path)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        for row in report["rows"]:
            if row.get("candidate_valid") is not True:
                continue
            context = {
                "question": row["question"],
                "evidence": row["evidence"],
                "facts": row["facts"],
            }
            rendered = render(row["candidate"], context)
            analysis = analyze_row(version, row, rendered)
            compressed_candidate = compress_candidate(row["candidate"])
            compressed_row = {**row, "candidate": compressed_candidate}
            compressed_render = render(compressed_candidate, context)
            analysis["compressed"] = analyze_row(
                version, compressed_row, compressed_render
            )
            rows.append(analysis)
    aggregate_result = aggregate(rows)
    aggregate_result["simulated_compression"] = compressed_aggregate(rows)
    print(json.dumps({
        "format": "v36-v38-naturalness-audit-v1",
        "read_only": True,
        "network_requests": 0,
        "aggregate": aggregate_result,
        "rows": rows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
