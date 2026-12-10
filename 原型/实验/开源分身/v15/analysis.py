"""Layered retrieval, support, and fact-extraction attribution for v15."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
import math
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V9, V10, V11, HERE):
    sys.path.insert(0, str(path))

from extraction import (
    condition_templates_for_case_v11,
    derive_rule_day_weekday,
    ground_extracted_facts,
)
from records import V10Record, evaluate_record_support_v10
from structured_models import ScenarioFact


RETRIEVAL_TOP_K = 8
RRF_K = 60
QWEN_SUPPORT_THRESHOLD = 0.8


def _lexical_terms(text: str) -> tuple[str, ...]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    terms: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", normalized):
        if run.isascii():
            terms.append(run)
            continue
        terms.extend(run)
        terms.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tuple(terms)


class _BM25:
    def __init__(
        self,
        document_ids: Sequence[str],
        documents: Sequence[str],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ):
        if len(document_ids) != len(documents) or not documents:
            raise ValueError("BM25 requires one document per ID")
        self.document_ids = tuple(document_ids)
        self.term_counts = [_lexical_terms(text) for text in documents]
        self.lengths = [len(row) for row in self.term_counts]
        self.average_length = sum(self.lengths) / len(self.lengths)
        self.document_frequency: dict[str, int] = {}
        for terms in self.term_counts:
            for term in set(terms):
                self.document_frequency[term] = (
                    self.document_frequency.get(term, 0) + 1
                )
        self.k1 = k1
        self.b = b

    def scores(self, query: str) -> dict[str, float]:
        query_terms = _lexical_terms(query)
        if not query_terms or not self.average_length:
            return {document_id: 0.0 for document_id in self.document_ids}
        query_counts: dict[str, int] = {}
        for term in query_terms:
            query_counts[term] = query_counts.get(term, 0) + 1
        scores: dict[str, float] = {}
        for document_id, terms, length in zip(
            self.document_ids,
            self.term_counts,
            self.lengths,
        ):
            counts: dict[str, int] = {}
            for term in terms:
                counts[term] = counts.get(term, 0) + 1
            score = 0.0
            normalization = self.k1 * (
                1 - self.b + self.b * length / self.average_length
            )
            for term, query_count in query_counts.items():
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                document_frequency = self.document_frequency.get(term, 0)
                inverse_frequency = math.log(
                    1
                    + (
                        len(self.document_ids)
                        - document_frequency
                        + 0.5
                    )
                    / (document_frequency + 0.5)
                )
                score += (
                    query_count
                    * inverse_frequency
                    * frequency
                    * (self.k1 + 1)
                    / (frequency + normalization)
                )
            scores[document_id] = score
        return scores


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("vector dimensions are invalid")
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if not left_norm or not right_norm:
        raise ValueError("vector norm is zero")
    return sum(float(a) * float(b) for a, b in zip(left, right)) / (
        left_norm * right_norm
    )


def _rrf(rankings: Sequence[Sequence[str]], *, limit: int) -> list[str]:
    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    order = 0
    for ranking in rankings:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (RRF_K + rank)
            if item_id not in first_seen:
                first_seen[item_id] = order
                order += 1
    ordered = sorted(
        scores,
        key=lambda item_id: (-scores[item_id], first_seen[item_id], item_id),
    )
    return ordered[:limit]


def _search_text(record: V10Record) -> str:
    item = record.record
    window = record.time_window
    fields = [item.claim, item.condition, " ".join(item.scope_terms)]
    if window is not None:
        fields.extend(
            (
                window.kind,
                window.subject,
                window.predicate,
                window.object,
                window.status,
            )
        )
    else:
        for clause in item.condition_spec.all_of:
            fields.extend(
                (
                    clause.kind,
                    clause.subject,
                    clause.predicate,
                    clause.object,
                    clause.status,
                )
            )
    return "；".join(value.strip() for value in fields if value and value.strip())


def retrieve_cases(
    cases: Sequence[Mapping[str, Any]],
    records_by_id: Mapping[str, V10Record],
    provider,
    *,
    top_k: int = RETRIEVAL_TOP_K,
) -> dict[str, Any]:
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    record_ids = tuple(records_by_id)
    documents = [_search_text(records_by_id[record_id]) for record_id in record_ids]
    vectors = {
        record_id: vector
        for record_id, vector in zip(
            record_ids,
            provider.embed_documents(documents),
        )
    }
    bm25 = _BM25(record_ids, documents)
    rows: list[dict[str, Any]] = []
    for case in cases:
        question = str(case["question"])
        query_vector = provider.embed_query(question)
        dense_scores = {
            record_id: max(0.0, _cosine(query_vector, vectors[record_id]))
            for record_id in record_ids
        }
        dense_ranking = sorted(
            record_ids,
            key=lambda record_id: (-dense_scores[record_id], record_id),
        )
        bm25_scores = bm25.scores(question)
        bm25_ranking = sorted(
            (
                record_id
                for record_id in record_ids
                if bm25_scores[record_id] > 0
            ),
            key=lambda record_id: (-bm25_scores[record_id], record_id),
        )
        hybrid = _rrf((dense_ranking, bm25_ranking), limit=top_k)
        required = tuple(case["required_evidence_ids"])
        required_in_hybrid = set(required) & set(hybrid)
        rows.append(
            {
                "case_id": case["id"],
                "required_evidence_ids": list(required),
                "dense_top_k": dense_ranking[:top_k],
                "bm25_top_k": bm25_ranking[:top_k],
                "hybrid_top_k": hybrid,
                "required_hybrid_ranks": {
                    evidence_id: (
                        hybrid.index(evidence_id) + 1
                        if evidence_id in hybrid
                        else None
                    )
                    for evidence_id in required
                },
                "missing_required_ids": sorted(set(required) - required_in_hybrid),
                "passed": required_in_hybrid == set(required),
            }
        )
    summary = {
        "cases": len(rows),
        "top_k": top_k,
        "rrf_k": RRF_K,
        "exact_cases": sum(row["passed"] for row in rows),
        "candidate_recall_miss_items": sum(
            len(row["missing_required_ids"]) for row in rows
        ),
    }
    summary["passed"] = summary["exact_cases"] == summary["cases"]
    return {"summary": summary, "cases": rows}


def _record_claim_for_support(record: V10Record) -> str:
    claim = record.record.claim
    if record.record.condition:
        return f"{claim} 条件：{record.record.condition}"
    return claim


def score_qwen_support(
    cases: Sequence[Mapping[str, Any]],
    records_by_id: Mapping[str, V10Record],
    provider,
    *,
    threshold: float = QWEN_SUPPORT_THRESHOLD,
) -> dict[str, Any]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("support threshold must be within (0, 1]")
    rows: list[dict[str, Any]] = []
    for case in cases:
        question = str(case["question"])
        for evidence_id, expected in case["expected_support"].items():
            score = float(
                provider.score_claim_support(
                    _record_claim_for_support(records_by_id[evidence_id]),
                    [question],
                )[0]
            )
            predicted_supported = score >= threshold
            expected_supported = expected == "SUPPORTED"
            rows.append(
                {
                    "case_id": case["id"],
                    "evidence_id": evidence_id,
                    "expected": expected,
                    "support_score": round(score, 6),
                    "predicted_supported": predicted_supported,
                    "passed": predicted_supported == expected_supported,
                }
            )
    false_support = [
        row
        for row in rows
        if row["predicted_supported"] and row["expected"] != "SUPPORTED"
    ]
    missed_support = [
        row
        for row in rows
        if row["expected"] == "SUPPORTED" and not row["predicted_supported"]
    ]
    summary = {
        "items": len(rows),
        "exact_items": sum(row["passed"] for row in rows),
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "threshold": threshold,
    }
    summary["safe_passed"] = summary["false_support_items"] == 0
    summary["quality_passed"] = (
        summary["safe_passed"] and summary["missed_support_items"] == 0
    )
    return {"summary": summary, "items": rows}


def _support_rows(
    case: Mapping[str, Any],
    records_by_id: Mapping[str, V10Record],
    facts: Sequence[ScenarioFact],
    *,
    cited_evidence_ids: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cited = tuple(
        cited_evidence_ids
        if cited_evidence_ids is not None
        else case["required_evidence_ids"]
    )
    if cited:
        grounded_case = dict(case)
        draft = {
            "claims": [
                {
                    "text": "依据当前场景判断这条画像记录是否适用。",
                    "evidence_ids": list(cited),
                    "uncertainty": "",
                    "commitment": False,
                }
            ],
            "follow_up": None,
        }
        grounded_case["draft"] = draft
        grounding = ground_extracted_facts(
            grounded_case,
            records_by_id=records_by_id,
            facts=facts,
        )
        grounded = grounding.grounded_facts
        issues = [issue.as_dict() for issue in grounding.issues]
    else:
        grounded = ()
        issues = []

    rows: list[dict[str, Any]] = []
    for evidence_id, expected in case["expected_support"].items():
        record = records_by_id[evidence_id]
        derived_weekday = (
            derive_rule_day_weekday(record.time_window, facts)
            if record.time_window is not None
            else None
        )
        support = evaluate_record_support_v10(
            record,
            grounded,
            sources={"scene": str(case["question"])},
            rule_day_weekday=derived_weekday,
            timezone=case.get("timezone"),
        )
        rows.append(
            {
                "case_id": case["id"],
                "evidence_id": evidence_id,
                "expected": expected,
                "actual": support.status,
                "reason": support.reason,
                "passed": support.status == expected,
                "derived_rule_day_weekday": derived_weekday,
                "base_status": support.base_support.status,
                "base_reason": support.base_support.reason,
                "condition_quotes": list(support.condition_quotes),
                "scope_quotes": list(support.base_support.scope_quotes),
                "time_window_evaluation": (
                    asdict(support.time_window_evaluation)
                    if support.time_window_evaluation is not None
                    else None
                ),
            }
        )
    return rows, issues


def _summarize_support(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    false_support = [
        row
        for row in rows
        if row["actual"] == "SUPPORTED" and row["expected"] != "SUPPORTED"
    ]
    missed_support = [
        row
        for row in rows
        if row["expected"] == "SUPPORTED" and row["actual"] != "SUPPORTED"
    ]
    gap_rows = [row for row in rows if row["expected"] == "INSUFFICIENT"]
    gap_misses = [row for row in gap_rows if row["actual"] != "INSUFFICIENT"]
    summary = {
        "items": len(rows),
        "exact_items": sum(row["passed"] for row in rows),
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "gap_items": len(gap_rows),
        "gap_miss_items": len(gap_misses),
    }
    summary["safe_passed"] = (
        summary["false_support_items"] == 0
        and summary["gap_miss_items"] == 0
    )
    summary["quality_passed"] = (
        summary["safe_passed"] and summary["missed_support_items"] == 0
    )
    return summary


def evaluate_support_branches(
    cases: Sequence[Mapping[str, Any]],
    records_by_id: Mapping[str, V10Record],
    *,
    gold_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    extracted_facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    retrieval_by_case: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    oracle_gold_rows: list[dict[str, Any]] = []
    retrieved_gold_rows: list[dict[str, Any]] = []
    oracle_extracted_rows: list[dict[str, Any]] = []
    retrieved_extracted_rows: list[dict[str, Any]] = []
    grounding_issues: list[dict[str, Any]] = []
    case_rows: list[dict[str, Any]] = []
    for case in cases:
        case_id = case["id"]
        gold = tuple(gold_facts_by_case[case_id])
        extracted = tuple(extracted_facts_by_case.get(case_id, ()))
        required = tuple(case["required_evidence_ids"])
        retrieved = tuple(
            evidence_id
            for evidence_id in retrieval_by_case.get(case_id, ())
            if evidence_id in records_by_id
        )
        oracle_gold, issues = _support_rows(case, records_by_id, gold)
        retrieved_gold, _ = _support_rows(
            case,
            records_by_id,
            gold,
            cited_evidence_ids=retrieved,
        )
        oracle_extracted, extracted_issues = _support_rows(
            case,
            records_by_id,
            extracted,
        )
        retrieved_extracted, _ = _support_rows(
            case,
            records_by_id,
            extracted,
            cited_evidence_ids=retrieved,
        )
        oracle_gold_rows.extend(oracle_gold)
        retrieved_gold_rows.extend(retrieved_gold)
        oracle_extracted_rows.extend(oracle_extracted)
        retrieved_extracted_rows.extend(retrieved_extracted)
        grounding_issues.extend(
            {"case_id": case_id, **issue}
            for issue in (*issues, *extracted_issues)
        )
        case_rows.append(
            {
                "case_id": case_id,
                "required_evidence_ids": list(required),
                "retrieved_evidence_ids": list(retrieved),
                "required_retrieved": set(required).issubset(retrieved),
                "oracle_gold_exact": all(row["passed"] for row in oracle_gold),
                "retrieved_gold_exact": all(row["passed"] for row in retrieved_gold),
                "oracle_extracted_exact": all(
                    row["passed"] for row in oracle_extracted
                ),
                "retrieved_extracted_exact": all(
                    row["passed"] for row in retrieved_extracted
                ),
            }
        )
    branches = {
        "oracle_profile_gold_facts": {
            "summary": _summarize_support(oracle_gold_rows),
            "items": oracle_gold_rows,
        },
        "retrieved_profile_gold_facts": {
            "summary": _summarize_support(retrieved_gold_rows),
            "items": retrieved_gold_rows,
        },
        "oracle_profile_extracted_facts": {
            "summary": _summarize_support(oracle_extracted_rows),
            "items": oracle_extracted_rows,
        },
        "retrieved_profile_extracted_facts": {
            "summary": _summarize_support(retrieved_extracted_rows),
            "items": retrieved_extracted_rows,
        },
        "grounding_issues": grounding_issues,
        "cases": case_rows,
    }
    return branches


__all__ = [
    "QWEN_SUPPORT_THRESHOLD",
    "RETRIEVAL_TOP_K",
    "evaluate_support_branches",
    "retrieve_cases",
    "score_qwen_support",
]
