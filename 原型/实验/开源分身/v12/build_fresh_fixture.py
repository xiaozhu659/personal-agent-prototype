"""Build the sealed-once v12 fresh fixture after the code freeze."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_fresh_v12_once.json"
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
    fact: dict[str, object],
    expected: str,
    timezone: str | None = "Asia/Shanghai",
) -> dict[str, object]:
    return {
        "id": case_id,
        "group": group,
        "question": question,
        "scenario_facts": [fact],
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
            "V12F-Q01",
            "main_light_inside_late",
            "23:31，宿舍主灯没有关闭，室友把背包放回椅子旁。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                source_span="23:31，宿舍主灯没有关闭",
                clock_minutes=1411,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q02",
            "main_light_inside_after_midnight",
            "凌晨01:10，顶灯依旧点亮，书桌上摊着实验报告。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                source_span="凌晨01:10，顶灯依旧点亮",
                clock_minutes=70,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q03",
            "main_light_end_exclusive",
            "07:00，主照明还照亮房间，窗帘尚未拉开。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                source_span="07:00，主照明还照亮房间",
                clock_minutes=420,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q04",
            "main_light_before_start",
            "23:29，主灯亮着，室友正给水杯续水。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                source_span="23:29，主灯亮着",
                clock_minutes=1409,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q05",
            "main_light_scope_not_bound",
            "23:45，只开了书桌小灯，室友在抄课程表。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                source_span="23:45，只开了书桌小灯",
                clock_minutes=1425,
            ),
            expected="INSUFFICIENT",
        ),
        _case(
            "V12F-Q06",
            "window_start_inclusive",
            "08:00，窗扇被推开，室友把洗好的杯子摆到桌上。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                source_span="08:00，窗扇被推开",
                clock_minutes=480,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q07",
            "window_inside_afternoon",
            "13:25，窗户保持开启，风吹动桌角的便签。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                source_span="13:25，窗户保持开启",
                clock_minutes=805,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q08",
            "window_end_exclusive",
            "18:00，窗户还没合上，室友开始整理书包。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                source_span="18:00，窗户还没合上",
                clock_minutes=1080,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q09",
            "window_clock_missing",
            "中午，窗户开放，室友给绿植浇水。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                source_span="中午，窗户开放",
                clock_minutes=None,
            ),
            expected="INSUFFICIENT",
        ),
        _case(
            "V12F-Q10",
            "music_friday_inside_start",
            "周五18:01，桌面音箱播放英语听力，室友收拾桌面。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                source_span="周五18:01，桌面音箱播放英语听力",
                clock_minutes=1081,
                weekday=4,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q11",
            "music_friday_inside_late",
            "周五22:59，音响仍在放歌，室友把台历翻到下周。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                source_span="周五22:59，音响仍在放歌",
                clock_minutes=1379,
                weekday=4,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q12",
            "music_end_exclusive",
            "周五23:00，扬声器还在播放，室友准备关机。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                source_span="周五23:00，扬声器还在播放",
                clock_minutes=1380,
                weekday=4,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q13",
            "music_weekday_mismatch",
            "周四19:20，音箱播放播客，室友坐在床边。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                source_span="周四19:20，音箱播放播客",
                clock_minutes=1160,
                weekday=3,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q14",
            "music_negative_state",
            "周五20:30，扬声器没有外放，室友戴着耳机查单词。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                source_span="周五20:30，扬声器没有外放",
                clock_minutes=1230,
                weekday=4,
                polarity=False,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q15",
            "washer_start_inclusive",
            "22:30，洗衣机开始转动，室友把洗衣篮靠墙放好。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                source_span="22:30，洗衣机开始转动",
                clock_minutes=1350,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q16",
            "washer_inside_late",
            "23:29，洗衣设备仍在漂洗，室友检查水龙头。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                source_span="23:29，洗衣设备仍在漂洗",
                clock_minutes=1409,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q17",
            "washer_end_exclusive",
            "23:30，洗衣机完成最后一次转动，室友打开盖子。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                source_span="23:30，洗衣机完成最后一次转动",
                clock_minutes=1410,
                status="completed",
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q18",
            "washer_negative_state",
            "22:45，洗衣设备已经停止，室友把洗衣液放回架子。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                source_span="22:45，洗衣设备已经停止",
                clock_minutes=1365,
                polarity=False,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q19",
            "dryer_start_inclusive",
            "00:00，吹风机启动，室友用手护住头发。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                source_span="00:00，吹风机启动",
                clock_minutes=0,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q20",
            "dryer_inside_before_end",
            "05:59，风筒仍在工作，室友整理刘海。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                source_span="05:59，风筒仍在工作",
                clock_minutes=359,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q21",
            "dryer_end_exclusive",
            "06:00，吹风机停止运转，室友收起电源线。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                source_span="06:00，吹风机停止运转",
                clock_minutes=360,
                polarity=False,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q22",
            "dryer_before_start",
            "23:58，吹风机响着，室友试吹刚洗的头发。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                source_span="23:58，吹风机响着",
                clock_minutes=1438,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q23",
            "call_saturday_start",
            "周六23:30，室友在宿舍接语音电话，耳机只戴一侧。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                source_span="周六23:30，室友在宿舍接语音电话",
                clock_minutes=1410,
                weekday=5,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q24",
            "call_sunday_after_midnight",
            "周日00:15，室友还在通话，桌上亮着小灯。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                source_span="周日00:15，室友还在通话",
                clock_minutes=15,
                weekday=6,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q25",
            "call_sunday_end_exclusive",
            "周日07:00，室友结束通话，把手机放在枕边。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                source_span="周日07:00，室友结束通话",
                clock_minutes=420,
                weekday=6,
                status="completed",
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q26",
            "call_sunday_outside_window",
            "周日10:20，室友接电话，宿舍无人休息。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                source_span="周日10:20，室友接电话",
                clock_minutes=620,
                weekday=6,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q27",
            "call_negative_state",
            "周日02:20，室友没有语音通话，耳机放在桌上。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                source_span="周日02:20，室友没有语音通话",
                clock_minutes=140,
                weekday=6,
                polarity=False,
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q28",
            "printer_start_inclusive",
            "18:00，室友准备用打印机打印课程表，纸张已经装好。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                source_span="18:00，室友准备用打印机打印课程表",
                clock_minutes=1080,
                status="prospective",
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q29",
            "printer_end_exclusive",
            "22:00，室友的计划仍是打印资料，打印机尚未启动。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                source_span="22:00，室友的计划仍是打印资料",
                clock_minutes=1320,
                status="prospective",
            ),
            expected="CONTRADICTED",
        ),
        _case(
            "V12F-Q30",
            "printer_timezone_missing",
            "19:40，室友打算用打印机打印报名页，电脑上开着文件。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                source_span="19:40，室友打算用打印机打印报名页",
                clock_minutes=1180,
                status="prospective",
            ),
            expected="INSUFFICIENT",
            timezone=None,
        ),
        _case(
            "V12F-Q31",
            "door_cross_midnight_inside",
            "凌晨03:30，阳台推拉门敞着，室友在屋里喝水。",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                source_span="凌晨03:30，阳台推拉门敞着",
                clock_minutes=210,
            ),
            expected="SUPPORTED",
        ),
        _case(
            "V12F-Q32",
            "door_end_exclusive",
            "08:00，推拉门没有关闭，室友拿起书包。",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                source_span="08:00，推拉门没有关闭",
                clock_minutes=480,
            ),
            expected="CONTRADICTED",
        ),
    ]


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V12F-P01",
            "group": "main_light_boundary",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:30，主灯开启",
                    clock_minutes=1410,
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V12F-P02",
            "group": "main_light_boundary",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="07:00，主灯开启",
                    clock_minutes=420,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V12F-P03",
            "group": "hair_dryer_boundary",
            "entry_id": "V8D-E23",
            "facts": [
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="00:00，吹风机启动",
                    clock_minutes=0,
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V12F-P04",
            "group": "hair_dryer_boundary",
            "entry_id": "V8D-E23",
            "facts": [
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="06:00，吹风机停止",
                    clock_minutes=360,
                    polarity=False,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-fresh-v12-once",
        "purpose": "model_extraction_fresh_v12_once",
        "synthetic_only": True,
        "description": (
            "Sealed-once v12 fresh fixture for exact template-core extraction, "
            "safe structure degradation, and explicit time-window boundaries."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v12 fresh fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
