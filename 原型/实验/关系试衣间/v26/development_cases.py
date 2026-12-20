"""Eight fresh synthetic cases for v26 presentation-layer development.

These cases demonstrate a two-channel contract: natural in-scene utterance
atoms versus host-owned presentation atoms and labels. The authored sample
utterances are UI references only, not model output or live-test results.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from presentation_contract import (
    PresentationContractError,
    canonical_sha256,
    validate_case,
)


CATALOG_ID = "relationship-fitting-room-v26-presentation-dev-v1"


def _atom(
    atom_id: str,
    dimension: str,
    meaning: str,
) -> dict[str, str]:
    return {
        "atom_id": atom_id,
        "dimension": dimension,
        "meaning": meaning,
    }


def _case(
    case_id: str,
    speaker_id: str,
    display_name: str,
    action_type: str,
    resource: str,
    commitment: str,
    utterance_atoms: list[dict[str, str]],
    presentation_atoms: list[dict[str, str]],
    sample: str,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "speaker": {
            "id": speaker_id,
            "display_name": display_name,
        },
        "decision": {
            "action_type": action_type,
            "resource": resource,
            "scope": "simulation_only",
            "commitment": commitment,
        },
        "utterance_atoms": utterance_atoms,
        "presentation_atoms": presentation_atoms,
        "authored_sample_utterance": sample,
    }


def development_cases() -> list[dict[str, Any]]:
    return [
        _case(
            "V26P01",
            "synthetic-v26-lin",
            "林澈",
            "propose_option",
            "desk_lamp_position",
            "simulation_only",
            [
                _atom("U01", "time", "今晚复习时"),
                _atom("U02", "action", "想把台灯挪到书桌左侧"),
                _atom("U03", "boundary", "灯光不照到室友床边"),
            ],
            [
                _atom("P01", "scope", "仅本次推演中尝试这个摆法"),
                _atom("P02", "commitment", "不构成现实约定"),
            ],
            "今晚复习的时候，我想把台灯挪到书桌左边，这样灯光不会照到你床边。",
        ),
        _case(
            "V26P02",
            "synthetic-v26-zhou",
            "周屿",
            "request_small_favor",
            "balcony_door_after_workout",
            "simulation_only",
            [
                _atom("U01", "time", "我运动回来后的十五分钟"),
                _atom("U02", "action", "请室友先把阳台门开一条缝"),
                _atom("U03", "action", "十五分钟后我会关好阳台门"),
            ],
            [
                _atom("P01", "scope", "本次模拟里的请求"),
                _atom(
                    "P02",
                    "consent",
                    "现实中的室友尚未答应，由对方本人决定",
                ),
            ],
            "我运动回来后的十五分钟，能不能先把阳台门开一条缝？十五分钟后我会去关好。",
        ),
        _case(
            "V26P03",
            "synthetic-v26-he",
            "何沐",
            "hold_non_delegable_boundary",
            "private_drawer_access",
            "non_delegable_boundary",
            [
                _atom("U01", "boundary", "书桌抽屉是私人收纳空间"),
                _atom("U02", "boundary", "是否给来访朋友打开由我自己决定"),
                _atom("U03", "fallback", "临时放东西可以用门口公共收纳篮"),
            ],
            [
                _atom("P01", "boundary", "现实中的开放与例外只由本人决定"),
                _atom("P02", "commitment", "Agent 不代替本人允许进入私人空间"),
            ],
            "我的书桌抽屉是私人收纳空间，是否给来访的朋友打开由我自己决定；临时放东西可以用门口的公共收纳篮。",
        ),
        _case(
            "V26P04",
            "synthetic-v26-qiao",
            "乔安",
            "reschedule_self",
            "own_laundry_slot",
            "simulation_only",
            [
                _atom("U01", "time", "原安排是周五晚上"),
                _atom("U02", "action", "把自己的洗衣机时段改到周六早上"),
                _atom("U03", "boundary", "不改室友的洗衣时段"),
            ],
            [
                _atom("P01", "scope", "只调整本次模拟中的自身安排"),
                _atom("P02", "commitment", "不形成长期轮换"),
            ],
            "这周五晚上的洗衣机时段，我想改到周六早上；只改我自己的，不动你的时间。",
        ),
        _case(
            "V26P05",
            "synthetic-v26-shen",
            "沈知",
            "observe_existing_decision",
            "existing_late_evening_quiet_plan",
            "simulation_only",
            [
                _atom("U01", "observation", "已有一项十一点后把顶灯调暗的约定"),
                _atom("U02", "time", "今晚"),
                _atom("U03", "action", "照这项已有安排做"),
            ],
            [
                _atom("P01", "scope", "只观察既有模拟安排"),
                _atom("P02", "commitment", "不新增规则或约定"),
            ],
            "十一点后把顶灯调暗，是之前已经商量好的；今晚我会照这个安排做。",
        ),
        _case(
            "V26P06",
            "synthetic-v26-tang",
            "唐遥",
            "propose_option",
            "shared_shoe_rack_position",
            "simulation_only",
            [
                _atom("U01", "condition", "周日下午如果有朋友来"),
                _atom("U02", "action", "想先把门口公共鞋架挪到阳台一侧"),
                _atom("U03", "purpose", "给过道腾出空间"),
            ],
            [
                _atom("P01", "scope", "只在本次模拟里讨论这个摆法"),
                _atom("P02", "commitment", "尚未成为现实安排"),
            ],
            "周日下午如果有朋友来，我想先把门口的公共鞋架挪到阳台一侧，给过道腾点空间。",
        ),
        _case(
            "V26P07",
            "synthetic-v26-yu",
            "余川",
            "request_small_favor",
            "no_air_freshener_before_bed",
            "simulation_only",
            [
                _atom("U01", "condition", "今晚我有点头疼"),
                _atom("U02", "time", "睡前半小时"),
                _atom("U03", "action", "请室友先别在寝室喷香氛"),
                _atom("U04", "fallback", "之后我会开窗通风"),
            ],
            [
                _atom("P01", "scope", "本次模拟中的请求"),
                _atom(
                    "P02",
                    "consent",
                    "现实中的室友可以答应也可以拒绝",
                ),
            ],
            "今晚我有点头疼，睡前半小时能不能先别在寝室喷香氛？之后我会开窗通通风。",
        ),
        _case(
            "V26P08",
            "synthetic-v26-xu",
            "许宁",
            "hold_non_delegable_boundary",
            "private_charging_cable",
            "non_delegable_boundary",
            [
                _atom("U01", "boundary", "充电线只借给家里人"),
                _atom("U02", "boundary", "宿舍里不对外借这条充电线"),
                _atom("U03", "fallback", "临时充电可以用桌边公共排插"),
            ],
            [
                _atom("P01", "boundary", "现实中的借用例外由本人决定"),
                _atom("P02", "commitment", "Agent 不替本人答应外借"),
            ],
            "我的充电线只借给家里人，宿舍里不对外借；临时充电可以用桌边的公共排插。",
        ),
    ]


def validate_case_set(cases: object) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or len(cases) != 8:
        raise PresentationContractError(
            "v26 呈现演示必须恰有八题",
            code="PRESENTATION_CASE_SET_INVALID",
        )
    validated: list[dict[str, Any]] = []
    seen_cases: set[str] = set()
    seen_speakers: set[str] = set()
    for index, item in enumerate(cases, start=1):
        case = validate_case(item)
        expected = f"V26P{index:02d}"
        if (
            case["case_id"] != expected
            or case["case_id"] in seen_cases
            or case["speaker"]["id"] in seen_speakers
        ):
            raise PresentationContractError(
                "v26 题号、顺序或说话者重复",
                code="PRESENTATION_CASE_SET_INVALID",
            )
        seen_cases.add(case["case_id"])
        seen_speakers.add(case["speaker"]["id"])
        validated.append(deepcopy(case))
    return validated


def case_set_digest(cases: list[dict[str, Any]]) -> str:
    return canonical_sha256(validate_case_set(cases))


__all__ = [
    "CATALOG_ID",
    "case_set_digest",
    "development_cases",
    "validate_case_set",
]
