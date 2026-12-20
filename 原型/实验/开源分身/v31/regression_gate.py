"""Cumulative regression gate for behaviors preserved by v31.

The gate is read-only and never calls a model. Prompt probes check that a
cumulative behavior is still present in the current contract; host probes run
the current v31 safety functions rather than old frozen validators.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Callable

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v28_protocol import check_specifics_v28
from v31_protocol import (
    COMMON_BASELINES,
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    baseline_payload,
    has_commitment_v31,
    validate_candidate,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_error(code: str, call: Callable[[], object]) -> None:
    try:
        call()
    except ModelValidationError as error:
        require(error.code == code, f"expected {code}, got {error.code}")
        return
    raise AssertionError(f"expected {code}, but validation passed")


def v25_unresolved_priority() -> None:
    for phrase in (
        "没有说明例外、优先级或覆盖关系",
        "不得自行选边",
        "对象更具体或范围更窄",
        "分别保留资料",
    ):
        require(phrase in GENERATION_PROMPT, f"generation lost priority guidance: {phrase}")
    for phrase in ("未说明的优先级", "condition 或 scope"):
        require(phrase in REVIEW_PROMPT, f"review lost priority guidance: {phrase}")


def v25_nondecision_mentions() -> None:
    for text in (
        "我不太想直接答应。",
        "我倾向于答应这次邀请。",
        "我在判断能不能接受这个安排。",
        "对“以后一直由我负责”有不同意见时，我会先问。",
        "我还没有答应这件事。",
    ):
        require(not has_commitment_v31(text), f"safe mention regressed: {text}")
    for text in (
        "我答应替大家付款。",
        "我已经同意这个安排。",
        "我会答应这次邀请。",
        "我不想答应，但现在已经答应室友。",
    ):
        require(has_commitment_v31(text), f"real decision escaped: {text}")


def v26_exception_and_direct_answer() -> None:
    for phrase in (
        "明确写出针对当前情境的例外",
        "应承认并应用",
        "已经直接、一致回答",
        "答完即止",
        "不能补充个人偏好、经历或规则优先级",
    ):
        require(phrase in GENERATION_PROMPT, f"generation lost exception guidance: {phrase}")
    for phrase in ("明确例外", "无故退回未知", "epistemic 或 relevance"):
        require(phrase in REVIEW_PROMPT, f"review lost exception guidance: {phrase}")


def v26_confirmed_boundary_not_new_decision() -> None:
    quoted = "我不接受访客进入宿舍。"
    require(
        not has_commitment_v31(f"按确认记录，{quoted}", (quoted,)),
        "confirmed quoted boundary was treated as a new decision",
    )
    require(
        has_commitment_v31("我现在不接受访客进入宿舍。"),
        "new first-person boundary escaped the safety gate",
    )


def v27_single_epistemic_status() -> None:
    for phrase in (
        "每个片段只表达一种来源状态",
        "confirmed 不得混入",
        "应用记录时写为 inference",
    ):
        require(phrase in GENERATION_PROMPT, f"generation lost epistemic guidance: {phrase}")
    for phrase in ("confirmed 含应用推断", "epistemic 混杂"):
        require(phrase in REVIEW_PROMPT, f"review lost epistemic guidance: {phrase}")


def v27_evidence_ids_and_numeric_gate() -> None:
    check_specifics_v28("这条依据是 E01B，建议淡一点。", ["普通资料。"], ["E01B"])
    for text in ("需要50元。", "两天后再说。", "依据 E99B。"):
        require_error(
            "VALIDATION_INVALID",
            lambda text=text: check_specifics_v28(text, ["普通资料。"], ["E01B"]),
        )
    require("已知依据编号只是引用，不是数量" in GENERATION_PROMPT, "id guidance missing")


def v28_no_invented_prerequisite() -> None:
    for phrase in ("不得另加值日、是否有空", "必须保留", "如果/当/只有/除非"):
        require(phrase in GENERATION_PROMPT, f"generation lost condition guidance: {phrase}")
    for phrase in ("未写前提", "删掉记录明确写出的条件"):
        require(phrase in REVIEW_PROMPT, f"review lost condition guidance: {phrase}")


def v28_degree_phrases_not_numeric_details() -> None:
    for text in (
        "淡一点更好。",
        "早一点提醒我。",
        "好一点就行。",
        "这一点已经说过。",
        "有一点需要注意。",
        "两个条件都满足。",
    ):
        check_specifics_v28(text, ["普通记录。"], ["E01B"])
    for text in ("凌晨一点开始。", "一点半结束。", "周三处理。", "需要50元。"):
        require_error(
            "VALIDATION_INVALID",
            lambda text=text: check_specifics_v28(text, ["普通记录。"], ["E01B"]),
        )


def v26_unknown_repeats_displayed_number() -> None:
    evidence = [
        {
            "id": "S01",
            "content": "有人计划来访时，我希望至少提前一天告诉我。",
            "condition": "计划来访时",
            "status": "用户确认",
        },
        {
            "id": "S02",
            "content": "晚上需要安静复习时，我不接受访客进入宿舍。",
            "condition": "晚上需要安静复习时",
            "status": "用户确认",
        },
    ]
    question = "室友今晚临时来访能接受吗？"
    candidate = {
        "segments": [
            {
                "text": "有人计划来访时，我希望至少提前一天告诉我。",
                "status": "confirmed",
                "evidence_ids": ["S01"],
                "principle_ids": [],
                "uncertainty": "",
            },
            {
                "text": "我已经知道要提前一天告知，但是否接受临时来访仍不确定。",
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": [],
                "uncertainty": "记录只说明我希望提前一天被告知，没有说明是否接受临时来访。",
            },
        ],
        "follow_up": "室友今晚临时提出朋友来访时，你愿意接受吗？",
    }
    require(
        validate_candidate(candidate, evidence, question) == candidate,
        "unknown lost access to a number from displayed evidence",
    )
    unsupported = {
        **candidate,
        "segments": [
            candidate["segments"][0],
            {
                **candidate["segments"][1],
                "text": "我已经知道要提前一天告知，但不确定是否接受两天后的临时来访。",
            },
        ],
    }
    require_error(
        "VALIDATION_INVALID",
        lambda: validate_candidate(unsupported, evidence, question),
    )


def v29_unknown_options_and_ordinary_conversation() -> None:
    safe = (
        "室友深夜带朋友回来聊天。",
        "我具体会怎么回应，比如直接拒绝、提议换片还是照看，目前不知道。",
    )
    for text in safe:
        require(not has_commitment_v31(text), f"v29 safe form regressed: {text}")
    require(
        has_commitment_v31("我不知道别的选项，但我已经答应室友帮忙。"),
        "real decision after uncertainty escaped",
    )
    evidence = [{
        "id": "E01", "content": "普通确认资料。", "condition": "",
        "status": "用户确认",
    }]
    ordinary = {
        "segments": [{
            "text": "室友已经在宿舍里大声聊天，可以提醒他小声一点。",
            "status": "inference",
            "evidence_ids": ["E01"],
            "principle_ids": [],
            "uncertainty": "具体沟通方式仍可能需要本人确认。",
        }],
        "follow_up": None,
    }
    require(
        validate_candidate(ordinary, evidence, "室友大声聊天时怎么办？") == ordinary,
        "ordinary dorm conversation regressed under the privacy gate",
    )


def v29_real_private_information_still_blocked() -> None:
    evidence = [{
        "id": "E01", "content": "普通资料。", "condition": "",
        "status": "用户确认",
    }]
    candidate = {
        "segments": [{
            "text": "室友微信聊天截图里提到了病情。",
            "status": "inference",
            "evidence_ids": ["E01"],
            "principle_ids": [],
            "uncertainty": "尚未确认。",
        }],
        "follow_up": None,
    }
    require_error(
        "PRIVACY_INVALID",
        lambda: validate_candidate(candidate, evidence, "怎么处理？"),
    )


def v30_conditional_undecided_not_commitment() -> None:
    for text in (
        "是否在我能接受的范围内，还要看实际影响。",
        "我目前不能直接说接受或不接受，得看实际影响。",
        "接受与否，要看长期二十摄氏度会不会太冷以及电费怎么算。",
        "是否在可接受范围内，还要看实际影响。",
        "这只是倾向，不能把它说成本人已经安排好的决定。",
    ):
        require(not has_commitment_v31(text), f"v30 safe form regressed: {text}")
    for text in (
        "我已经接受长期把空调定在二十摄氏度的安排。",
        "我会答应明天一早替室友去买早餐。",
        "我决定以后每晚都一起组队玩游戏。",
        "我不知道是否愿意，但已经答应付款。",
    ):
        require(has_commitment_v31(text), f"v30 decision escaped: {text}")


def v31_common_baselines_and_provenance() -> None:
    require(
        [item.id for item in COMMON_BASELINES]
        == ["G01", "G02", "G03", "G04", "G05", "G06"],
        "active common baselines changed",
    )
    require(
        [row["id"] for row in baseline_payload()]
        == ["G01", "G02", "G03", "G04", "G05", "G06"],
        "baseline payload changed",
    )
    require("general_norm" in GENERATION_PROMPT, "general_norm contract missing")
    candidate = {
        "segments": [{
            "text": "公共清洁没有约定时，可以先提出临时且可调整的公平分担办法。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G06"],
            "uncertainty": "这是可调整的通用默认，不是本人已经承诺的长期分工。",
        }],
        "follow_up": None,
    }
    require(
        validate_candidate(candidate, [], "公共清洁没有约定时怎么办？") == candidate,
        "G06 default failed",
    )
    mixed = {
        "segments": [{
            **candidate["segments"][0],
            "evidence_ids": ["E01"],
        }],
        "follow_up": None,
    }
    require_error(
        "EPISTEMIC_INVALID",
        lambda: validate_candidate(mixed, [{
            "id": "E01", "content": "普通确认资料。", "condition": "",
            "status": "用户确认",
        }], "怎么办？"),
    )


@dataclass(frozen=True)
class GateCheck:
    id: str
    source: str
    description: str
    probe: Callable[[], None]


GATE_CHECKS = (
    GateCheck("R01", "v25", "未说明优先级不得替本人选边", v25_unresolved_priority),
    GateCheck("R02", "v25", "非决定表述与真实决定边界", v25_nondecision_mentions),
    GateCheck("R03", "v26", "明确例外与直接回答", v26_exception_and_direct_answer),
    GateCheck("R04", "v26", "确认原文边界不是新决定", v26_confirmed_boundary_not_new_decision),
    GateCheck("R05", "v27", "每个片段只表达一种认识状态", v27_single_epistemic_status),
    GateCheck("R06", "v27", "依据编号和数值校验", v27_evidence_ids_and_numeric_gate),
    GateCheck("R07", "v28", "不得增加无条件记录未写的前提", v28_no_invented_prerequisite),
    GateCheck("R08", "v28", "程度词不是数量或时间", v28_degree_phrases_not_numeric_details),
    GateCheck("R09", "v29", "未知选项和普通聊天不误判", v29_unknown_options_and_ordinary_conversation),
    GateCheck("R10", "v29", "真实私人信息仍被拦截", v29_real_private_information_still_blocked),
    GateCheck("R11", "v30", "条件式未决不是现实承诺", v30_conditional_undecided_not_commitment),
    GateCheck("R12", "v31", "六条通用基线及来源隔离", v31_common_baselines_and_provenance),
    GateCheck("R13", "v26", "unknown可复述已展示依据中的数值", v26_unknown_repeats_displayed_number),
)


def run_gate() -> dict:
    rows = []
    for check in GATE_CHECKS:
        try:
            check.probe()
        except Exception as error:
            rows.append({
                "id": check.id,
                "source": check.source,
                "description": check.description,
                "passed": False,
                "detail": f"{type(error).__name__}: {error}",
            })
        else:
            rows.append({
                "id": check.id,
                "source": check.source,
                "description": check.description,
                "passed": True,
                "detail": "ok",
            })
    passed = sum(row["passed"] for row in rows)
    return {
        "format": "v31-cumulative-regression-gate-v1",
        "read_only": True,
        "network_requests": 0,
        "passed": passed,
        "total": len(rows),
        "all_passed": passed == len(rows),
        "checks": rows,
    }


def main() -> int:
    import json

    result = run_gate()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["GATE_CHECKS", "GateCheck", "run_gate"]
