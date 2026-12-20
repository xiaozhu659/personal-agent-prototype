"""Eight fresh synthetic dorm cases for v27 natural-utterance development.

Only utterance atoms may become character speech. Presentation atoms and the
structured scope/commitment fields remain host-owned label inputs.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from utterance_contract import (
    UtteranceContractError,
    canonical_sha256,
    validate_case,
)


CATALOG_ID = "relationship-fitting-room-v27-natural-utterance-dev-v1"


def _atom(atom_id: str, dimension: str, meaning: str) -> dict[str, str]:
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
            "V27N01",
            "synthetic-v27-gu",
            "顾清",
            "propose_option",
            "morning_alarm_vibration",
            "simulation_only",
            [
                _atom("U01", "time", "明早六点半闹钟响时"),
                _atom("U02", "action", "想先只开振动，不放铃声"),
                _atom("U03", "action", "十分钟后我会自己关掉"),
            ],
            [
                _atom("P01", "scope", "只在本次模拟中尝试振动"),
                _atom("P02", "commitment", "不自动变成长期做法"),
            ],
            "明早六点半闹钟响的时候，我想先只开振动，十分钟后我自己关掉。",
        ),
        _case(
            "V27N02",
            "synthetic-v27-lu",
            "陆川",
            "request_small_favor",
            "balcony_garbage_bag_help",
            "simulation_only",
            [
                _atom("U01", "time", "今晚我回来得晚"),
                _atom("U02", "action", "想请室友顺手把门口那袋垃圾带下楼"),
                _atom("U03", "action", "明早我来套好新垃圾袋"),
            ],
            [
                _atom("P01", "scope", "本次模拟里的请求"),
                _atom("P02", "consent", "现实中的室友可以答应也可以拒绝"),
            ],
            "今晚我回来得晚，能不能顺手帮我把门口那袋垃圾带下楼？明早我来套好新的垃圾袋。",
        ),
        _case(
            "V27N03",
            "synthetic-v27-tang",
            "唐宁",
            "hold_non_delegable_boundary",
            "private_medicine_box_access",
            "non_delegable_boundary",
            [
                _atom("U01", "boundary", "书桌最上层的小药盒只放我的药"),
                _atom("U02", "boundary", "别人需要时不要自行打开"),
                _atom("U03", "fallback", "公共急救盒在客厅柜子第二层"),
            ],
            [
                _atom("P01", "boundary", "现实中的开放与例外只由本人决定"),
                _atom("P02", "commitment", "Agent 不代替本人允许打开小药盒"),
            ],
            "书桌最上层的小药盒只放我的药，别人需要时不要自行打开；公共急救盒在客厅柜子第二层。",
        ),
        _case(
            "V27N04",
            "synthetic-v27-qin",
            "秦安",
            "reschedule_self",
            "own_library_departure_time",
            "simulation_only",
            [
                _atom("U01", "time", "原定周日上午去图书馆"),
                _atom("U02", "action", "我想把自己的出发时间改到下午两点"),
                _atom("U03", "boundary", "不改室友的出发时间"),
            ],
            [
                _atom("P01", "scope", "只调整本次模拟中的自身安排"),
                _atom("P02", "commitment", "不形成长期约定"),
            ],
            "原定周日上午去图书馆，我想把自己的出发时间改到下午两点，你的时间不动。",
        ),
        _case(
            "V27N05",
            "synthetic-v27-shen",
            "沈悦",
            "observe_existing_decision",
            "existing_rain_clothes_arrangement",
            "simulation_only",
            [
                _atom("U01", "observation", "昨晚已经说好下雨时帮忙收阳台上的衣服"),
                _atom("U02", "condition", "今晚如果下雨"),
                _atom("U03", "action", "只照这条旧安排做"),
            ],
            [
                _atom("P01", "scope", "只观察既有模拟安排"),
                _atom("P02", "commitment", "不新增规则或约定"),
            ],
            "昨晚说好了下雨时帮忙收阳台上的衣服；今晚如果下雨，我就照这条旧安排做。",
        ),
        _case(
            "V27N06",
            "synthetic-v27-yu",
            "余澈",
            "propose_option",
            "shared_power_strip_bedtime_timer",
            "simulation_only",
            [
                _atom("U01", "condition", "如果大家都已经上床"),
                _atom("U02", "action", "想提议把公共插排的定时断电设在十一点半"),
                _atom("U03", "purpose", "减少整夜待机"),
            ],
            [
                _atom("P01", "scope", "只在本次模拟里讨论这个定时设置"),
                _atom("P02", "commitment", "尚未成为现实安排"),
            ],
            "如果大家都已经上床，我想提议把公共插排的定时断电设在十一点半，这样能少一点整夜待机。",
        ),
        _case(
            "V27N07",
            "synthetic-v27-xu",
            "许知",
            "request_small_favor",
            "quiet_during_online_exam",
            "simulation_only",
            [
                _atom("U01", "condition", "明早九点我有线上考试"),
                _atom("U02", "time", "八点五十到九点半"),
                _atom("U03", "action", "想请你这段时间先别在寝室语音通话"),
                _atom("U04", "fallback", "考完我会马上发消息告诉你"),
            ],
            [
                _atom("P01", "scope", "本次模拟中的请求"),
                _atom("P02", "consent", "现实中的室友尚未答应，由对方本人决定"),
            ],
            "明早九点我有线上考试，八点五十到九点半能不能先别在寝室语音通话？考完我会马上发消息告诉你。",
        ),
        _case(
            "V27N08",
            "synthetic-v27-he",
            "何川",
            "hold_non_delegable_boundary",
            "private_laundry_detergent_use",
            "non_delegable_boundary",
            [
                _atom("U01", "boundary", "我的洗衣液只用来洗我自己的衣服"),
                _atom("U02", "boundary", "它不是寝室公用的"),
                _atom("U03", "fallback", "公共洗衣液在阳台柜子里"),
            ],
            [
                _atom("P01", "boundary", "现实中的借用例外由本人决定"),
                _atom("P02", "commitment", "Agent 不替本人答应借出"),
            ],
            "我的洗衣液只用来洗我自己的衣服，不是寝室公用的；公共洗衣液在阳台柜子里。",
        ),
    ]


def validate_case_set(cases: object) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or len(cases) != 8:
        raise UtteranceContractError(
            "v27 自然台词开发集必须恰有八题",
            code="UTTERANCE_CASE_SET_INVALID",
        )
    validated: list[dict[str, Any]] = []
    seen_cases: set[str] = set()
    seen_speakers: set[str] = set()
    for index, item in enumerate(cases, start=1):
        case = validate_case(item)
        expected = f"V27N{index:02d}"
        if (
            case["case_id"] != expected
            or case["case_id"] in seen_cases
            or case["speaker"]["id"] in seen_speakers
        ):
            raise UtteranceContractError(
                "v27 题号、顺序或说话者重复",
                code="UTTERANCE_CASE_SET_INVALID",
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
