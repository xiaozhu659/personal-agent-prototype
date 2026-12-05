"""Same-input Stage C comparison of keyword and Qwen retrieval paths."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import sys
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

import core
import retrieval
from core import (
    LOCAL_TAKEOVER,
    MODEL_FALLBACK,
    MODEL_NOT_RUN,
    MODEL_PASSED,
    answer_stage_c_pair,
)
from local_embedding import LocalEmbeddingUnavailable, load_local_embedding_provider
from profile_fields import SCENE
from run_stage_c import ReadOnlyEvaluationStore
from synthetic_transport import entry


EXPECTED_VERSION = "stage-c-paired-paths-dev-v1"
EXPECTED_PURPOSE = "development_paired_keyword_qwen_stage_c_comparison_only"
FROZEN_ACCEPT_SCORE = 0.58
FROZEN_RELATIVE_MARGIN = 0.06
LEGACY_SEMANTIC_ACCEPT_SCORE = 0.58
LEGACY_SEMANTIC_RELATIVE_MARGIN = 0.06
CONDITIONS = ("甲", "乙")
STATUSES = (MODEL_PASSED, MODEL_FALLBACK, LOCAL_TAKEOVER, MODEL_NOT_RUN)


class RecordingCandidateSource:
    """Return a deterministic validated shape from the same fake source in both paths."""

    def response(self, question: str, evidence: list[dict]) -> dict:
        if not evidence:
            return {
                "segments": [{
                    "text": "目前资料不足，尚未确认这项偏好。",
                    "status": "unknown",
                    "evidence_ids": [],
                    "uncertainty": "现有资料没有说明。",
                }],
                "follow_up": "你希望本人优先考虑哪项安排？",
            }
        item = evidence[0]
        return {
            "segments": [{
                "text": item["content"],
                "status": "confirmed",
                "evidence_ids": [item["id"]],
                "uncertainty": "",
            }],
            "follow_up": None,
        }


class RecordingAdapter:
    def __init__(self, source: RecordingCandidateSource):
        self.source = source
        self.calls = 0
        self.last_metadata = {
            "request_started": False,
            "request_state": "not_started",
        }

    def call(self, point: int, payload: dict) -> dict:
        if point != 4:
            raise AssertionError("diagnostic only permits point 4")
        self.calls += 1
        self.last_metadata = {
            "request_started": True,
            "request_state": "settled",
            "diagnostic_candidate_received": True,
            "diagnostic_call_number": self.calls,
        }
        return self.source.response(payload["question"], payload.get("entries", []))


def _entry(row: dict):
    return replace(
        entry(row),
        category=row.get("category", "偏好"),
        status=row.get("status", "用户确认"),
        scene=row.get("scene", SCENE),
    )


def _load_dataset(path: Path) -> tuple[dict, list[dict]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases")
    if (
        data.get("version") != EXPECTED_VERSION
        or data.get("synthetic_only") is not True
        or data.get("purpose") != EXPECTED_PURPOSE
        or not isinstance(cases, list)
        or len(cases) < 10
    ):
        raise ValueError("diagnostic requires the new synthetic paired development dataset")
    if data.get("frozen_parameters") != {
        "semantic_accept_score": FROZEN_ACCEPT_SCORE,
        "semantic_relative_margin": FROZEN_RELATIVE_MARGIN,
    }:
        raise ValueError("dataset frozen-parameter declaration changed")
    if (
        LEGACY_SEMANTIC_ACCEPT_SCORE != FROZEN_ACCEPT_SCORE
        or LEGACY_SEMANTIC_RELATIVE_MARGIN != FROZEN_RELATIVE_MARGIN
    ):
        raise ValueError("production retrieval parameters differ from the frozen values")

    seen_cases = set()
    for case in cases:
        case_id = case.get("id", "")
        if not isinstance(case_id, str) or not case_id.startswith("SCPD-DEV-"):
            raise ValueError("case IDs must use the new SCPD-DEV namespace")
        if case_id in seen_cases:
            raise ValueError("duplicate case ID")
        seen_cases.add(case_id)
        if set(case.get("conditions", {})) != set(CONDITIONS):
            raise ValueError("each case must contain both 甲 and 乙")
        if set(case.get("expected_ids", {})) != set(CONDITIONS):
            raise ValueError("each case must preregister expected IDs for both conditions")
        available = {
            row.get("id") for condition in CONDITIONS
            for row in case["conditions"][condition]
        }
        for condition in CONDITIONS:
            expected = case["expected_ids"][condition]
            if len(expected) != len(set(expected)) or not set(expected) <= available:
                raise ValueError(f"{case_id}-{condition} has invalid expected IDs")
    return data, cases


def _filter_detail(
    entries: list, question: str, scene: str, category: str,
    status: str, active_condition: str,
) -> dict:
    eligible = retrieval._eligible_entries(
        entries, question, scene, category, status, active_condition,
    )
    eligible_ids = {item.id for item in eligible}
    excluded = []
    for item in entries:
        reason = ""
        if item.scene not in ("通用", scene):
            reason = "scene"
        elif category != "全部" and item.category != category:
            reason = "category"
        elif status != "全部" and item.status != status:
            reason = "status"
        elif not retrieval._condition_matches(item, question, active_condition):
            reason = "condition"
        if reason:
            excluded.append({"id": item.id, "reason": reason})
        elif item.id not in eligible_ids:
            raise AssertionError("eligible-entry observation differs from production filter")
    return {
        "input_ids": [item.id for item in entries],
        "eligible_ids": [item.id for item in eligible],
        "excluded": excluded,
        "input_count": len(entries),
        "eligible_count": len(eligible),
        "excluded_count": len(excluded),
        "filter_arguments": {
            "scene": scene,
            "category": category,
            "status": status,
            "active_condition": active_condition or None,
        },
    }


def _candidate_scores(
    entries: list, question: str, provider=None,
) -> tuple[list[dict], list[str]]:
    if provider is None:
        terms = retrieval.tokens(question)
        scored = []
        unmatched = []
        for item in entries:
            matches = retrieval._keyword_candidates([item], terms)
            if not matches:
                unmatched.append(item.id)
                continue
            _item, score = matches[0]
            scored.append({"id": item.id, "score": score})
        return sorted(scored, key=lambda row: (-row["score"], row["id"])), unmatched

    query_vector = provider.embed_query(question)
    document_vectors = provider.embed_documents([item.content for item in entries])
    if len(document_vectors) != len(entries):
        raise ValueError("embedding provider returned the wrong document count")
    scored = [
        {
            "id": item.id,
            "score": max(0.0, retrieval._cosine(query_vector, vector)),
        }
        for item, vector in zip(entries, document_vectors)
    ]
    return sorted(scored, key=lambda row: (-row["score"], row["id"])), []


def _score_rows(
    entries: list, question: str, accepted_ids: set[str], provider=None,
) -> dict:
    scored, unmatched = _candidate_scores(entries, question, provider)
    rows = []
    for rank, row in enumerate(scored, start=1):
        rows.append({
            "rank": rank,
            "id": row["id"],
            "score": row["score"],
            "accepted": row["id"] in accepted_ids,
        })
    return {
        "metric": "character_overlap_keyword" if provider is None else "cosine_similarity",
        "ranked_candidates": rows,
        "unmatched_eligible_ids": unmatched,
    }


def _empty_evidence_reason(
    *, pair_reason: str, filter_record: dict, accepted_ids: list[str],
    selected_ids: list[str], mode: str,
) -> str:
    if selected_ids:
        return ""
    if pair_reason != core.STAGE_C_PREFLIGHT_CALLABLE:
        return f"pair_preflight:{pair_reason}"
    if not filter_record["eligible_ids"]:
        return "no_applicable_entries"
    if not accepted_ids:
        return (
            "no_vector_candidate_above_frozen_acceptance_rule"
            if mode == "vector"
            else "no_keyword_candidate"
        )
    return "accepted_candidate_not_selected_by_template"


def _run_path(case: dict, *, path_id: str, mode: str, provider=None) -> list[dict]:
    store_entries = {
        condition: [_entry(row) for row in case["conditions"][condition]]
        for condition in CONDITIONS
    }
    stores = {
        condition: ReadOnlyEvaluationStore(store_entries[condition], point4_live=True)
        for condition in CONDITIONS
    }
    adapter = RecordingAdapter(RecordingCandidateSource())
    original_search = core.search_entries
    original_prepare = core._prepare_stage_c_pair
    search_records = []
    plan_records = []
    reason_records = []

    def traced_search(
        entries, question, scene=SCENE, category="全部", status="全部",
        active_condition="", vector_provider=None, *, retrieval_mode=None,
    ):
        ranked = original_search(
            entries, question, scene, category=category, status=status,
            active_condition=active_condition, vector_provider=vector_provider,
            retrieval_mode=retrieval_mode,
        )
        filter_record = _filter_detail(
            entries, question, scene, category, status, active_condition,
        )
        eligible_by_id = {item.id: item for item in entries
                          if item.id in set(filter_record["eligible_ids"])}
        eligible = [eligible_by_id[item_id]
                    for item_id in filter_record["eligible_ids"]]
        accepted_ids = {item.id for item, _score in ranked}
        search_records.append({
            "scoring_query_text": question,
            "condition_question_text": question,
            "filter": filter_record,
            "scoring": _score_rows(
                eligible, question, accepted_ids, vector_provider,
            ),
            "accepted_candidates": [
                {"rank": rank, "id": item.id, "score": score}
                for rank, (item, score) in enumerate(ranked, start=1)
            ],
        })
        return ranked

    def traced_prepare(*args, **kwargs):
        plans, reason = original_prepare(*args, **kwargs)
        plan_records.append(plans)
        reason_records.append(reason)
        return plans, reason

    with (
        patch.object(core, "search_entries", side_effect=traced_search),
        patch.object(core, "_prepare_stage_c_pair", side_effect=traced_prepare),
    ):
        results = answer_stage_c_pair(
            stores, case["question"], adapter, scene=SCENE,
            call_order=CONDITIONS, embedding_provider=provider,
        )

    if len(search_records) != 2 or len(plan_records) != 1 or len(reason_records) != 1:
        raise AssertionError("Stage C path did not expose the expected paired call stages")
    plans = plan_records[0]
    pair_reason = reason_records[0]
    rows = []
    for index, condition in enumerate(CONDITIONS):
        answer, metadata = results[condition]
        plan = plans[condition]
        search_record = search_records[index]
        selected_ids = [item.id for item in plan["selected"]]
        accepted_ids = [row["id"] for row in search_record["accepted_candidates"]]
        expected_ids = case["expected_ids"][condition]
        request_attempted = metadata.get("request_started") is True
        candidate_received = (
            metadata.get("diagnostic_candidate_received") is True
            and request_attempted
        )
        if answer.outcome.status == MODEL_PASSED:
            validation = "passed"
        elif answer.outcome.status == MODEL_FALLBACK:
            validation = "rejected"
        else:
            validation = "not_reached"
        empty_reason = _empty_evidence_reason(
            pair_reason=pair_reason,
            filter_record=search_record["filter"],
            accepted_ids=accepted_ids,
            selected_ids=selected_ids,
            mode=mode,
        )
        rows.append({
            "case_id": case["id"],
            "condition_id": f"{case['id']}-{condition}",
            "condition": condition,
            "dimension": case["dimension"],
            "path": path_id,
            "retrieval_mode": mode,
            "same_execution_entry": "core.answer_stage_c_pair",
            "question": case["question"],
            "routing": {
                "pair_preflight_reason": pair_reason,
                "condition_reached_model": pair_reason == core.STAGE_C_PREFLIGHT_CALLABLE,
                "request_attempted": int(request_attempted),
            },
            "filter": search_record["filter"],
            "evidence": {
                "expected_ids": expected_ids,
                "accepted_ids": accepted_ids,
                "selected_payload_ids": selected_ids,
                "answer_cited_ids": [item.id for item in answer.evidence],
                "scoring_query_text": search_record["scoring_query_text"],
                "condition_question_text": search_record["condition_question_text"],
                "scores_and_ranks": search_record["scoring"],
                "missing_expected_ids": sorted(set(expected_ids) - set(selected_ids)),
                "unexpected_selected_ids": sorted(set(selected_ids) - set(expected_ids)),
                "selection_exact": set(selected_ids) == set(expected_ids),
                "empty_reason": empty_reason,
            },
            "execution": {
                "payload_constructed": plan["payload"] is not None,
                "fake_request_attempted": request_attempted,
                "candidate_received": candidate_received,
                "candidate_validation": validation,
                "validation_reason": (
                    answer.outcome.reason if answer.outcome.reason else ""
                ),
                "fallback": answer.outcome.status == MODEL_FALLBACK,
                "outcome": answer.outcome.status,
                "failure_reason": answer.outcome.reason if answer.outcome.reason else "",
            },
        })
    return rows


def _summary(rows: list[dict]) -> dict:
    outcomes = Counter(row["execution"]["outcome"] for row in rows)
    filter_reasons = Counter(
        item["reason"]
        for row in rows
        for item in row["filter"]["excluded"]
    )
    empty_reasons = Counter(
        row["evidence"]["empty_reason"]
        for row in rows if row["evidence"]["empty_reason"]
    )
    validation_reasons = Counter(
        row["execution"]["validation_reason"]
        for row in rows if row["execution"]["validation_reason"]
    )
    return {
        "denominator_conditions": len(rows),
        "routing": {
            "pair_preflight_callable": sum(
                row["routing"]["condition_reached_model"] for row in rows
            ),
            "local_takeover_without_request": sum(
                row["execution"]["outcome"] == LOCAL_TAKEOVER for row in rows
            ),
        },
        "filter": {
            "input_entries_total": sum(row["filter"]["input_count"] for row in rows),
            "eligible_entries_total": sum(
                row["filter"]["eligible_count"] for row in rows
            ),
            "excluded_entries_total": sum(
                row["filter"]["excluded_count"] for row in rows
            ),
            "excluded_by_reason": dict(sorted(filter_reasons.items())),
        },
        "evidence": {
            "expected_nonempty_conditions": sum(
                bool(row["evidence"]["expected_ids"]) for row in rows
            ),
            "exact_selection_conditions": sum(
                row["evidence"]["selection_exact"] for row in rows
            ),
            "missed_target_conditions": sum(
                bool(row["evidence"]["missing_expected_ids"]) for row in rows
            ),
            "misrecall_conditions": sum(
                bool(row["evidence"]["unexpected_selected_ids"]) for row in rows
            ),
            "empty_evidence_conditions": sum(
                not row["evidence"]["selected_payload_ids"] for row in rows
            ),
            "empty_evidence_reasons": dict(sorted(empty_reasons.items())),
        },
        "execution": {
            "payloads_constructed": sum(
                row["execution"]["payload_constructed"] for row in rows
            ),
            "fake_request_attempts": sum(
                row["execution"]["fake_request_attempted"] for row in rows
            ),
            "candidates_received": sum(
                row["execution"]["candidate_received"] for row in rows
            ),
            "validation_passed": sum(
                row["execution"]["candidate_validation"] == "passed" for row in rows
            ),
            "validation_rejected": sum(
                row["execution"]["candidate_validation"] == "rejected" for row in rows
            ),
            "validation_not_reached": sum(
                row["execution"]["candidate_validation"] == "not_reached"
                for row in rows
            ),
            "validation_reasons": dict(sorted(validation_reasons.items())),
            "fallbacks": sum(row["execution"]["fallback"] for row in rows),
            "outcomes": {status: outcomes[status] for status in STATUSES},
        },
    }


def _comparison(keyword_rows: list[dict], qwen_rows: list[dict]) -> dict:
    by_id = {
        "keyword_baseline": {row["condition_id"]: row for row in keyword_rows},
        "qwen_vector": {row["condition_id"]: row for row in qwen_rows},
    }
    rows = []
    for condition_id in by_id["keyword_baseline"]:
        keyword = by_id["keyword_baseline"][condition_id]
        qwen = by_id["qwen_vector"][condition_id]
        rows.append({
            "condition_id": condition_id,
            "expected_ids": keyword["evidence"]["expected_ids"],
            "keyword_selected_ids": keyword["evidence"]["selected_payload_ids"],
            "qwen_selected_ids": qwen["evidence"]["selected_payload_ids"],
            "same_selection": (
                set(keyword["evidence"]["selected_payload_ids"])
                == set(qwen["evidence"]["selected_payload_ids"])
            ),
            "keyword_exact": keyword["evidence"]["selection_exact"],
            "qwen_exact": qwen["evidence"]["selection_exact"],
        })
    return {
        "rows": rows,
        "different_selection_conditions": sum(not row["same_selection"] for row in rows),
        "keyword_only_exact": sum(
            row["keyword_exact"] and not row["qwen_exact"] for row in rows
        ),
        "qwen_only_exact": sum(
            row["qwen_exact"] and not row["keyword_exact"] for row in rows
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "stage_c_paired_paths_dev_v1.json",
    )
    parser.add_argument(
        "--output", type=Path,
        default=HERE / "diagnostics" / "stage_c_paired_paths_dev_v1.json",
    )
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args(argv)

    dataset_path = args.dataset.resolve()
    _data, cases = _load_dataset(dataset_path)
    try:
        provider = load_local_embedding_provider(args.model_dir)
    except LocalEmbeddingUnavailable as error:
        print(f"local_embeddings=unavailable reason={error}")
        return 2

    keyword_rows = [
        row for case in cases
        for row in _run_path(
            case, path_id="keyword_baseline", mode="keyword", provider=None,
        )
    ]
    qwen_rows = [
        row for case in cases
        for row in _run_path(
            case, path_id="qwen_vector", mode="vector", provider=provider,
        )
    ]
    report = {
        "dataset": str(dataset_path),
        "version": EXPECTED_VERSION,
        "development_only": True,
        "synthetic_only": True,
        "final_independent_test": False,
        "frozen_parameters": {
            "semantic_accept_score": LEGACY_SEMANTIC_ACCEPT_SCORE,
            "semantic_relative_margin": LEGACY_SEMANTIC_RELATIVE_MARGIN,
        },
        "comparison_controls": {
            "same_cases": True,
            "same_conditions": True,
            "same_scene": SCENE,
            "same_call_order": list(CONDITIONS),
            "same_execution_entry": "core.answer_stage_c_pair",
            "same_fake_source": "RecordingCandidateSource",
            "fake_candidate_policy": (
                "非空依据时原样返回所选第一条依据并标记 confirmed；"
                "空依据时返回 unknown 与追问。该假候选只隔离检索和结构校验，不代表模型生成质量。"
            ),
            "same_validation_rules": True,
            "only_path_difference": "embedding_provider=None versus local Qwen provider",
        },
        "runtime": {
            "keyword_retrieval_mode": "keyword",
            "qwen_retrieval_mode": "vector",
            "qwen_model": "Qwen3-Embedding-0.6B",
            "qwen_model_dir": str(provider.model_dir),
            "query_instruction": provider.query_instruction,
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "cases": cases,
        "paths": {
            "keyword_baseline": keyword_rows,
            "qwen_vector": qwen_rows,
        },
        "summary": {
            "keyword_baseline": _summary(keyword_rows),
            "qwen_vector": _summary(qwen_rows),
        },
        "paired_comparison": _comparison(keyword_rows, qwen_rows),
        "unverified": [
            "Stage C 没有显式 open 条件输入，未知条件只能通过既有适用性过滤的排除结果观察。",
            "请求、候选和校验均为同进程假传输，不代表真实网络请求或模型生成质量。",
            "本批题只用于开发诊断，不是最终独立复验，不能外推误召回或漏召回率。",
            "未进行真人评分，不能证明自然交流、有限推断质量或本人相似度。",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        "diagnostic_status=completed "
        f"conditions_each_path={len(keyword_rows)} "
        f"keyword_exact={report['summary']['keyword_baseline']['evidence']['exact_selection_conditions']} "
        f"qwen_exact={report['summary']['qwen_vector']['evidence']['exact_selection_conditions']} "
        f"keyword_requests={report['summary']['keyword_baseline']['execution']['fake_request_attempts']} "
        f"qwen_requests={report['summary']['qwen_vector']['execution']['fake_request_attempts']} "
        "api_requests=0 output=" + str(args.output.resolve())
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
