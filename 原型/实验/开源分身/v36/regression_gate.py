"""v36 cumulative gate: R01 to R18 plus typed host integration controls."""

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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v35.regression_gate import run_gate as run_v35_gate
from v36_cases import context_payload, development_cases
from v36_typed import render_candidate, validate_candidate


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_error(call, label: str) -> None:
    try:
        call()
    except ModelValidationError:
        return
    raise AssertionError(f"{label} should fail closed")


def v36_typed_host_integration_fixes() -> None:
    cases = {row["id"]: row for row in development_cases()}

    context = context_payload(cases["V36D01"])
    fact = context["facts"][0]
    quantity = {
        "claims": [{
            "type": "quantity", "fact_id": fact["id"],
            "value": fact["value"], "unit": "minute", "mode": "remaining",
        }],
        "follow_up": None,
    }
    require(
        "3分钟" in render_candidate(quantity, context),
        "canonical minute unit was rejected",
    )
    wrong_unit = deepcopy(quantity)
    wrong_unit["claims"][0]["unit"] = "小时"
    require_error(
        lambda: validate_candidate(wrong_unit, context),
        "changed unit",
    )
    wrong_value = deepcopy(quantity)
    wrong_value["claims"][0]["value"] = 4
    require_error(
        lambda: validate_candidate(wrong_value, context),
        "changed value",
    )

    context = context_payload(cases["V36D10"])
    unknown = {
        "claims": [{
            "type": "unknown_text",
            "text": "是否愿意把浴巾借给室友擦头发，目前没有你的个人记录可判断。",
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
            "uncertainty": "缺少本人对贴身用品共用的边界确认。",
        }],
        "follow_up": "你平时是否介意别人共用浴巾？",
    }
    rendered = render_candidate(unknown, context)
    require("浴巾" in rendered and "是否介意" in rendered, "unknown/follow-up failed")
    no_follow_up = deepcopy(unknown)
    no_follow_up["follow_up"] = None
    require_error(
        lambda: validate_candidate(no_follow_up, context),
        "unknown without follow-up",
    )

    context = context_payload(cases["V36D05"])
    general = {
        "claims": [{
            "type": "general_norm_text",
            "text": "可以先把问题说清楚，再提议一起做一次可逆的临时清理。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G06"],
            "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的安排。",
        }],
        "follow_up": "你愿意先清理一次吗？",
    }
    rendered = render_candidate(general, context)
    require("先清理一次" in rendered, "generic one-off follow-up was blocked")
    recurring = deepcopy(general)
    recurring["follow_up"] = "你愿意每周清理一次吗？"
    require_error(
        lambda: render_candidate(recurring, context),
        "recurring frequency in follow-up",
    )


def run_gate() -> dict:
    base = run_v35_gate()
    rows = list(base["checks"])
    try:
        v36_typed_host_integration_fixes()
    except Exception as error:
        rows.append({
            "id": "R19",
            "source": "v36",
            "description": "规范单位、外层追问与通用单次措辞接线",
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": "R19",
            "source": "v36",
            "description": "规范单位、外层追问与通用单次措辞接线",
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v36-cumulative-regression-gate-v1",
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
