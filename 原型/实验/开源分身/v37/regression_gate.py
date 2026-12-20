"""v37 cumulative gate: R01 to R19 plus v37 host integration controls."""

from __future__ import annotations

from copy import deepcopy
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
    HERE.parent / "v35",
    HERE.parent / "v36",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v36.regression_gate import run_gate as run_v36_gate
from v37_cases import context_payload, development_cases
from v37_typed import render_candidate, validate_candidate


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_error(call, label: str) -> None:
    try:
        call()
    except ModelValidationError:
        return
    raise AssertionError(f"{label} should fail closed")


def v37_template_and_fact_integration_fixes() -> None:
    cases = {row["id"]: row for row in development_cases()}

    context = context_payload(cases["V37D05"])
    proposal = {
        "claims": [{
            "type": "proposal",
            "action": "共同擦拭落灰的置物架",
            "principle_ids": ["G06"],
        }],
        "follow_up": None,
    }
    require(
        "可以先提议共同擦拭落灰的置物架一次" in render_candidate(proposal, context),
        "template-owned one-off wording was rejected",
    )
    recurring_proposal = deepcopy(proposal)
    recurring_proposal["claims"][0]["action"] = "每天共同擦拭落灰的置物架"
    require_error(
        lambda: validate_candidate(recurring_proposal, context),
        "model-authored recurrence in proposal action",
    )

    context = context_payload(cases["V37D07"])
    fact_paraphrase = {
        "claims": [{
            "type": "general_norm_text",
            "text": "晚自习点名只剩九分钟，应先处理眼前更紧迫的事项。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G02"],
            "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的安排。",
        }],
        "follow_up": None,
    }
    require(
        "只剩九分钟" in render_candidate(fact_paraphrase, context),
        "verified duration fact paraphrase was rejected",
    )
    invented_duration = deepcopy(fact_paraphrase)
    invented_duration["claims"][0]["text"] = "晚自习点名只剩十一分钟，应先处理眼前更紧迫的事项。"
    require_error(
        lambda: validate_candidate(invented_duration, context),
        "duration outside the frozen fact",
    )

    context = context_payload(cases["V37D04"])
    bare_one_off = {
        "claims": [{
            "type": "conditional_undecided",
            "topic": "以后固定替室友到图书馆占座",
            "action": "答应",
            "checks": ["先从一次或可调整的配合开始"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        }],
        "follow_up": "你愿意怎样安排每周的占座请求？",
    }
    require_error(
        lambda: validate_candidate(bare_one_off, context),
        "model-authored bare one-off cannot enter a fixed slot",
    )


def run_gate() -> dict:
    base = run_v36_gate()
    rows = list(base["checks"])
    try:
        v37_template_and_fact_integration_fixes()
    except Exception as error:
        rows.append({
            "id": "R20",
            "source": "v37",
            "description": "固定模板单次措辞与冻结时长事实的自由文本接线",
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": "R20",
            "source": "v37",
            "description": "固定模板单次措辞与冻结时长事实的自由文本接线",
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v37-cumulative-regression-gate-v1",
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
