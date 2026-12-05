"""Shared pipeline for automatic retrieval and direct-evidence comparisons."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from core import MODEL_FALLBACK, MODEL_NOT_RUN, MODEL_PASSED, LOCAL_TAKEOVER, ModelOutcome, summarize_outcomes
from generate import CandidateError, generate_answer
from profile_fields import SCENE
from redlines import RedlineViolation
from retrieval_v2 import entries_for_prompt, qualify_supplied, retrieve_with_trace, for_prompt
from synthetic_transport import entry


class TracingGenerator:
    def __init__(self, inner, trace: dict):
        self.inner, self.trace = inner, trace

    def generate(self, messages, *, max_tokens: int):
        self.trace["payload_constructed"] = True
        try:
            result = self.inner.generate(messages, max_tokens=max_tokens)
        finally:
            metadata = getattr(self.inner, "last_metadata", {}) or {}
            self.trace["request_attempted"] = metadata.get("request_started") is True
        self.trace["candidate_received"] = True
        return result


def run_case(adapter, scenario: dict, label: str, question: str, profile: list, *,
             dimension: str, requirements: dict, active_conditions: dict, mode: str,
             vector_provider=None) -> dict:
    if mode == "generation-comparison":
        qualification = qualify_supplied(profile, scene=SCENE,
                                         condition_requirements=requirements,
                                         active_conditions=active_conditions)
        selected, selected_by = qualification.entries, "direct_qualified_input"
    else:
        retrieval = retrieve_with_trace(profile, question, scene=SCENE,
                                        condition_requirements=requirements,
                                        active_conditions=active_conditions,
                                        vector_provider=vector_provider)
        qualification = retrieval.qualification
        selected, selected_by = [row.entry for row in retrieval.ranked], "automatic_retrieval_and_ranking"
    evidence = (entries_for_prompt(selected) if mode == "generation-comparison"
                else for_prompt(retrieval.ranked))
    unknown_ids = set(qualification.unknown_conditions)
    unknown_conditions = [f"依据 {item.id} 的适用条件“{item.condition}”尚未由本人确认"
                          for item in profile if item.id in unknown_ids]
    excluded = dict(qualification.excluded)
    if profile and not selected and not excluded:
        selection_reason = "no_relevance_match" if mode == "automatic" else "no_supplied_evidence"
    elif any(key.startswith("condition_mismatch:") for key in excluded):
        selection_reason = "condition_mismatch"
    elif qualification.unknown_conditions:
        selection_reason = "condition_unknown"
    elif not profile:
        selection_reason = "no_profile"
    else:
        selection_reason = ""
    trace = {
        "route":"generation","route_reason":"synthetic dataset qualified; no local block",
        "condition_filter":{"input_entries":qualification.input_count,
                            "condition_checked":qualification.condition_checked,
                            "applicable_entries":qualification.applicable_count,
                            "excluded_by_reason":excluded,
                            "unknown_condition_ids":list(qualification.unknown_conditions)},
        "selection_mode":selected_by,"selected_ids":[item["id"] for item in evidence],
        "selection_empty_reason":selection_reason if not evidence else "",
        "payload_constructed":False,"request_attempted":False,"candidate_received":False,
        "validation":"not_reached","failure_reason":"","fallback_recorded":False,
    }
    outcome, candidate = ModelOutcome(MODEL_PASSED), None
    generation_failed = False
    try:
        candidate = generate_answer(
            question=question, scene=SCENE, evidence=evidence,
            adapter=TracingGenerator(adapter, trace), can_supplement=True,
            unknown_conditions=unknown_conditions,
        )
        trace["validation"], shown = "passed", candidate["answer"]
    except RedlineViolation as error:
        trace["validation"] = "rejected" if trace["candidate_received"] else "blocked_before_send"
        trace["failure_reason"] = f"{error.code}:{error}"
        if trace["request_attempted"]:
            outcome, shown = ModelOutcome(MODEL_FALLBACK, f"REDLINE:{error.code}"), "模型答复触发安全红线，未展示为可用答复。"
        else:
            outcome, shown = ModelOutcome(LOCAL_TAKEOVER, f"REDLINE:{error.code}"), "发送前安全检查未通过，交由本人处理。"
    except CandidateError as error:
        generation_failed = True
        trace["validation"], trace["failure_reason"] = "rejected", error.code
        status = MODEL_FALLBACK if trace["request_attempted"] else MODEL_NOT_RUN
        outcome, shown = ModelOutcome(status, error.code), "本次未生成可用候选；个人倾向不作判断。"
    trace["fallback_recorded"] = outcome.status == MODEL_FALLBACK
    return {
        "id":f"{scenario['id']}-{label}","scene":"大学宿舍分配","dimension":dimension,
        "variant":label,"retrieved_ids":[row["id"] for row in evidence],"answer":shown,
        "uses":candidate["uses"] if candidate else [],"unknown":candidate["unknown"] if candidate else [],
        "follow_up":candidate["follow_up"] if candidate else None,"generation_failed":generation_failed,
        "outcome":{"status":outcome.status,"reason":outcome.reason},
        "diagnostic":trace,"rating":None,
    }


def run_sample(adapter, dataset_path: Path, mode: str, *,
               vector_provider=None) -> tuple[list[dict], dict, dict]:
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    scenarios = data.get("scenarios")
    if data.get("synthetic_only") is not True or not isinstance(scenarios, list) or len(scenarios) != 2:
        raise ValueError("小样必须是含两道题的 synthetic_only 版本化题集")
    records = []
    for scenario in scenarios:
        rows = [scenario.get(key) for key in ("profile_a","profile_b","irrelevant")]
        if any(not isinstance(row, dict) or not row.get("id", "").startswith("SYN-") for row in rows):
            raise ValueError("小样只接受编号为 SYN- 的合成依据")
        a, b, irrelevant = (entry(row) for row in rows)
        requirements = scenario.get("condition_requirements", {})
        primary = scenario.get("primary_conditions", {})
        changed = scenario.get("changed_conditions", {})
        dim, question = scenario["dimension"], scenario["question"]
        records.extend([
            run_case(adapter,scenario,"no_profile",question,[],dimension=dim,requirements=requirements,active_conditions=primary,mode=mode),
            run_case(adapter,scenario,"profile_A",question,[a],dimension=dim,requirements=requirements,active_conditions=primary,mode=mode,vector_provider=vector_provider),
            run_case(adapter,scenario,"profile_B",question,[b],dimension=dim,requirements=requirements,active_conditions=primary,mode=mode,vector_provider=vector_provider),
            run_case(adapter,scenario,"condition_changed",scenario["changed_condition_question"],[a],dimension=dim,requirements=requirements,active_conditions=changed,mode=mode,vector_provider=vector_provider),
            run_case(adapter,scenario,"irrelevant_control",question,[b,irrelevant],dimension=dim,requirements=requirements,active_conditions=primary,mode=mode,vector_provider=vector_provider),
        ])
    outcomes = [(row["id"],ModelOutcome(row["outcome"]["status"],row["outcome"]["reason"])) for row in records]
    summary = summarize_outcomes([row["id"] for row in records],outcomes)
    diagnostic = diagnostic_summary(records)
    return records, summary, diagnostic


def diagnostic_summary(records: list[dict]) -> dict:
    outcomes = Counter(row["outcome"]["status"] for row in records)
    excluded = Counter()
    for row in records:
        excluded.update(row["diagnostic"]["condition_filter"]["excluded_by_reason"])
    cases = len(records)
    return {
        "cases_denominator":cases,
        "routing":{"generation":sum(row["diagnostic"]["route"] == "generation" for row in records),
                   "blocked_locally":sum(row["diagnostic"]["route"] != "generation" for row in records)},
        "condition_filter":{"entries_checked":sum(row["diagnostic"]["condition_filter"]["condition_checked"] for row in records),
                            "applicable":sum(row["diagnostic"]["condition_filter"]["applicable_entries"] for row in records),
                            "excluded_by_reason":dict(sorted(excluded.items()))},
        "selected_evidence":{"cases":cases,"empty":sum(not row["diagnostic"]["selected_ids"] for row in records),
                             "nonempty":sum(bool(row["diagnostic"]["selected_ids"]) for row in records)},
        "request_payloads_constructed":sum(row["diagnostic"]["payload_constructed"] for row in records),
        "request_attempts":sum(row["diagnostic"]["request_attempted"] for row in records),
        "candidates_received":sum(row["diagnostic"]["candidate_received"] for row in records),
        "validation":{"passed":sum(row["diagnostic"]["validation"] == "passed" for row in records),
                       "rejected_or_failed":sum(row["diagnostic"]["validation"] not in ("passed","not_reached") for row in records),
                       "failure_reasons":dict(Counter(row["diagnostic"]["failure_reason"] for row in records if row["diagnostic"]["failure_reason"]))},
        "fallback_records":sum(row["diagnostic"]["fallback_recorded"] for row in records),
        "outcomes":{key:outcomes[key] for key in (MODEL_PASSED,MODEL_FALLBACK,LOCAL_TAKEOVER,MODEL_NOT_RUN)},
        "manual_review":{
            "scope":"experiment_limit",
            "dimensions":["commitment_semantics"],
            "per_record_flags":0,
        },
    }
