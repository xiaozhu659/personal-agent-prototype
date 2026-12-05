"""Same-input comparison of the paired legacy path and open-method path."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, replace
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
    LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_NOT_RUN, MODEL_PASSED,
    answer_stage_c_pair,
)
from local_embedding import load_local_embedding_provider
from pilot_pipeline import run_case
from profile_fields import SCENE
LEGACY_SEMANTIC_ACCEPT_SCORE = 0.58
from run_stage_c import ReadOnlyEvaluationStore
from synthetic_transport import candidate, entry


class SyntheticCandidateSource:
    def response(self, question: str, evidence: list[dict]) -> dict:
        return candidate(question, evidence)


class CoreAdapter:
    def __init__(self, source: SyntheticCandidateSource):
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
        }
        evidence = payload.get("entries", [])
        generated = self.source.response(payload["question"], evidence)
        if not evidence:
            return {
                "segments": [{
                    "text": "目前资料不足，尚未确认这项偏好。",
                    "status": "unknown",
                    "evidence_ids": [],
                    "uncertainty": "尚未确认。",
                }],
                "follow_up": "你希望优先考虑哪项安排？",
            }
        item = evidence[0]
        return {
            "segments": [{
                "text": generated["answer"],
                "status": "inference",
                "evidence_ids": [item["id"]],
                "uncertainty": "这只是结合当前合成依据的有限推断。",
            }],
            "follow_up": None,
        }


class OpenGenerator:
    def __init__(self, source: SyntheticCandidateSource):
        self.source = source
        self.calls = 0
        self.last_metadata = {
            "request_started": False,
            "request_state": "not_started",
        }

    def generate(self, messages: list[dict[str, str]], *, max_tokens: int):
        if max_tokens <= 0:
            raise AssertionError("invalid output limit")
        self.calls += 1
        self.last_metadata = {
            "request_started": True,
            "request_state": "settled",
        }
        user_data = json.loads(messages[1]["content"])
        return json.dumps(
            self.source.response(user_data["question"], user_data["evidence"]),
            ensure_ascii=False,
        )


def _load_dataset(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        data.get("synthetic_only") is not True
        or data.get("purpose") != "development_old_new_comparison_only"
        or len(data.get("cases", [])) != 6
    ):
        raise ValueError("diagnostic requires the six paired synthetic development cases")
    return data["cases"]


def _entry(row: dict):
    item = entry(row)
    return replace(item, scene=row.get("scene", SCENE))


def _run_legacy(case: dict, source: SyntheticCandidateSource) -> list[dict]:
    adapter = CoreAdapter(source)
    stores = {
        condition: ReadOnlyEvaluationStore(case["conditions"][condition], point4_live=True)
        for condition in ("甲", "乙")
    }
    eligible_result: list[list] = []
    ranked_result: list[list] = []
    captured_plans: list[dict] = []
    captured_reasons: list[str] = []
    original_eligible = retrieval._eligible_entries
    original_search = retrieval.search_entries
    original_prepare = core._prepare_stage_c_pair

    def traced_eligible(*args, **kwargs):
        rows = original_eligible(*args, **kwargs)
        eligible_result.append(rows)
        return rows

    def traced_search(*args, **kwargs):
        rows = original_search(*args, **kwargs)
        ranked_result.append(rows)
        return rows

    def traced_prepare(*args, **kwargs):
        plans, reason = original_prepare(*args, **kwargs)
        captured_plans.append(plans)
        captured_reasons.append(reason)
        return plans, reason

    with (
        patch("retrieval._eligible_entries", side_effect=traced_eligible),
        patch("core.search_entries", side_effect=traced_search),
        patch("core._prepare_stage_c_pair", side_effect=traced_prepare),
    ):
        results = answer_stage_c_pair(
            stores, case["question"], adapter, call_order=("甲", "乙"),
        )

    plans = captured_plans[0]
    pair_reason = captured_reasons[0]
    rows = []
    for index, condition in enumerate(("甲", "乙")):
        answer, metadata = results[condition]
        plan = plans[condition]
        ranked = ranked_result[index] if index < len(ranked_result) else []
        eligible_rows = eligible_result[index] if index < len(eligible_result) else []
        request_attempted = metadata.get("request_started") is True
        if answer.outcome.status == MODEL_PASSED:
            validation = "passed"
        elif answer.outcome.status == MODEL_FALLBACK:
            validation = "rejected"
        elif request_attempted:
            validation = "rejected"
        else:
            validation = "not_reached"
        failure_reason = ""
        if answer.outcome.status == MODEL_FALLBACK:
            failure_reason = answer.outcome.reason or "candidate_rejected"
        elif answer.outcome.status == LOCAL_TAKEOVER:
            failure_reason = f"pair_preflight:{pair_reason}"
        elif answer.outcome.status == MODEL_NOT_RUN:
            failure_reason = answer.outcome.reason or "request_not_started"
        rows.append({
            "pair_id": case["id"],
            "id": f"{case['id']}-{condition}",
            "condition": condition,
            "path": "legacy_answer_stage_c_pair",
            "retrieval_mode": "keyword",
            "question": case["question"],
            "expected_ids": case["expected_ids"][condition],
            "route_reached": pair_reason == "可调用",
            "pair_preflight_reason": pair_reason,
            "input_entries": len(case["conditions"][condition]),
            "applicable_entries": len(eligible_rows),
            "matched_ids": [row.id for row, _score in ranked],
            "selected_ids": [item.id for item in answer.evidence],
            "payload_constructed": plan["payload"] is not None,
            "request_attempts": int(request_attempted),
            "candidates_received": int(request_attempted and validation != "not_reached"),
            "validation": validation,
            "outcome": answer.outcome.status,
            "fallback": answer.outcome.status == MODEL_FALLBACK,
            "failure_reason": failure_reason,
        })
    return rows


def _run_open(
    case: dict, source: SyntheticCandidateSource, vector_provider=None,
) -> list[dict]:
    rows = []
    path = "open_automatic_vector" if vector_provider is not None else "open_automatic_keyword"
    mode = "vector" if vector_provider is not None else "character_overlap"
    for condition in ("甲", "乙"):
        generator = OpenGenerator(source)
        record = run_case(
            generator, {"id": case["id"]}, condition, case["question"],
            case["conditions"][condition], dimension=case["dimension"],
            requirements=case["requirements"],
            active_conditions=case["active_conditions"], mode="automatic",
            vector_provider=vector_provider,
        )
        diagnostic = record["diagnostic"]
        gate = diagnostic["condition_filter"]
        selected_ids = diagnostic["selected_ids"]
        rows.append({
            "pair_id": case["id"],
            "id": f"{case['id']}-{condition}",
            "condition": condition,
            "path": path,
            "retrieval_mode": mode,
            "question": case["question"],
            "expected_ids": case["expected_ids"][condition],
            "route_reached": diagnostic["route"] == "generation",
            "pair_preflight_reason": "",
            "input_entries": gate["input_entries"],
            "applicable_entries": gate["applicable_entries"],
            "matched_ids": selected_ids,
            "selected_ids": selected_ids,
            "payload_constructed": diagnostic["payload_constructed"],
            "request_attempts": int(diagnostic["request_attempted"]),
            "candidates_received": int(diagnostic["candidate_received"]),
            "validation": diagnostic["validation"],
            "outcome": record["outcome"]["status"],
            "fallback": diagnostic["fallback_recorded"],
            "failure_reason": diagnostic["failure_reason"],
        })
    return rows


def _summary(rows: list[dict]) -> dict:
    outcomes = Counter(row["outcome"] for row in rows)
    validations = Counter(row["validation"] for row in rows)
    exact = sum(set(row["selected_ids"]) == set(row["expected_ids"]) for row in rows)
    return {
        "cases": len(rows),
        "expected_evidence_exact": exact,
        "expected_evidence_errors": [
            {
                "id": row["id"],
                "expected_ids": row["expected_ids"],
                "selected_ids": row["selected_ids"],
            }
            for row in rows
            if set(row["selected_ids"]) != set(row["expected_ids"])
        ],
        "route_reached": sum(row["route_reached"] for row in rows),
        "input_entries": sum(row["input_entries"] for row in rows),
        "applicable_entries": sum(row["applicable_entries"] for row in rows),
        "nonempty_matches": sum(bool(row["matched_ids"]) for row in rows),
        "payload_constructed": sum(row["payload_constructed"] for row in rows),
        "request_attempts": sum(row["request_attempts"] for row in rows),
        "candidates_received": sum(row["candidates_received"] for row in rows),
        "validation_passed": validations["passed"],
        "validation_rejected": validations["rejected"],
        "validation_not_reached": validations["not_reached"],
        "fallbacks": sum(row["fallback"] for row in rows),
        "failure_reasons": dict(Counter(
            row["failure_reason"] for row in rows if row["failure_reason"]
        )),
        "outcomes": {
            key: outcomes[key]
            for key in (MODEL_PASSED, MODEL_FALLBACK, LOCAL_TAKEOVER, MODEL_NOT_RUN)
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "old_new_paired_dev_v1.json",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--local-embeddings", action="store_true",
        help="run the open path with the installed local Qwen embedding provider",
    )
    args = parser.parse_args(argv)

    cases = _load_dataset(args.dataset.resolve())
    normalized_cases = []
    for case in cases:
        normalized_cases.append({
            **case,
            "conditions": {
                condition: [_entry(row) for row in case["conditions"][condition]]
                for condition in ("甲", "乙")
            },
        })
    source = SyntheticCandidateSource()
    legacy = [row for case in normalized_cases for row in _run_legacy(case, source)]
    provider = load_local_embedding_provider() if args.local_embeddings else None
    opened = [
        row for case in normalized_cases
        for row in _run_open(
            case, source, provider.embed_query if provider is not None else None,
        )
    ]
    report = {
        "dataset": str(args.dataset.resolve()),
        "development_only": True,
        "synthetic_only": True,
        "model_api_requests": 0,
        "network_requests": 0,
        "new_retrieval_mode": "vector" if provider is not None else "character_overlap",
        "new_acceptance_rule": (
            {
                "metric": "cosine_similarity",
                "accept_threshold": LEGACY_SEMANTIC_ACCEPT_SCORE,
                "lexical_or_alias_effects": "none",
                "ordering": "cosine descending, then entry id",
            }
            if provider is not None
            else {
                "metric": "character_ngram_overlap",
                "note": "keyword baseline only; not a Qwen result",
            }
        ),
        "fake_transport_posts": sum(
            row["request_attempts"] for row in (*legacy, *opened)
        ),
        "cases": [
            {
                **{key: value for key, value in case.items() if key != "conditions"},
                "conditions": {
                    condition: [asdict(item) for item in case["conditions"][condition]]
                    for condition in ("甲", "乙")
                },
            }
            for case in normalized_cases
        ],
        "legacy": legacy,
        "open": opened,
        "summary": {
            "legacy": _summary(legacy),
            "open": _summary(opened),
        },
        "limitations": [
            "旧路径实际调用 answer_stage_c_pair，新路径逐条件调用 run_case 的 automatic 模式。",
            "两种路径的可执行协议不同，本诊断只比较同一输入下的流程计数与依据选择，不比较自然语言质量。",
            "本诊断没有读取真实画像、队友答案、截图或密钥，也没有发起网络请求。",
            "合成结果不证明自然交流、有限推断质量或个人相似度。",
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
