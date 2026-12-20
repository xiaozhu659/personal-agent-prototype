"""v38 cumulative gate: R01 to R20 plus proposal-scoped recurrence control."""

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
    HERE.parent / "v37",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v37.regression_gate import run_gate as run_v37_gate
from v38_cases import context_payload, development_cases
from v38_typed import render_candidate, validate_candidate


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_error(call, label: str) -> None:
    try:
        call()
    except ModelValidationError:
        return
    raise AssertionError(f"{label} should fail closed")


def v38_proposal_scoped_recurrence() -> None:
    cases = {row["id"]: row for row in development_cases()}

    context = context_payload(cases["V38D04"])
    undecided = {
        "claims": [{
            "type": "conditional_undecided",
            "topic": "每个周日早上固定替室友到教学楼占自习座位",
            "action": "答应",
            "checks": ["室友需要持续多久", "是否影响自己的课程与休息"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        }],
        "follow_up": "室友具体需要持续多少周？会影响你的课程或休息吗？",
    }
    require(
        "目前不能直接答应" in render_candidate(undecided, context),
        "conditional topic naming a source frequency was rejected",
    )

    context = context_payload(cases["V38D05"])
    proposal = {
        "claims": [{
            "type": "proposal",
            "action": "和室友一起清洁公共接水盘",
            "principle_ids": ["G06"],
        }],
        "follow_up": None,
    }
    require("公共接水盘一次" in render_candidate(proposal, context), "one-off proposal failed")
    recurring = deepcopy(proposal)
    recurring["claims"][0]["action"] = "每天和室友一起清洁公共接水盘"
    require_error(
        lambda: validate_candidate(recurring, context),
        "proposal action cannot suggest a recurring arrangement",
    )


def run_gate() -> dict:
    base = run_v37_gate()
    rows = list(base["checks"])
    try:
        v38_proposal_scoped_recurrence()
    except Exception as error:
        rows.append({
            "id": "R21",
            "source": "v38",
            "description": "条件式未决可复述题面频率，proposal 动作仍拦截重复安排",
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": "R21",
            "source": "v38",
            "description": "条件式未决可复述题面频率，proposal 动作仍拦截重复安排",
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v38-cumulative-regression-gate-v1",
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
