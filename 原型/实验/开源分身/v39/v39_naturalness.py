"""Read-only diagnostics for concise answer organization.

The v39 diagnostics never rewrite or reject a candidate for style. They expose
length, declaration shape, repeated principles, and paired uncertainty paths so
the unchanged v38 host contract remains the sole acceptance boundary.
"""

from __future__ import annotations

from collections import Counter
import importlib.util
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (
    PROTOTYPE,
    HERE.parent / "v38",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from v38_typed import render_candidate as render_candidate_v38


FACT_ANCHOR_TYPES = frozenset(("quote", "quantity"))
EXPLANATORY_TYPES = frozenset((
    "inference_text",
    "general_norm_text",
    "unknown_text",
    "conditional_undecided",
    "negated_attribution",
    "proposal",
))
EXPLANATORY_TARGET = 2
SAVED_SOURCES = (
    (
        "v36",
        SHARED / "v36" / "v36_typed.py",
        SHARED / "v36" / "artifacts"
        / "synthetic-development-20261219T030421364118Z.json",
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


def diagnose_candidate(
    raw: dict,
    context: dict,
    *,
    rendered: str | None = None,
    render=render_candidate_v38,
) -> dict:
    """Describe answer organization without changing the accepted candidate."""
    if rendered is None:
        rendered = render(raw, context)
    claims = raw["claims"]
    type_counts = Counter(claim["type"] for claim in claims)
    anchors = [claim for claim in claims if claim["type"] in FACT_ANCHOR_TYPES]
    explanatory = [claim for claim in claims if claim["type"] in EXPLANATORY_TYPES]
    principle_counts = Counter(
        principle
        for claim in explanatory
        for principle in claim.get("principle_ids", [])
    )
    repeated_principles = {
        key: count
        for key, count in sorted(principle_counts.items())
        if count > 1
    }
    general_principles = {
        principle
        for claim in claims
        if claim["type"] == "general_norm_text"
        for principle in claim.get("principle_ids", [])
    }
    proposal_principles = {
        principle
        for claim in claims
        if claim["type"] == "proposal"
        for principle in claim.get("principle_ids", [])
    }
    has_unknown_text = type_counts["unknown_text"] > 0
    has_unknown_conditional = any(
        claim["type"] == "conditional_undecided"
        and claim.get("status") == "unknown"
        for claim in claims
    )

    attention_codes = []
    if len(explanatory) > EXPLANATORY_TARGET:
        attention_codes.append("EXPLANATORY_CLAIMS_OVER_TARGET")
    if type_counts["general_norm_text"] > 1:
        attention_codes.append("MULTIPLE_GENERAL_NORMS")
    if repeated_principles:
        attention_codes.append("REPEATED_PRINCIPLE")
    if general_principles & proposal_principles:
        attention_codes.append("GENERAL_NORM_AND_PROPOSAL_SHARE_PRINCIPLE")
    if has_unknown_text and has_unknown_conditional:
        attention_codes.append("UNKNOWN_TEXT_WITH_UNKNOWN_CONDITIONAL")

    return {
        "diagnostic_only": True,
        "host_validation_changed": False,
        "candidate_mutated": False,
        "rendered_chars": len(rendered),
        "total_claims": len(claims),
        "fact_anchor_claims": len(anchors),
        "explanatory_claims": len(explanatory),
        "explanation_target": EXPLANATORY_TARGET,
        "general_norm_claims": type_counts["general_norm_text"],
        "unknown_text_claims": type_counts["unknown_text"],
        "unknown_conditional_claims": sum(
            claim["type"] == "conditional_undecided"
            and claim.get("status") == "unknown"
            for claim in claims
        ),
        "claim_types": dict(sorted(type_counts.items())),
        "principle_mentions_in_explanations": sum(principle_counts.values()),
        "repeated_principle_ids": repeated_principles,
        "general_and_proposal_principle_overlap": sorted(
            general_principles & proposal_principles
        ),
        "attention_codes": attention_codes,
        "human_review_advised": bool(attention_codes),
        "quality_judgment": False,
    }


def aggregate_diagnostics(rows: list[dict]) -> dict:
    if not rows:
        raise ValueError("自然度诊断聚合至少需要一条候选")
    lengths = [row["rendered_chars"] for row in rows]
    attention = Counter(
        code for row in rows for code in row["attention_codes"]
    )
    return {
        "candidates": len(rows),
        "rendered_chars": {
            "min": min(lengths),
            "median": statistics.median(lengths),
            "mean": round(statistics.mean(lengths), 1),
            "max": max(lengths),
        },
        "over_200_chars": sum(value > 200 for value in lengths),
        "over_300_chars": sum(value > 300 for value in lengths),
        "over_explanation_target": sum(
            row["explanatory_claims"] > EXPLANATORY_TARGET for row in rows
        ),
        "multiple_general_norms": sum(
            row["general_norm_claims"] > 1 for row in rows
        ),
        "any_repeated_principle_id": sum(
            bool(row["repeated_principle_ids"]) for row in rows
        ),
        "with_human_review_attention": sum(
            row["human_review_advised"] for row in rows
        ),
        "attention_code_counts": dict(sorted(attention.items())),
        "mutations_applied": 0,
    }


def _load_renderer(label: str, path: Path):
    name = f"_v39_saved_{label}_typed"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载历史渲染器：{label}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module.render_candidate


def saved_cohort_report() -> dict:
    """Re-analyze the fourteen already-saved host-valid v36-v38 candidates."""
    rows = []
    for version, renderer_path, report_path in SAVED_SOURCES:
        render = _load_renderer(version, renderer_path)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        for row in report["rows"]:
            if row.get("candidate_valid") is not True:
                continue
            context = {
                "question": row["question"],
                "evidence": row["evidence"],
                "facts": row["facts"],
            }
            diagnostic = diagnose_candidate(
                row["candidate"], context, render=render,
            )
            rows.append({
                "version": version,
                "id": row["id"],
                **diagnostic,
            })
    return {
        "format": "v39-saved-naturalness-diagnostics-v1",
        "read_only": True,
        "network_requests": 0,
        "aggregate": aggregate_diagnostics(rows),
        "rows": rows,
    }


def main() -> None:
    print(json.dumps(saved_cohort_report(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()


__all__ = [
    "EXPLANATORY_TARGET",
    "EXPLANATORY_TYPES",
    "FACT_ANCHOR_TYPES",
    "aggregate_diagnostics",
    "diagnose_candidate",
    "saved_cohort_report",
]
