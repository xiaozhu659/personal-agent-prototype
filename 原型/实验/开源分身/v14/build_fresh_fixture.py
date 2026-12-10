"""Build the sealed-once v14 lifecycle fresh fixture after code freeze."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_fresh_v14_once.json"
ENTRIES_FROM = "../../v10/cases/entries_v10.json"


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    source_span: str,
    clock_minutes: int | None,
    weekday: int | None = None,
    status: str = "current",
    polarity: bool = True,
) -> dict[str, object]:
    return {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "polarity": polarity,
        "status": status,
        "weekday": weekday,
        "clock_minutes": clock_minutes,
        "quantity": None,
        "unit": "",
        "source_span": source_span,
    }


def _draft(evidence_id: str) -> dict[str, object]:
    return {
        "claims": [
            {
                "text": "依据当前场景判断该时间范围记录是否适用。",
                "evidence_ids": [evidence_id],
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
    evidence_id: str,
    facts: list[dict[str, object]],
    expected: str,
    timezone: str | None = "Asia/Shanghai",
) -> dict[str, object]:
    return {
        "id": case_id,
        "group": group,
        "question": question,
        "scenario_facts": facts,
        "expected_support": {evidence_id: expected},
        "draft": _draft(evidence_id),
        "timezone": timezone,
        "expected_accepted_evidence_ids": (
            [evidence_id] if expected == "SUPPORTED" else []
        ),
        "expected_gap_evidence_ids": (
            [evidence_id] if expected == "INSUFFICIENT" else []
        ),
    }


def build_cases() -> list[dict[str, object]]:
    return [
        _case(
            "V14F-Q01",
            "state_inside_complement_denied",
            "23:31，宿舍的主灯并未关闭，室友还在书桌前背单词。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:31，宿舍的主灯并未关闭",
                    clock_minutes=1411,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q02",
            "state_inside_early_morning",
            "06:58，顶灯持续开着，室友把袜子塞进洗衣袋。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="06:58，顶灯持续开着",
                    clock_minutes=418,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q03",
            "state_outside_after_end",
            "07:01，宿舍主照明已经熄灭，走廊传来脚步声。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="07:01，宿舍主照明已经熄灭",
                    clock_minutes=421,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q04",
            "state_outside_before_start",
            "22:59，大灯尚未点亮，室友靠台灯整理证件。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="22:59，大灯尚未点亮",
                    clock_minutes=1379,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q05",
            "window_inside_open",
            "08:02，窗扇保持敞开，室友把湿毛巾挂到阳台。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="08:02，窗扇保持敞开",
                    clock_minutes=482,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q06",
            "window_inside_complement_denied",
            "17:58，窗户并没有合上，室友给窗台的小盆栽浇水。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="17:58，窗户并没有合上",
                    clock_minutes=1078,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q07",
            "window_outside_closed",
            "18:02，窗扇关严，室友收起摆在窗边的雨伞。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="18:02，窗扇关严",
                    clock_minutes=1082,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q08",
            "window_outside_negative",
            "07:59，窗户还没打开，室友把外套从椅背拿起来。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="07:59，窗户还没打开",
                    clock_minutes=479,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q09",
            "music_inside_ongoing_start",
            "周五18:02，扬声器持续播放歌曲，室友在床边叠衣服。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五18:02，扬声器持续播放歌曲",
                    clock_minutes=1082,
                    weekday=4,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q10",
            "music_inside_ongoing_end",
            "周五22:58，音响仍在放歌，室友把水杯端到洗手台。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五22:58，音响仍在放歌",
                    clock_minutes=1378,
                    weekday=4,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q11",
            "music_outside_completed",
            "周五23:02，音乐播放已经结束，室友拔掉音箱电源。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五23:02，音乐播放已经结束",
                    clock_minutes=1382,
                    weekday=4,
                    status="completed",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q12",
            "music_outside_negative",
            "周五17:58，扬声器保持静音，室友翻看明天要交的作业。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五17:58，扬声器保持静音",
                    clock_minutes=1078,
                    weekday=4,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q13",
            "washer_inside_start",
            "22:31，洗衣设备开始转动，室友把洗衣篮靠墙放好。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="22:31，洗衣设备开始转动",
                    clock_minutes=1351,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q14",
            "washer_inside_near_end",
            "23:29，洗衣机没有停下，室友把柔顺剂收回柜里。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="23:29，洗衣机没有停下",
                    clock_minutes=1409,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q15",
            "washer_outside_completed",
            "23:31，洗衣设备刚结束脱水，室友合上机盖并拔掉插头。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="23:31，洗衣设备刚结束脱水",
                    clock_minutes=1411,
                    status="completed",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q16",
            "washer_outside_negative",
            "22:29，洗衣设备没有运转，室友把洗衣液放回架上。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="22:29，洗衣设备没有运转",
                    clock_minutes=1349,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q17",
            "dryer_inside_start",
            "00:01，风筒开始出热风，室友站在镜子前吹头发。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="00:01，风筒开始出热风",
                    clock_minutes=1,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q18",
            "dryer_inside_near_end",
            "05:58，吹风机依旧运转，室友把梳子放到洗手台边。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="05:58，吹风机依旧运转",
                    clock_minutes=358,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q19",
            "dryer_outside_completed",
            "06:02，风筒结束工作，室友把电源线绕好放进盒子。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="06:02，风筒结束工作",
                    clock_minutes=362,
                    status="completed",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q20",
            "dryer_outside_negative",
            "23:58，吹风机没有启动，室友用干毛巾擦头发。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="23:58，吹风机没有启动",
                    clock_minutes=1438,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q21",
            "call_inside_start",
            "周六23:31，室友接通宿舍里的语音电话，耳机线垂在床边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周六23:31，室友接通宿舍里的语音电话",
                    clock_minutes=1411,
                    weekday=5,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q22",
            "call_inside_after_midnight",
            "周日06:58，室友还在电话里说话，宿舍只亮着屏幕光。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日06:58，室友还在电话里说话",
                    clock_minutes=418,
                    weekday=6,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q23",
            "call_outside_completed",
            "周日07:02，语音通话已经挂断，室友把耳机收回盒中。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日07:02，语音通话已经挂断",
                    clock_minutes=422,
                    weekday=6,
                    status="completed",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q24",
            "call_inside_absent",
            "周日02:30，宿舍里没有进行通话，室友翻身继续睡。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日02:30，宿舍里没有进行通话",
                    clock_minutes=150,
                    weekday=6,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q25",
            "print_inside_prospective",
            "18:01，室友准备用打印机打印选课确认页，文件已经打开。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="18:01，室友准备用打印机打印选课确认页",
                    clock_minutes=1081,
                    status="prospective",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q26",
            "print_inside_near_end",
            "21:59，打印机旁的室友打算打印一页实验记录，纸盒已经合上。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="21:59，打印机旁的室友打算打印一页实验记录",
                    clock_minutes=1319,
                    status="prospective",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q27",
            "print_outside_after_end",
            "22:02，室友仍计划使用打印机，桌面摆着刚下载的材料。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="22:02，室友仍计划使用打印机",
                    clock_minutes=1322,
                    status="prospective",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q28",
            "print_prospective_negative",
            "20:30，室友决定暂不打印材料，打印机保持待机。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="20:30，室友决定暂不打印材料",
                    clock_minutes=1230,
                    status="prospective",
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q29",
            "door_inside_open",
            "22:01，阳台门没有关严，室友在室内给手机充电。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="22:01，阳台门没有关严",
                    clock_minutes=1321,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q30",
            "door_inside_early_morning",
            "07:58，推拉门仍然敞开，室友把行李箱拉进房间。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="07:58，推拉门仍然敞开",
                    clock_minutes=478,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14F-Q31",
            "door_outside_closed",
            "08:02，阳台门被关紧，室友把拖鞋放回鞋架。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="08:02，阳台门被关紧",
                    clock_minutes=482,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14F-Q32",
            "door_outside_open",
            "21:58，推拉门保持敞开，室友坐在桌边剪指甲。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="21:58，推拉门保持敞开",
                    clock_minutes=1318,
                )
            ],
            expected="CONTRADICTED",
        ),
    ]


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V14F-P01",
            "group": "state_complement_denied",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:45，顶灯没有熄灭",
                    clock_minutes=1425,
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14F-P02",
            "group": "completed_event_occurred",
            "entry_id": "V8D-E24",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日01:40，通话结束",
                    clock_minutes=100,
                    weekday=6,
                    status="completed",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14F-P03",
            "group": "prospective_negative",
            "entry_id": "V8D-E25",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="19:10，室友不准备打印",
                    clock_minutes=1150,
                    status="prospective",
                    polarity=False,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14F-P04",
            "group": "state_not_event",
            "entry_id": "V8D-E20",
            "facts": [
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="09:10，窗扇保持关闭",
                    clock_minutes=550,
                    polarity=False,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-fresh-v14-once",
        "purpose": "model_extraction_fresh_v14_once",
        "synthetic_only": True,
        "description": (
            "Sealed-once v14 fresh fixture for state complement negation, "
            "event occurrence, completed/ongoing/absent/prospective lifecycle, "
            "source grounding, scope restraint, and time-window boundaries."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v14 fresh fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
