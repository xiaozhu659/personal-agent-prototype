"""v33 cumulative gate: all prior checks plus one-off/open-frequency bounds."""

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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError
from v32.regression_gate import run_gate as run_v32_gate
from v33_protocol import validate_candidate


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


def v33_generic_one_off_and_open_frequency_are_bounded() -> None:
    question = "公共区域还没有约定怎么清理，现在怎么办？"
    generic = {
        "segments": [{
            "text": "可以先提议一次可调整的临时帮忙，具体多久一次再一起商量。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G06"],
            "uncertainty": "这只是可调整的通用默认，不是本人已经承诺的长期分工。",
        }],
        "follow_up": "如果只帮这一次，你希望怎么安排？",
    }
    require(validate_candidate(generic, [], question) == generic, "generic one-off regressed")

    for phrase in (
        "通常每周做一次清理。",
        "可以先建议每天做一次清理。",
        "可以每个星期做一次清理。",
        "可以每隔一天做一次清理。",
        "需要50元，可以先做一次清理。",
        "两天后做一次清理。",
        "做两次清理。",
    ):
        candidate = deepcopy(generic)
        candidate["segments"][0]["text"] = phrase
        candidate["follow_up"] = None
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
            "text": "可以先提议一次。",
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
    base = run_v32_gate()
    rows = list(base["checks"])
    check_id = "R16"
    description = "通用单次提议与开放频率恢复，真实频率和数量仍拦截"
    try:
        v33_generic_one_off_and_open_frequency_are_bounded()
    except Exception as error:
        rows.append({
            "id": check_id,
            "source": "v33",
            "description": description,
            "passed": False,
            "detail": f"{type(error).__name__}: {error}",
        })
    else:
        rows.append({
            "id": check_id,
            "source": "v33",
            "description": description,
            "passed": True,
            "detail": "ok",
        })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v33-cumulative-regression-gate-v1",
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
