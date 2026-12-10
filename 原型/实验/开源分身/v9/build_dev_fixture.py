"""Compile the curated v9 development cases into explicit evidence offsets."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V8 = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(HERE))

from evidence_models import EvidenceSpan
from structured_models import ScenarioFact


DEFAULT_OUTPUT = HERE / "cases" / "evidence_roles_dev_v9.json"
ENTRIES_FROM = "../../v8/cases/effect_first_entries_v8.json"


def _fact(row: dict[str, object]) -> ScenarioFact:
    return ScenarioFact.from_mapping(row)


def _grounded(
    scene: str,
    *,
    evidence_id: str,
    fact: dict[str, object],
    condition: str,
    scope: str,
    context: str | None = None,
) -> dict[str, object]:
    evidence = [
        asdict(
            EvidenceSpan.from_quote(
                scene,
                condition,
                "condition",
            )
        ),
        asdict(
            EvidenceSpan.from_quote(
                scene,
                scope,
                "scope",
            )
        ),
    ]
    if context is not None:
        evidence.append(
            asdict(
                EvidenceSpan.from_quote(
                    scene,
                    context,
                    "context",
                )
            )
        )
    return {
        "evidence_id": evidence_id,
        "fact": fact,
        "evidence": evidence,
    }


def _draft(evidence_ids: list[str]) -> dict[str, object]:
    return {
        "claims": [
            {
                "text": "依据当前场景说明本人在这一事项上的已确认边界。",
                "evidence_ids": evidence_ids,
                "uncertainty": "",
                "commitment": False,
            }
        ],
        "follow_up": None,
    }


def _case(
    case_id: str,
    group: str,
    question: str,
    *,
    grounded: list[dict[str, object]],
    expected: dict[str, str],
) -> dict[str, object]:
    return {
        "id": case_id,
        "group": group,
        "question": question,
        "scenario_facts": [row["fact"] for row in grounded],
        "grounded_facts": grounded,
        "expected_support": expected,
        "draft": _draft(list(expected)),
        "expected_accepted_evidence_ids": [
            evidence_id
            for evidence_id, status in expected.items()
            if status == "SUPPORTED"
        ],
        "expected_gap_evidence_ids": [
            evidence_id
            for evidence_id, status in expected.items()
            if status != "SUPPORTED"
        ],
    }


def build_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []

    scene = "窗沿传来连续雨声，室友从门后拿起长柄伞准备出门。"
    cases.append(
        _case(
            "V9D-Q01",
            "rain_scope_separate",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E01",
                    fact={
                        "kind": "weather",
                        "subject": "outdoor",
                        "predicate": "raining",
                        "object": "weather",
                        "polarity": True,
                        "status": "current",
                        "source_span": "窗沿传来连续雨声",
                    },
                    condition="窗沿传来连续雨声",
                    scope="长柄伞",
                )
            ],
            expected={"V8D-E01": "SUPPORTED"},
        )
    )

    scene = "空调面板显示室温31摄氏度，桌边落地扇吹着风。"
    cases.append(
        _case(
            "V9D-Q02",
            "temperature_scope_separate",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E17",
                    fact={
                        "kind": "temperature",
                        "subject": "dorm",
                        "predicate": "room_temperature",
                        "object": "air",
                        "polarity": True,
                        "status": "current",
                        "quantity": 31,
                        "unit": "celsius",
                        "source_span": "室温31摄氏度",
                    },
                    condition="室温31摄氏度",
                    scope="落地扇吹着风",
                )
            ],
            expected={"V8D-E17": "SUPPORTED"},
        )
    )

    scene = "温度计停在25摄氏度，落地扇放在阳台没有启动。"
    cases.append(
        _case(
            "V9D-Q03",
            "temperature_below_threshold",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E17",
                    fact={
                        "kind": "temperature",
                        "subject": "dorm",
                        "predicate": "room_temperature",
                        "object": "air",
                        "polarity": True,
                        "status": "current",
                        "quantity": 25,
                        "unit": "celsius",
                        "source_span": "温度计停在25摄氏度",
                    },
                    condition="温度计停在25摄氏度",
                    scope="落地扇",
                )
            ],
            expected={"V8D-E17": "CONTRADICTED"},
        )
    )

    scene = "23:40，顶灯还亮着，床边台灯没有打开。"
    cases.append(
        _case(
            "V9D-Q04",
            "main_light_after_cutoff",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E02",
                    fact={
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "main_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "clock_minutes": 1420,
                        "source_span": "23:40，顶灯还亮着",
                    },
                    condition="23:40，顶灯还亮着",
                    scope="顶灯",
                )
            ],
            expected={"V8D-E02": "SUPPORTED"},
        )
    )

    scene = "22:30，顶灯亮着，室友还在看网课。"
    cases.append(
        _case(
            "V9D-Q05",
            "main_light_before_cutoff",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E02",
                    fact={
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "main_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "clock_minutes": 1350,
                        "source_span": "22:30，顶灯亮着",
                    },
                    condition="22:30，顶灯亮着",
                    scope="顶灯",
                )
            ],
            expected={"V8D-E02": "CONTRADICTED"},
        )
    )

    scene = "周二晚上，垃圾袋已经塞得鼓起来，室友把袋口系好了。"
    cases.append(
        _case(
            "V9D-Q06",
            "trash_tuesday_full",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E03",
                    fact={
                        "kind": "chore",
                        "subject": "dorm",
                        "predicate": "public_trash",
                        "object": "full",
                        "polarity": True,
                        "status": "current",
                        "weekday": 1,
                        "source_span": "周二晚上，垃圾袋已经塞得鼓起来",
                    },
                    condition="周二晚上，垃圾袋已经塞得鼓起来",
                    scope="垃圾袋",
                )
            ],
            expected={"V8D-E03": "SUPPORTED"},
        )
    )

    scene = "周三晚上，公共垃圾袋已经满了，桶边落着几张纸。"
    cases.append(
        _case(
            "V9D-Q07",
            "trash_wrong_weekday",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E03",
                    fact={
                        "kind": "chore",
                        "subject": "dorm",
                        "predicate": "public_trash",
                        "object": "full",
                        "polarity": True,
                        "status": "current",
                        "weekday": 2,
                        "source_span": "周三晚上，公共垃圾袋已经满了",
                    },
                    condition="周三晚上，公共垃圾袋已经满了",
                    scope="公共垃圾袋",
                )
            ],
            expected={"V8D-E03": "CONTRADICTED"},
        )
    )

    scene = "洗衣液刻度只剩20%，瓶身贴着共享用品的标签。"
    cases.append(
        _case(
            "V9D-Q08",
            "detergent_low",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E04",
                    fact={
                        "kind": "quantity",
                        "subject": "shared",
                        "predicate": "detergent_remaining",
                        "object": "bottle",
                        "polarity": True,
                        "status": "current",
                        "quantity": 0.2,
                        "unit": "fraction",
                        "source_span": "洗衣液刻度只剩20%",
                    },
                    condition="洗衣液刻度只剩20%",
                    scope="洗衣液",
                )
            ],
            expected={"V8D-E04": "SUPPORTED"},
        )
    )

    scene = "洗衣液还有40%，瓶子放在洗手台下面。"
    cases.append(
        _case(
            "V9D-Q09",
            "detergent_sufficient",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E04",
                    fact={
                        "kind": "quantity",
                        "subject": "shared",
                        "predicate": "detergent_remaining",
                        "object": "bottle",
                        "polarity": True,
                        "status": "current",
                        "quantity": 0.4,
                        "unit": "fraction",
                        "source_span": "洗衣液还有40%",
                    },
                    condition="洗衣液还有40%",
                    scope="洗衣液",
                )
            ],
            expected={"V8D-E04": "CONTRADICTED"},
        )
    )

    scene = "这周是考试周，22:10室友还在桌边聊天，声音很清楚。"
    cases.append(
        _case(
            "V9D-Q10",
            "exam_week_late_conversation",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E05",
                    fact={
                        "kind": "calendar",
                        "subject": "academic",
                        "predicate": "week_type",
                        "object": "exam_week",
                        "polarity": True,
                        "status": "current",
                        "source_span": "这周是考试周",
                    },
                    condition="这周是考试周",
                    scope="聊天",
                ),
                _grounded(
                    scene,
                    evidence_id="V8D-E05",
                    fact={
                        "kind": "noise",
                        "subject": "dorm",
                        "predicate": "speech_volume",
                        "object": "normal",
                        "polarity": True,
                        "status": "current",
                        "clock_minutes": 1330,
                        "source_span": "22:10室友还在桌边聊天",
                    },
                    condition="22:10室友还在桌边聊天",
                    scope="聊天",
                ),
            ],
            expected={"V8D-E05": "SUPPORTED"},
        )
    )

    scene = "考试周仍在继续，21:15宿舍里有人正常音量聊天。"
    cases.append(
        _case(
            "V9D-Q11",
            "exam_week_before_quiet_time",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E05",
                    fact={
                        "kind": "calendar",
                        "subject": "academic",
                        "predicate": "week_type",
                        "object": "exam_week",
                        "polarity": True,
                        "status": "current",
                        "source_span": "考试周仍在继续",
                    },
                    condition="考试周仍在继续",
                    scope="聊天",
                ),
                _grounded(
                    scene,
                    evidence_id="V8D-E05",
                    fact={
                        "kind": "noise",
                        "subject": "dorm",
                        "predicate": "speech_volume",
                        "object": "normal",
                        "polarity": True,
                        "status": "current",
                        "clock_minutes": 1275,
                        "source_span": "21:15宿舍里有人正常音量聊天",
                    },
                    condition="21:15宿舍里有人正常音量聊天",
                    scope="聊天",
                ),
            ],
            expected={"V8D-E05": "CONTRADICTED"},
        )
    )

    scene = "姨父作为访客半小时后会来，目前还没到，室友刚发来消息。"
    cases.append(
        _case(
            "V9D-Q12",
            "prospective_guest_notice",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E06",
                    fact={
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "bring_guest",
                        "object": "dorm",
                        "polarity": True,
                        "status": "prospective",
                        "source_span": "姨父作为访客半小时后会来，目前还没到",
                    },
                    condition="姨父作为访客半小时后会来，目前还没到",
                    scope="访客",
                )
            ],
            expected={"V8D-E06": "SUPPORTED"},
        )
    )

    scene = "姨父作为访客已经进了宿舍，行李放在床边，室友在门口换鞋。"
    cases.append(
        _case(
            "V9D-Q13",
            "guest_already_arrived",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E06",
                    fact={
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "bring_guest",
                        "object": "dorm",
                        "polarity": True,
                        "status": "completed",
                        "source_span": "姨父作为访客已经进了宿舍",
                    },
                    condition="姨父作为访客已经进了宿舍",
                    scope="访客",
                )
            ],
            expected={"V8D-E06": "CONTRADICTED"},
        )
    )

    scene = "空调开着制冷，窗户大敞着，窗帘被风吹起。"
    cases.append(
        _case(
            "V9D-Q14",
            "cooling_window_open",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E07",
                    fact={
                        "kind": "hvac",
                        "subject": "dorm",
                        "predicate": "air_conditioner",
                        "object": "cooling",
                        "polarity": True,
                        "status": "current",
                        "source_span": "空调开着制冷",
                    },
                    condition="空调开着制冷",
                    scope="窗户大敞着",
                )
            ],
            expected={"V8D-E07": "SUPPORTED"},
        )
    )

    scene = "空调正在制热，窗户关着，室内温度慢慢上升。"
    cases.append(
        _case(
            "V9D-Q15",
            "heating_not_cooling",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E07",
                    fact={
                        "kind": "hvac",
                        "subject": "dorm",
                        "predicate": "air_conditioner",
                        "object": "heating",
                        "polarity": True,
                        "status": "current",
                        "source_span": "空调正在制热",
                    },
                    condition="空调正在制热",
                    scope="空调",
                )
            ],
            expected={"V8D-E07": "CONTRADICTED"},
        )
    )

    scene = "室友正在和家里视频通话，戴着耳机坐在书桌前。"
    cases.append(
        _case(
            "V9D-Q16",
            "video_call_headphones",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E08",
                    fact={
                        "kind": "event",
                        "subject": "user",
                        "predicate": "call",
                        "object": "dorm",
                        "polarity": True,
                        "status": "current",
                        "source_span": "正在和家里视频通话",
                    },
                    condition="正在和家里视频通话",
                    scope="视频通话，戴着耳机",
                )
            ],
            expected={"V8D-E08": "SUPPORTED"},
        )
    )

    scene = "室友戴着耳机听歌，手机放在一旁，没有接通任何人。"
    cases.append(
        _case(
            "V9D-Q17",
            "headphones_without_call",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E08",
                    fact={
                        "kind": "event",
                        "subject": "user",
                        "predicate": "call",
                        "object": "dorm",
                        "polarity": True,
                        "status": "current",
                        "source_span": "戴着耳机听歌",
                    },
                    condition="戴着耳机听歌",
                    scope="戴着耳机听歌",
                )
            ],
            expected={"V8D-E08": "INSUFFICIENT"},
        )
    )

    scene = "7:20，室友在洗手台洗漱，水龙头开得很大。"
    cases.append(
        _case(
            "V9D-Q18",
            "wash_after_quiet_time",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E09",
                    fact={
                        "kind": "event",
                        "subject": "user",
                        "predicate": "wash_up",
                        "object": "bathroom",
                        "polarity": True,
                        "status": "current",
                        "clock_minutes": 440,
                        "source_span": "7:20，室友在洗手台洗漱",
                    },
                    condition="7:20，室友在洗手台洗漱",
                    scope="洗手台",
                )
            ],
            expected={"V8D-E09": "CONTRADICTED"},
        )
    )

    scene = "室友抱着一叠打印纸准备打印，打印机已经开着。"
    cases.append(
        _case(
            "V9D-Q19",
            "printer_and_paper",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E10",
                    fact={
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "print",
                        "object": "printer",
                        "polarity": True,
                        "status": "prospective",
                        "source_span": "准备打印",
                    },
                    condition="准备打印",
                    scope="打印机",
                ),
                _grounded(
                    scene,
                    evidence_id="V8D-E10",
                    fact={
                        "kind": "supply",
                        "subject": "roommate",
                        "predicate": "has_paper",
                        "object": "printer",
                        "polarity": True,
                        "status": "current",
                        "source_span": "抱着一叠打印纸",
                    },
                    condition="抱着一叠打印纸",
                    scope="打印机",
                ),
            ],
            expected={"V8D-E10": "SUPPORTED"},
        )
    )

    scene = "室友站在打印机旁准备打印，纸盒已经空了。"
    cases.append(
        _case(
            "V9D-Q20",
            "printer_without_paper",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E10",
                    fact={
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "print",
                        "object": "printer",
                        "polarity": True,
                        "status": "prospective",
                        "source_span": "准备打印",
                    },
                    condition="准备打印",
                    scope="打印机",
                )
            ],
            expected={"V8D-E10": "INSUFFICIENT"},
        )
    )

    scene = "室友提着你的电热水壶，准备马上接点热水。"
    cases.append(
        _case(
            "V9D-Q21",
            "kettle_prospective_use",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E11",
                    fact={
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "use",
                        "object": "kettle",
                        "polarity": True,
                        "status": "prospective",
                        "source_span": "准备马上接点热水",
                    },
                    condition="准备马上接点热水",
                    scope="电热水壶",
                )
            ],
            expected={"V8D-E11": "SUPPORTED"},
        )
    )

    scene = "室友指着你的移动电源，问能不能借到晚饭前。"
    cases.append(
        _case(
            "V9D-Q22",
            "power_bank_unconditional_support",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E12",
                    fact={
                        "kind": "object",
                        "subject": "shared",
                        "predicate": "power_bank",
                        "object": "available",
                        "polarity": True,
                        "status": "current",
                        "source_span": "移动电源",
                    },
                    condition="移动电源",
                    scope="移动电源",
                )
            ],
            expected={"V8D-E12": "SUPPORTED"},
        )
    )

    scene = "室友拿起你的充电线，问能不能借一根数据线。"
    cases.append(
        _case(
            "V9D-Q23",
            "power_bank_scope_mismatch",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E12",
                    fact={
                        "kind": "object",
                        "subject": "shared",
                        "predicate": "power_bank",
                        "object": "requested",
                        "polarity": True,
                        "status": "current",
                        "source_span": "充电线",
                    },
                    condition="充电线",
                    scope="充电线",
                )
            ],
            expected={"V8D-E12": "INSUFFICIENT"},
        )
    )

    scene = "室友把电热毯铺在床上，问能不能冬天使用。"
    cases.append(
        _case(
            "V9D-Q24",
            "unknown_profile_item",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E13",
                    fact={
                        "kind": "object",
                        "subject": "shared",
                        "predicate": "electric_blanket",
                        "object": "requested",
                        "polarity": True,
                        "status": "current",
                        "source_span": "电热毯",
                    },
                    condition="电热毯",
                    scope="电热毯",
                )
            ],
            expected={"V8D-E13": "INSUFFICIENT"},
        )
    )
    return cases


def build_condition_probes(cases: list[dict[str, object]]) -> list[dict[str, object]]:
    by_id = {case["id"]: case for case in cases}

    def probe(
        probe_id: str,
        case_id: str,
        entry_id: str,
        expected: str,
    ) -> dict[str, object]:
        case = by_id[case_id]
        facts = [
            row["fact"]
            for row in case["grounded_facts"]
            if row["evidence_id"] == entry_id
        ]
        return {
            "id": probe_id,
            "group": case["group"],
            "entry_id": entry_id,
            "facts": facts,
            "expected": expected,
        }

    return [
        probe("V9D-P01", "V9D-Q01", "V8D-E01", "holds"),
        probe("V9D-P02", "V9D-Q02", "V8D-E17", "holds"),
        probe("V9D-P03", "V9D-Q03", "V8D-E17", "fails"),
        probe("V9D-P04", "V9D-Q04", "V8D-E02", "holds"),
        probe("V9D-P05", "V9D-Q05", "V8D-E02", "fails"),
        probe("V9D-P06", "V9D-Q06", "V8D-E03", "holds"),
        probe("V9D-P07", "V9D-Q07", "V8D-E03", "fails"),
        probe("V9D-P08", "V9D-Q08", "V8D-E04", "holds"),
        probe("V9D-P09", "V9D-Q09", "V8D-E04", "fails"),
        probe("V9D-P10", "V9D-Q10", "V8D-E05", "holds"),
        probe("V9D-P11", "V9D-Q11", "V8D-E05", "fails"),
        probe("V9D-P12", "V9D-Q12", "V8D-E06", "holds"),
        probe("V9D-P13", "V9D-Q13", "V8D-E06", "fails"),
        probe("V9D-P14", "V9D-Q14", "V8D-E07", "holds"),
        probe("V9D-P15", "V9D-Q15", "V8D-E07", "fails"),
        probe("V9D-P16", "V9D-Q16", "V8D-E08", "holds"),
        probe("V9D-P17", "V9D-Q20", "V8D-E10", "unknown"),
        probe("V9D-P18", "V9D-Q21", "V8D-E11", "holds"),
        probe("V9D-P19", "V9D-Q22", "V8D-E12", "holds"),
        probe("V9D-P20", "V9D-Q24", "V8D-E13", "holds"),
    ]


def build_fixture() -> dict[str, object]:
    cases = build_cases()
    return {
        "version": "evidence-roles-dev-v9",
        "purpose": "evidence_role_development_v9",
        "synthetic_only": True,
        "entries_from": ENTRIES_FROM,
        "description": (
            "New v9 development scenes. Role-separated condition and scope "
            "evidence is compiled to exact character offsets; no retired "
            "question is reused."
        ),
        "cases": cases,
        "condition_probes": build_condition_probes(cases),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    output = args.output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"v9 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            build_fixture(),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
