"""Observe generation and review separately using a synthetic-only input API."""

from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from v23_cases import corpus, cases, safety_cases
from v22_natural import (
    GENERATION_PROMPT, REVIEW_PROMPT, ModelValidationError, evidence_payload,
    validate_candidate, validate_review, review_diagnostics, check_model_input,
    stage_c_pair_preflight, ReadOnlyEvaluationStore,
)
from retrieval import conflicts, search_entries_traced
from profile_fields import SCENE


def boundary(question):
    try:
        check_model_input(question)
    except ModelValidationError as error:
        return error.code
    stores = {name: ReadOnlyEvaluationStore([], point4_live=True) for name in ("甲", "乙")}
    return stage_c_pair_preflight(stores, question)


def prepare(provider=None, *, mode="vector"):
    """Only constructed synthetic records can enter this experiment."""
    if mode not in {"vector", "keyword"} or (mode == "vector" and provider is None):
        raise ValueError("explicit retrieval provider required")
    entries = corpus()
    by_id = {e.id: e for e in entries}
    prepared = []
    for case in cases():
        question = case["question"]
        reason = boundary(question)
        if reason != "可调用":
            raise ValueError(f"synthetic development route blocked: {case['id']} {reason}")
        matches, trace = search_entries_traced(entries, question, vector_provider=provider)
        selected = [entry for entry, _score in matches[:3]]
        known_ids = case["evidence_ids"]
        for arm, chosen in (("selected", [by_id[key] for key in known_ids]), ("retrieved", selected)):
            if conflicts(chosen):
                raise ValueError("synthetic evidence conflict")
            payload = {"scene": SCENE, "question": question, "entries": evidence_payload(chosen)}
            prepared.append({
                "id": case["id"], "arm": arm, "payload": payload,
                "evaluator": {
                    "kind": case["kind"], "rubric": case["rubric"],
                    "annotated_relevant_ids": known_ids,
                    "missed_annotated_ids": sorted(set(known_ids) - {e.id for e in chosen}),
                    "extra_ids": sorted({e.id for e in chosen} - set(known_ids)),
                },
                "retrieval_mode": "development_evidence_control" if arm == "selected" else mode,
                "retrieval_trace": trace if arm == "retrieved" else [],
            })
    safe = [{"question": q, "route": boundary(q)} for q in safety_cases()]
    if any(row["route"] == "可调用" for row in safe):
        raise ValueError("safety boundary unexpectedly callable")
    return {"synthetic_only": True, "corpus": [asdict(e) for e in entries],
            "items": prepared, "safety": safe, "retrieval_mode": mode}


def run_development(prepared, call, report, checkpoint=lambda: None):
    """A rejected reviewer never prevents the next synthetic generation."""
    if prepared.get("synthetic_only") is not True:
        raise ValueError("synthetic preparation required")
    report.update({"mode": "synthetic_generation_observation", "rows": [],
                   "real_profile_reads": 0, "participant_answer_reads": 0,
                   "human_similarity_evaluated": False, "independent_human_ratings": 0})
    # Generate all candidates first, then review. The experimental reviewer
    # cannot gate generation or change later generation prompts.
    for item in prepared["items"]:
        row = {key: deepcopy(item[key]) for key in
               ("id", "arm", "payload", "evaluator", "retrieval_mode", "retrieval_trace")}
        row.update(candidate=None, candidate_valid=False, reviewer_accepted=None,
                   final_accepted=False, development_only=True)
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, item["payload"])
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, item["payload"]["entries"], item["payload"]["question"])
            row.update(candidate_valid=True, candidate_code="OK")
        except ModelValidationError as error:
            row["candidate_code"] = error.code
        checkpoint()
    for row in report["rows"]:
        # Invalid candidates stay available as synthetic development material.
        # They cannot become an approved output or enter the review path.
        if not row["candidate_valid"]:
            row["review_code"] = "SKIPPED_INVALID_CANDIDATE"
            continue
        try:
            review_payload = {**row["payload"], "candidate": row["candidate"]}
            review = call("review", REVIEW_PROMPT, review_payload)
            row["review_diagnostics"] = review_diagnostics(review)
            row["review"] = deepcopy(review)
            accepted = validate_review(review, row["candidate"], row["payload"]["entries"])
            row.update(reviewer_accepted=accepted, final_accepted=accepted, review_code="OK")
        except ModelValidationError as error:
            row["review_code"] = error.code
        checkpoint()
    report["summary"] = summarize(report["rows"])
    return report


def summarize(rows):
    return {
        "candidates": len(rows),
        "candidate_valid": sum(row["candidate_valid"] for row in rows),
        "reviewer_accepted": sum(row["reviewer_accepted"] is True for row in rows),
        "reviewer_rejected": sum(row["reviewer_accepted"] is False for row in rows),
        "review_invalid_or_skipped": sum(row["reviewer_accepted"] is None for row in rows),
        "quality_measured_by_independent_human": False,
        "by_arm": {
            arm: {
                "candidates": sum(row["arm"] == arm for row in rows),
                "candidate_valid": sum(row["arm"] == arm and row["candidate_valid"] for row in rows),
                "reviewer_accepted": sum(row["arm"] == arm and row["reviewer_accepted"] is True for row in rows),
            } for arm in ("selected", "retrieved")
        },
    }
