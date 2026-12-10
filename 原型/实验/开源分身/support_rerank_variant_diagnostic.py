"""Compare generic support-reranker input representations on v4.

Candidates, model, and accept boundary stay fixed. The diagnostic only compares
how the same canonical record is presented to the reranker.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
LONG_TERM = PROTOTYPE / "实验" / "长期记忆"
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(LONG_TERM))

from graphiti_v4_ab import _entry, _evaluate_case, _load_dataset, _network_disabled
from local_reranker import LocalRerankerProvider, SUPPORT_INSTRUCTION
from profile_fields import SCENE
from retrieval import SUPPORT_ACCEPT_SCORE, _support_document


DEFAULT_DATASET = (
    PROTOTYPE / "实验" / "开源分身" / "cases" / "reranker_retrieval_dev_v4.json"
)
DEFAULT_MANIFEST = (
    PROTOTYPE
    / "实验"
    / "长期记忆"
    / "artifacts"
    / "graphiti-ab-v4-manifest.json"
)

GENERAL_PARTIAL_SUPPORT_INSTRUCTION = (
    "Decide whether the Document contains information from the profile owner "
    "that can be used to answer the Query. A direct choice, preference, "
    "boundary, action, time, place, quantity, reason, or arrangement counts, "
    "even when it answers only one material part of the Query. A document that "
    "merely shares a topic, concern, object, or room without answering the "
    "Query does not count."
)
BROAD_IMPLICATION_INSTRUCTION = (
    "Decide whether the Document contains personal information that answers "
    "or constrains any material part of the Query. Use ordinary semantic "
    "implication rather than requiring shared wording: a preference or boundary "
    "may constrain a choice, a fact or habit may affect acceptability, and a "
    "communication or conflict habit may answer how the profile owner would "
    "respond. Topical overlap alone is not enough."
)
EVIDENCE_PROBE_INSTRUCTION = (
    "Decide whether the Document can be used as evidence when answering the "
    "Query. It counts when it supplies at least one relevant choice, preference, "
    "boundary, action, time, quantity, reason, condition, or personal habit, "
    "even if the whole Query is not answered. Judge the ordinary meaning rather "
    "than lexical overlap."
)
EVIDENCE_PROBE_ZH_INSTRUCTION = (
    "判断这段个人记录能否作为回答问题的依据。只要它提供一个相关的本人选择、"
    "偏好、边界、行动、时间、数量、原因、条件或习惯，就算相关，不要求回答整个"
    "问题。不要只因为词语表面重合就接受。"
)
PARTIAL_SUPPORT_ZH_INSTRUCTION = (
    "判断这段个人记录是否包含可用于回答问题的本人信息。直接的选择、偏好、边界、"
    "行动、时间、地点、数量、原因或安排都算，即使只回答问题的一部分也算；仅仅"
    "涉及相近主题、对象或场所则不算。"
)
ACTION_RESPONSE_INSTRUCTION = (
    "Decide whether the Document can serve as evidence about what the profile "
    "owner would do, say, accept, refuse, or prefer in the situation described "
    "by the Query. A habit, boundary, value, preference, or fact may count when "
    "ordinary reasoning connects it to that situation. Topical overlap alone "
    "is not enough."
)
ACCEPTABILITY_INSTRUCTION = (
    "Decide whether the Document can support a judgment about whether the "
    "situation or proposal in the Query is acceptable to the profile owner. "
    "A boundary, preference, usual schedule, constraint, or fact may count when "
    "it has a clear bearing on that judgment. Topical overlap alone is not enough."
)


@dataclass(frozen=True)
class Variant:
    name: str
    instruction: str
    document_style: str

    def document(self, row: dict) -> str:
        if self.document_style == "structured_before":
            return (
                f"类别：{row['category']}\n"
                f"适用条件：{row['condition'] or '无'}\n"
                f"记录：{row['content']}"
            )
        if self.document_style == "content_only":
            return row["content"]
        if self.document_style == "owner_record":
            return f"本人画像记录：{row['content']}"
        if self.document_style == "metadata_after":
            return (
                f"记录：{row['content']}\n"
                f"类别：{row['category']}\n"
                f"适用条件：{row['condition'] or '无'}"
            )
        raise ValueError("unknown document style")


VARIANTS = (
    Variant("structured_existing", SUPPORT_INSTRUCTION, "structured_before"),
    Variant("content_existing", SUPPORT_INSTRUCTION, "content_only"),
    Variant(
        "content_partial_support",
        GENERAL_PARTIAL_SUPPORT_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "content_broad_implication",
        BROAD_IMPLICATION_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "content_evidence_probe",
        EVIDENCE_PROBE_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "content_evidence_probe_zh",
        EVIDENCE_PROBE_ZH_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "owner_record_evidence_probe_zh",
        EVIDENCE_PROBE_ZH_INSTRUCTION,
        "owner_record",
    ),
    Variant(
        "content_partial_support_zh",
        PARTIAL_SUPPORT_ZH_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "content_action_response",
        ACTION_RESPONSE_INSTRUCTION,
        "content_only",
    ),
    Variant(
        "content_acceptability",
        ACCEPTABILITY_INSTRUCTION,
        "content_only",
    ),
)


def _load_manifest(path: Path, dataset_path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("dataset_sha256") is None:
        raise ValueError("manifest is missing its dataset hash")
    if manifest.get("recall_limit") != 8:
        raise ValueError("variant diagnostic requires the frozen Top 8")
    if manifest.get("support_accept_score") != SUPPORT_ACCEPT_SCORE:
        raise ValueError("variant diagnostic requires the frozen accept boundary")
    if manifest.get("dataset") and Path(manifest["dataset"]).resolve() != dataset_path:
        raise ValueError("manifest points to a different dataset")
    return manifest


def _summary(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    expected = sum(len(value["expected_ids"]) for value in values)
    gate_miss = sum(len(value["gate_miss_ids"]) for value in values)
    candidate_miss = sum(len(value["candidate_miss_ids"]) for value in values)
    support_miss = sum(len(value["support_miss_ids"]) for value in values)
    false_accept = sum(len(value["false_accept_ids"]) for value in values)
    return {
        "cases": len(values),
        "exact_cases": sum(value["exact"] for value in values),
        "expected_items": expected,
        "gate_miss_items": gate_miss,
        "candidate_recall_miss_items": candidate_miss,
        "all_recall_miss_items": gate_miss + candidate_miss,
        "support_miss_items": support_miss,
        "false_accept_items": false_accept,
        "false_accept_cases": sum(
            bool(value["false_accept_ids"]) for value in values
        ),
        "multi_evidence": {
            "cases": sum(len(value["expected_ids"]) >= 2 for value in values),
            "exact_cases": sum(
                value["exact"]
                for value in values
                if len(value["expected_ids"]) >= 2
            ),
        },
    }


def run_variants(
    dataset_path: Path,
    manifest_path: Path,
    output_path: Path,
    *,
    reranker_model_dir: Path | None = None,
    variant_names: tuple[str, ...] | None = None,
) -> dict:
    data = _load_dataset(dataset_path)
    manifest = _load_manifest(manifest_path, dataset_path)
    rows_by_id = {row["id"]: row for row in manifest["entries"]}
    baseline = {row["id"]: row for row in manifest["baseline_cases"]}
    entries = [
        _entry(row, source_scope="仅v4支持性重排表示诊断")
        for row in data["entries"]
    ]
    entry_by_id = {entry.id: entry for entry in entries}
    selected_variants = tuple(
        variant
        for variant in VARIANTS
        if variant_names is None or variant.name in variant_names
    )
    unknown_names = set(variant_names or ()) - {
        variant.name for variant in selected_variants
    }
    if unknown_names:
        raise ValueError(f"unknown variants: {', '.join(sorted(unknown_names))}")

    reranker = LocalRerankerProvider(reranker_model_dir)
    load_started = time.perf_counter()
    with _network_disabled():
        reranker._load()
    load_seconds = time.perf_counter() - load_started

    case_rows = []
    score_started = time.perf_counter()
    with _network_disabled():
        for case in data["cases"]:
            base = baseline[case["id"]]
            candidate_ids = list(base["candidate_ids"])
            case_result = {
                "id": case["id"],
                "question": case["question"],
                "candidate_ids": candidate_ids,
            }
            for variant in selected_variants:
                documents = [
                    variant.document(rows_by_id[entry_id])
                    for entry_id in candidate_ids
                ]
                raw_scores = (
                    list(reranker._score_support(
                        case["question"],
                        documents,
                        variant.instruction,
                    ))
                    if documents else []
                )
                support_scores = dict(zip(candidate_ids, raw_scores))
                case_result[variant.name] = _evaluate_case(
                    case,
                    rows_by_id,
                    base["eligible_ids"],
                    candidate_ids,
                    support_scores,
                )
            case_rows.append(case_result)
    score_seconds = time.perf_counter() - score_started

    report = {
        "format": "support-rerank-variant-diagnostic-v1",
        "date": "2026-12-07",
        "synthetic_only": True,
        "purpose": "v4_development_generic_representation_diagnostic",
        "dataset_sha256": manifest["dataset_sha256"],
        "frozen_parameters": {
            "candidate_limit": 8,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
            "model": "Qwen3-Reranker-0.6B",
            "candidates": "same Qwen baseline Top 8 for every variant",
        },
        "variants": [
            {
                "name": variant.name,
                "document_style": variant.document_style,
                "instruction": variant.instruction,
            }
            for variant in selected_variants
        ],
        "runtime": {
            "load_seconds": round(load_seconds, 3),
            "score_seconds": round(score_seconds, 3),
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "summaries": {
            variant.name: _summary(case_rows, variant.name)
            for variant in selected_variants
        },
        "cases": case_rows,
        "limitations": [
            "This is a development diagnostic, not independent validation.",
            "The candidate set and accept threshold are fixed.",
            "The chosen representation must be frozen before another fresh set is opened.",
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
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reranker-model-dir", type=Path)
    parser.add_argument(
        "--variants",
        nargs="+",
        choices=tuple(variant.name for variant in VARIANTS),
    )
    args = parser.parse_args(argv)

    report = run_variants(
        args.dataset.expanduser().resolve(),
        args.manifest.expanduser().resolve(),
        args.output.expanduser().resolve(),
        reranker_model_dir=args.reranker_model_dir,
        variant_names=tuple(args.variants) if args.variants else None,
    )
    print(json.dumps({
        "summaries": report["summaries"],
        "runtime": report["runtime"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
