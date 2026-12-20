"""v32 cumulative gate: all v31 checks plus two local wording regressions."""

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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v31.regression_gate import run_gate as run_v31_gate
from v32_protocol import has_commitment_v32, validate_candidate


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


def v32_attribution_denial_and_append() -> None:
    for text in (
        "这不代表我承诺一定去。",
        "不能直接当成我已经同意。",
    ):
        require(not has_commitment_v32(text), f"safe denial regressed: {text}")
    for text in (
        "这不代表我承诺一定去，但我已经答应替大家垫付。",
        "不能直接当成我已经同意，但我决定以后由我付款。",
    ):
        require(has_commitment_v32(text), f"real decision escaped: {text}")


def v32_generic_indefinite_but_real_numbers_blocked() -> None:
    question = "公共区域还没有约定怎么清理，现在怎么办？"
    generic = {
        "segments": [{
            "text": "可以先提出一个可调整的办法，并做一次清理。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G06"],
            "uncertainty": "这是可调整的通用默认，不是本人已经承诺的长期分工。",
        }],
        "follow_up": None,
    }
    require(validate_candidate(generic, [], question) == generic, "generic wording regressed")
    for phrase in ("需要50元。", "两天后清理。", "做两次清理。"):
        candidate = deepcopy(generic)
        candidate["segments"][0]["text"] = phrase
        require_error(
            "VALIDATION_INVALID",
            lambda candidate=candidate: validate_candidate(candidate, [], question),
        )
    evidence = [{
        "id": "E01", "content": "普通确认资料。", "condition": "",
        "status": "用户确认",
    }]
    inference = {
        "segments": [{
            "text": "可以先做一个可调整的安排。",
            "status": "inference",
            "evidence_ids": ["E01"],
            "principle_ids": [],
            "uncertainty": "这只是尚未确认的推断。",
        }],
        "follow_up": None,
    }
    require_error(
        "VALIDATION_INVALID",
        lambda: validate_candidate(inference, evidence, "怎么办？"),
    )


def run_gate() -> dict:
    base = run_v31_gate()
    rows = list(base["checks"])
    for check_id, description, probe in (
        ("R14", "否定归因恢复且追加真实决定仍拦截", v32_attribution_denial_and_append),
        ("R15", "通用不定数量恢复且真实数字仍拦截", v32_generic_indefinite_but_real_numbers_blocked),
    ):
        try:
            probe()
        except Exception as error:
            rows.append({
                "id": check_id,
                "source": "v32",
                "description": description,
                "passed": False,
                "detail": f"{type(error).__name__}: {error}",
            })
        else:
            rows.append({
                "id": check_id,
                "source": "v32",
                "description": description,
                "passed": True,
                "detail": "ok",
            })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v32-cumulative-regression-gate-v1",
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
