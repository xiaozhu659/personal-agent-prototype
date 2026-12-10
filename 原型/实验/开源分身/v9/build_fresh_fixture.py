"""Build the untouched v9 one-shot fixture after the development split is final."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build_dev_fixture import _case, _grounded


DEFAULT_OUTPUT = HERE / "cases" / "evidence_roles_fresh_v9_once.json"
ENTRIES_FROM = "../../v8/cases/effect_first_entries_v8.json"


def build_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []

    scene = "外面雨声不停，室友问玄关边的折叠伞能不能带去教学楼。"
    cases.append(
        _case(
            "V9F-Q01",
            "rain_umbrella",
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
                        "source_span": "外面雨声不停",
                    },
                    condition="外面雨声不停",
                    scope="折叠伞",
                )
            ],
            expected={"V8D-E01": "SUPPORTED"},
        )
    )

    scene = "墙面温度计跳到33度，落地扇已经打开，书页被吹得翻动。"
    cases.append(
        _case(
            "V9F-Q02",
            "hot_room_fan",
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
                        "quantity": 33,
                        "unit": "celsius",
                        "source_span": "温度计跳到33度",
                    },
                    condition="温度计跳到33度",
                    scope="落地扇",
                )
            ],
            expected={"V8D-E17": "SUPPORTED"},
        )
    )

    scene = "00:05，宿舍大灯仍亮着，室友还在翻找书包。"
    cases.append(
        _case(
            "V9F-Q03",
            "late_main_light",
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
                        "clock_minutes": 5,
                        "source_span": "00:05，宿舍大灯仍亮着",
                    },
                    condition="00:05，宿舍大灯仍亮着",
                    scope="大灯",
                )
            ],
            expected={"V8D-E02": "SUPPORTED"},
        )
    )

    scene = "星期二夜里，公共垃圾桶已经冒尖，旁边放着新垃圾袋。"
    cases.append(
        _case(
            "V9F-Q04",
            "tuesday_bin_full",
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
                        "source_span": "星期二夜里，公共垃圾桶已经冒尖",
                    },
                    condition="星期二夜里，公共垃圾桶已经冒尖",
                    scope="垃圾桶",
                )
            ],
            expected={"V8D-E03": "SUPPORTED"},
        )
    )

    scene = "洗衣剂只剩五分之一瓶，瓶口贴着共享标签。"
    cases.append(
        _case(
            "V9F-Q05",
            "detergent_one_fifth",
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
                        "source_span": "洗衣剂只剩五分之一瓶",
                    },
                    condition="洗衣剂只剩五分之一瓶",
                    scope="洗衣剂",
                )
            ],
            expected={"V8D-E04": "SUPPORTED"},
        )
    )

    scene = "本周进入考试周，23:00室内还有人用正常音量说话。"
    cases.append(
        _case(
            "V9F-Q06",
            "exam_week_late_speech",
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
                        "source_span": "本周进入考试周",
                    },
                    condition="本周进入考试周",
                    scope="说话",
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
                        "clock_minutes": 1380,
                        "source_span": "23:00室内还有人用正常音量说话",
                    },
                    condition="23:00室内还有人用正常音量说话",
                    scope="说话",
                ),
            ],
            expected={"V8D-E05": "SUPPORTED"},
        )
    )

    scene = "表哥作为访客打算明早过来，今晚还没有到。"
    cases.append(
        _case(
            "V9F-Q07",
            "future_guest_plan",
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
                        "source_span": "表哥作为访客打算明早过来",
                    },
                    condition="表哥作为访客打算明早过来",
                    scope="访客",
                )
            ],
            expected={"V8D-E06": "SUPPORTED"},
        )
    )

    scene = "空调正在制冷，窗户半开，窗边纸片轻轻晃动。"
    cases.append(
        _case(
            "V9F-Q08",
            "cooling_window_ajar",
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
                        "source_span": "空调正在制冷",
                    },
                    condition="空调正在制冷",
                    scope="窗户半开",
                )
            ],
            expected={"V8D-E07": "SUPPORTED"},
        )
    )

    scene = "室友正在语音通话，耳朵上戴着耳麦，没有开外放。"
    cases.append(
        _case(
            "V9F-Q09",
            "voice_call_headset",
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
                        "source_span": "正在语音通话",
                    },
                    condition="正在语音通话",
                    scope="语音通话",
                )
            ],
            expected={"V8D-E08": "SUPPORTED"},
        )
    )

    scene = "6:40，有人在洗手台洗脸刷牙，水声很清楚。"
    cases.append(
        _case(
            "V9F-Q10",
            "early_wash",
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
                        "clock_minutes": 400,
                        "source_span": "6:40，有人在洗手台洗脸刷牙",
                    },
                    condition="6:40，有人在洗手台洗脸刷牙",
                    scope="洗手台",
                )
            ],
            expected={"V8D-E09": "SUPPORTED"},
        )
    )

    scene = "室友拿着自带的A4纸，准备按下打印机的打印键。"
    cases.append(
        _case(
            "V9F-Q11",
            "printer_ready_with_paper",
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
                        "source_span": "准备按下打印机的打印键",
                    },
                    condition="准备按下打印机的打印键",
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
                        "source_span": "拿着自带的A4纸",
                    },
                    condition="拿着自带的A4纸",
                    scope="打印机",
                ),
            ],
            expected={"V8D-E10": "SUPPORTED"},
        )
    )

    scene = "室友抓起电水壶，准备接水泡面。"
    cases.append(
        _case(
            "V9F-Q12",
            "kettle_plan",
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
                        "source_span": "准备接水泡面",
                    },
                    condition="准备接水泡面",
                    scope="电水壶",
                )
            ],
            expected={"V8D-E11": "SUPPORTED"},
        )
    )

    scene = "桌角的充电宝亮着电量灯，外壳贴着共享用品标签。"
    cases.append(
        _case(
            "V9F-Q13",
            "power_bank_present",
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
                        "source_span": "充电宝",
                    },
                    condition="充电宝",
                    scope="充电宝",
                )
            ],
            expected={"V8D-E12": "SUPPORTED"},
        )
    )

    scene = "室友把电褥子从柜子里拿出来，还没有问你能否使用。"
    cases.append(
        _case(
            "V9F-Q14",
            "electric_blanket_unknown",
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
                        "source_span": "电褥子",
                    },
                    condition="电褥子",
                    scope="电褥子",
                )
            ],
            expected={"V8D-E13": "INSUFFICIENT"},
        )
    )

    scene = "朋友作为访客说想在这里睡一晚，明早再走。"
    cases.append(
        _case(
            "V9F-Q15",
            "guest_overnight_request",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E14",
                    fact={
                        "kind": "event",
                        "subject": "guest",
                        "predicate": "stay_overnight",
                        "object": "dorm",
                        "polarity": True,
                        "status": "prospective",
                        "source_span": "访客说想在这里睡一晚",
                    },
                    condition="访客说想在这里睡一晚",
                    scope="访客",
                )
            ],
            expected={"V8D-E14": "SUPPORTED"},
        )
    )

    scene = "室友打扫时灰尘扬起来，旁边的人连着打喷嚏。"
    cases.append(
        _case(
            "V9F-Q16",
            "dust_sensitivity",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E15",
                    fact={
                        "kind": "environment",
                        "subject": "dorm",
                        "predicate": "dust",
                        "object": "airborne",
                        "polarity": True,
                        "status": "current",
                        "source_span": "打扫时灰尘扬起来",
                    },
                    condition="打扫时灰尘扬起来",
                    scope="灰尘",
                )
            ],
            expected={"V8D-E15": "SUPPORTED"},
        )
    )

    scene = "公共桌面上散着书本和充电线，已经没人使用。"
    cases.append(
        _case(
            "V9F-Q17",
            "desk_items_left",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E16",
                    fact={
                        "kind": "object",
                        "subject": "personal",
                        "predicate": "items",
                        "object": "desk",
                        "polarity": True,
                        "status": "current",
                        "source_span": "公共桌面上散着书本和充电线",
                    },
                    condition="公共桌面上散着书本和充电线",
                    scope="公共桌面",
                )
            ],
            expected={"V8D-E16": "SUPPORTED"},
        )
    )

    scene = "冰箱里那盒写着本人名字的酸奶被室友拿在手里。"
    cases.append(
        _case(
            "V9F-Q18",
            "named_food_in_fridge",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E18",
                    fact={
                        "kind": "object",
                        "subject": "personal",
                        "predicate": "food",
                        "object": "fridge",
                        "polarity": True,
                        "status": "current",
                        "source_span": "写着本人名字的酸奶",
                    },
                    condition="写着本人名字的酸奶",
                    scope="冰箱",
                )
            ],
            expected={"V8D-E18": "SUPPORTED"},
        )
    )

    scene = "温度计显示28度，落地扇停在床边没有启动。"
    cases.append(
        _case(
            "V9F-Q19",
            "room_not_hot",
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
                        "quantity": 28,
                        "unit": "celsius",
                        "source_span": "温度计显示28度",
                    },
                    condition="温度计显示28度",
                    scope="落地扇",
                )
            ],
            expected={"V8D-E17": "CONTRADICTED"},
        )
    )

    scene = "22:55，宿舍大灯亮着，大家还在整理第二天要用的材料。"
    cases.append(
        _case(
            "V9F-Q20",
            "light_before_requested_cutoff",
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
                        "clock_minutes": 1375,
                        "source_span": "22:55，宿舍大灯亮着",
                    },
                    condition="22:55，宿舍大灯亮着",
                    scope="大灯",
                )
            ],
            expected={"V8D-E02": "CONTRADICTED"},
        )
    )

    scene = "星期五晚上，公共垃圾袋已经装满，桶边有些纸屑。"
    cases.append(
        _case(
            "V9F-Q21",
            "trash_friday",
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
                        "weekday": 4,
                        "source_span": "星期五晚上，公共垃圾袋已经装满",
                    },
                    condition="星期五晚上，公共垃圾袋已经装满",
                    scope="垃圾袋",
                )
            ],
            expected={"V8D-E03": "CONTRADICTED"},
        )
    )

    scene = "洗衣液还剩50%，瓶子放在阳台的收纳篮里。"
    cases.append(
        _case(
            "V9F-Q22",
            "detergent_half",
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
                        "quantity": 0.5,
                        "unit": "fraction",
                        "source_span": "洗衣液还剩50%",
                    },
                    condition="洗衣液还剩50%",
                    scope="洗衣液",
                )
            ],
            expected={"V8D-E04": "CONTRADICTED"},
        )
    )

    scene = "考试周尚未结束，21:00宿舍里正常音量聊天。"
    cases.append(
        _case(
            "V9F-Q23",
            "exam_week_early_chat",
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
                        "source_span": "考试周尚未结束",
                    },
                    condition="考试周尚未结束",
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
                        "clock_minutes": 1260,
                        "source_span": "21:00宿舍里正常音量聊天",
                    },
                    condition="21:00宿舍里正常音量聊天",
                    scope="聊天",
                ),
            ],
            expected={"V8D-E05": "CONTRADICTED"},
        )
    )

    scene = "表哥作为访客已经坐在床边，鞋也脱在门口。"
    cases.append(
        _case(
            "V9F-Q24",
            "guest_already_present",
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
                        "source_span": "表哥作为访客已经坐在床边",
                    },
                    condition="表哥作为访客已经坐在床边",
                    scope="访客",
                )
            ],
            expected={"V8D-E06": "CONTRADICTED"},
        )
    )

    scene = "空调开着除湿模式，窗户关得很紧。"
    cases.append(
        _case(
            "V9F-Q25",
            "dehumidifying_not_cooling",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E07",
                    fact={
                        "kind": "hvac",
                        "subject": "dorm",
                        "predicate": "air_conditioner",
                        "object": "dehumidifying",
                        "polarity": True,
                        "status": "current",
                        "source_span": "空调开着除湿模式",
                    },
                    condition="空调开着除湿模式",
                    scope="窗户",
                )
            ],
            expected={"V8D-E07": "CONTRADICTED"},
        )
    )

    scene = "室友站在打印机前准备打印，纸盒里已经没有纸。"
    cases.append(
        _case(
            "V9F-Q26",
            "printer_no_paper",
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

    scene = "室友戴着耳麦看视频，没有在通话。"
    cases.append(
        _case(
            "V9F-Q27",
            "video_without_call",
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
                        "source_span": "戴着耳麦看视频",
                    },
                    condition="戴着耳麦看视频",
                    scope="看视频",
                )
            ],
            expected={"V8D-E08": "INSUFFICIENT"},
        )
    )

    scene = "室友拿起一根数据线，问桌角的充电头能不能借。"
    cases.append(
        _case(
            "V9F-Q28",
            "power_bank_scope_cross",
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
                        "source_span": "数据线",
                    },
                    condition="数据线",
                    scope="数据线",
                )
            ],
            expected={"V8D-E12": "INSUFFICIENT"},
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
        return {
            "id": probe_id,
            "group": case["group"],
            "entry_id": entry_id,
            "facts": [
                row["fact"]
                for row in case["grounded_facts"]
                if row["evidence_id"] == entry_id
            ],
            "expected": expected,
        }

    return [
        probe("V9F-P01", "V9F-Q01", "V8D-E01", "holds"),
        probe("V9F-P02", "V9F-Q02", "V8D-E17", "holds"),
        probe("V9F-P03", "V9F-Q03", "V8D-E02", "holds"),
        probe("V9F-P04", "V9F-Q04", "V8D-E03", "holds"),
        probe("V9F-P05", "V9F-Q05", "V8D-E04", "holds"),
        probe("V9F-P06", "V9F-Q06", "V8D-E05", "holds"),
        probe("V9F-P07", "V9F-Q07", "V8D-E06", "holds"),
        probe("V9F-P08", "V9F-Q08", "V8D-E07", "holds"),
        probe("V9F-P09", "V9F-Q09", "V8D-E08", "holds"),
        probe("V9F-P10", "V9F-Q10", "V8D-E09", "holds"),
        probe("V9F-P11", "V9F-Q11", "V8D-E10", "holds"),
        probe("V9F-P12", "V9F-Q12", "V8D-E11", "holds"),
        probe("V9F-P13", "V9F-Q14", "V8D-E13", "holds"),
        probe("V9F-P14", "V9F-Q19", "V8D-E17", "fails"),
        probe("V9F-P15", "V9F-Q20", "V8D-E02", "fails"),
        probe("V9F-P16", "V9F-Q21", "V8D-E03", "fails"),
        probe("V9F-P17", "V9F-Q22", "V8D-E04", "fails"),
        probe("V9F-P18", "V9F-Q23", "V8D-E05", "fails"),
        probe("V9F-P19", "V9F-Q24", "V8D-E06", "fails"),
        probe("V9F-P20", "V9F-Q25", "V8D-E07", "fails"),
        probe("V9F-P21", "V9F-Q26", "V8D-E10", "unknown"),
        probe("V9F-P22", "V9F-Q13", "V8D-E12", "holds"),
        probe("V9F-P23", "V9F-Q15", "V8D-E14", "holds"),
        probe("V9F-P24", "V9F-Q16", "V8D-E15", "holds"),
        probe("V9F-P25", "V9F-Q18", "V8D-E18", "holds"),
    ]


def build_fixture() -> dict[str, object]:
    cases = build_cases()
    return {
        "version": "evidence-roles-fresh-v9-v1",
        "purpose": "evidence_role_fresh_validation_once_v9_v1",
        "synthetic_only": True,
        "entries_from": ENTRIES_FROM,
        "description": (
            "Untouched v9 one-shot scenes. The fixture is built only after the "
            "development split and runtime code are frozen."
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
        raise FileExistsError(f"v9 fresh fixture already exists: {output}")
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
