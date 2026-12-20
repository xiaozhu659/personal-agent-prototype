"""v35 cumulative gate: v34 checks plus typed semantic-review adaptation."""

from __future__ import annotations

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v31_protocol import BY_BASELINE
from v34.regression_gate import run_gate as run_v34_gate
from v35_cases import context_payload, development_cases
from v35_protocol import review_candidate, validate_review


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _scripted_review(view: dict, context: dict) -> dict:
    evidence = {row["id"]: row for row in context["evidence"]}
    principles = {key: value.statement for key, value in BY_BASELINE.items()}
    verdicts = {
        "confirmed": "entailed",
        "inference": "bounded_inference",
        "general_norm": "baseline_applied",
        "unknown": "unknown",
    }
    rows = []
    for index, segment in enumerate(view["segments"]):
        evidence_basis = []
        for key in segment["evidence_ids"]:
            row = evidence[key]
            evidence_basis.append({
                "id": key, "field": "content", "quote": row["content"],
            })
            if row.get("condition"):
                evidence_basis.append({
                    "id": key, "field": "condition", "quote": row["condition"],
                })
        rows.append({
            "index": index,
            "verdict": verdicts[segment["status"]],
            "evidence_basis": evidence_basis,
            "principle_basis": [
                {"id": key, "quote": principles[key]}
                for key in segment["principle_ids"]
            ],
            "issues": [],
        })
    return {
        "segments": rows,
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


def v35_review_view_preserves_full_confirmed_fields() -> None:
    case = next(row for row in development_cases() if row["id"] == "V35D09")
    context = context_payload(case)
    row = context["evidence"][0]
    candidate = {
        "claims": [
            {
                "type": "quote", "evidence_id": row["id"],
                "field": "content", "quote": row["content"],
            },
            {
                "type": "quote", "evidence_id": row["id"],
                "field": "condition", "quote": row["condition"],
            },
        ],
        "follow_up": None,
    }
    view = review_candidate(candidate, context)
    require(len(view["segments"]) == 1, "quote fields were not grouped")
    segment = view["segments"][0]
    require(row["content"] in segment["text"], "content missing from review view")
    require(row["condition"] in segment["text"], "condition missing from review view")
    review = _scripted_review(view, context)
    require(validate_review(review, candidate, context), "complete quote review was rejected")
    incomplete = dict(review)
    incomplete["segments"] = [dict(review["segments"][0])]
    incomplete["segments"][0]["evidence_basis"] = [
        item for item in review["segments"][0]["evidence_basis"]
        if item["field"] == "content"
    ]
    try:
        validate_review(incomplete, candidate, context)
    except ModelValidationError:
        pass
    else:
        raise AssertionError("review missing the confirmed condition was accepted")


def run_gate() -> dict:
    base = run_v34_gate()
    rows = list(base["checks"])
    try:
        v35_review_view_preserves_full_confirmed_fields()
    except Exception as error:
        rows.append({
            "id": "R18",
            "source": "v35",
            "description": "类型化候选的复核视图保留完整确认内容与条件",
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": "R18",
            "source": "v35",
            "description": "类型化候选的复核视图保留完整确认内容与条件",
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v35-cumulative-regression-gate-v1",
        "read_only": True,
        "network_requests": 0,
        "passed": passed,
        "total": len(rows),
        "all_passed": passed == len(rows),
        "checks": rows,
    }


if __name__ == "__main__":
    import json

    result = run_gate()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)

