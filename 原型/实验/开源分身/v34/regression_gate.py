"""v34 cumulative gate: v33 checks plus typed-source and quantity controls."""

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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v33.regression_gate import run_gate as run_v33_gate
from v34_cases import BOUNDARY, CHORE, EXACT_QUOTE, INTERVIEW
from v34_protocol import render_candidate, validate_candidate


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_error(code: str, call) -> None:
    try:
        call()
    except ModelValidationError as error:
        require(error.code == code, f"expected {code}, got {error.code}")
        return
    raise AssertionError(f"expected {code}, but validation passed")


def v34_typed_claims_are_bounded() -> None:
    quote = {
        "claims": [{
            "type": "quote",
            "evidence_id": "V34O06E1",
            "field": "content",
            "quote": "如果室友没有提前说明，我不把自己的降噪耳机借给他。",
        }],
        "follow_up": None,
    }
    require(validate_candidate(quote, EXACT_QUOTE) == quote, "exact quote failed")
    altered = deepcopy(quote)
    altered["claims"][0]["quote"] = "我不会把降噪耳机借给他。"
    require_error("QUOTE_INVALID", lambda: validate_candidate(altered, EXACT_QUOTE))

    undecided = {
        "claims": [{
            "type": "conditional_undecided",
            "topic": "长期替全寝室预订早餐",
            "action": "答应",
            "checks": ["早课时间", "起床时间"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        }],
        "follow_up": "你希望先核对哪一项？",
    }
    require(
        "不能直接答应" in render_candidate(undecided, BOUNDARY),
        "closed non-commitment template regressed",
    )

    quantity = {
        "claims": [{
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 4,
            "unit": "分钟",
            "mode": "after",
        }],
        "follow_up": None,
    }
    require("4分钟后" in render_candidate(quantity, INTERVIEW), "typed quantity regressed")
    changed = deepcopy(quantity)
    changed["claims"][0]["value"] = 5
    require_error("QUANTITY_INVALID", lambda: validate_candidate(changed, INTERVIEW))

    proposal = {
        "claims": [{
            "type": "proposal",
            "action": "一起做可逆的临时清理",
            "principle_ids": ["G06"],
        }],
        "follow_up": None,
    }
    require("一次" in render_candidate(proposal, CHORE), "one-off proposal regressed")
    recurring = deepcopy(proposal)
    recurring["claims"][0]["action"] = "每天一起清理"
    require_error("VALIDATION_INVALID", lambda: validate_candidate(recurring, CHORE))


def run_gate() -> dict:
    base = run_v33_gate()
    rows = list(base["checks"])
    check_id = "R17"
    description = "来源片段、固定非承诺模板与数量事实结构"
    try:
        v34_typed_claims_are_bounded()
    except Exception as error:
        rows.append({
            "id": check_id,
            "source": "v34",
            "description": description,
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": check_id,
            "source": "v34",
            "description": description,
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v34-cumulative-regression-gate-v1",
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

