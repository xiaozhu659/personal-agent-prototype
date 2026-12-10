"""Build the post-freeze v11 fresh fixture without running it."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_fresh_v11_once.json"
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
) -> dict[str, object]:
    return {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "polarity": True,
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
                "text": "请依据当前场景判断这条已确认的时间范围记录是否适用。",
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
    cases: list[dict[str, object]] = []

    cases.append(
        _case(
            "V11F-Q01",
            "fresh_night_before_midnight",
            "23:58，宿舍大灯仍亮着，室友把明天的课本摆到床头。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1438,
                source_span="23:58，宿舍大灯仍亮着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q02",
            "fresh_night_after_midnight",
            "00:12，主照明没有关，室友还坐在床沿回消息。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=12,
                source_span="00:12，主照明没有关",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q03",
            "fresh_night_last_inside_minute",
            "06:59，宿舍顶灯开着，走廊里已经有人去洗漱。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=419,
                source_span="06:59，宿舍顶灯开着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q04",
            "fresh_night_end_exclusive",
            "07:02，宿舍顶灯亮着，室友把闹钟按掉。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=422,
                source_span="07:02，宿舍顶灯亮着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q05",
            "fresh_window_start_inclusive",
            "08:00，窗扇敞开，阳台上的衣服被晨风吹动。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=480,
                source_span="08:00，窗扇敞开",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q06",
            "fresh_window_inside",
            "17:30，窗户开着，室友把晾干的杯子收回柜子。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1050,
                source_span="17:30，窗户开着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q07",
            "fresh_window_end_exclusive",
            "18:20，窗户打开着，楼下广播开始播放晚间通知。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1100,
                source_span="18:20，窗户打开着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q08",
            "fresh_weekday_match",
            "周五18:20，宿舍扬声器播放音乐，室友在给绿植浇水。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1100,
                weekday=4,
                source_span="周五18:20，宿舍扬声器播放音乐",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q09",
            "fresh_weekday_late",
            "周五22:50，音响还在播放歌曲，室友坐在椅子上休息。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1370,
                weekday=4,
                source_span="周五22:50，音响还在播放歌曲",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q10",
            "fresh_weekday_mismatch",
            "星期日18:20，音箱播放音乐，室友在收拾背包。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1100,
                weekday=6,
                source_span="星期日18:20，音箱播放音乐",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q11",
            "fresh_washing_inside",
            "22:45，洗衣机正在漂洗，室友把洗衣液放回架子上。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1365,
                source_span="22:45，洗衣机正在漂洗",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q12",
            "fresh_washing_last_inside_minute",
            "23:29，洗衣机进入脱水，室友在阳台等结束。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1409,
                source_span="23:29，洗衣机进入脱水",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q13",
            "fresh_washing_end_exclusive",
            "23:40，洗衣设备还在运行，室友把洗衣袋收起来。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1420,
                source_span="23:40，洗衣设备还在运行",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q14",
            "fresh_hair_dryer_start",
            "00:30，风筒开始工作，室友把毛巾搭在椅背上。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=30,
                source_span="00:30，风筒开始工作",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q15",
            "fresh_hair_dryer_late",
            "05:50，吹风机还没有停，浴室镜子上有水汽。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=350,
                source_span="05:50，吹风机还没有停",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q16",
            "fresh_hair_dryer_end_exclusive",
            "06:30，吹风机仍在响，室友把插头绕好。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=390,
                source_span="06:30，吹风机仍在响",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q17",
            "fresh_call_before_midnight",
            "周六23:35，室友在宿舍接听语音电话，桌上台灯开着。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=1415,
                weekday=5,
                source_span="周六23:35，室友在宿舍接听语音电话",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q18",
            "fresh_call_after_midnight",
            "周日00:30，宿舍里有人使用语音通话，室友戴着耳机。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=30,
                weekday=6,
                source_span="周日00:30，宿舍里有人使用语音通话",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q19",
            "fresh_call_last_inside_minute",
            "周日06:59，宿舍里仍有人语音通话，窗帘还没有拉开。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=419,
                weekday=6,
                source_span="周日06:59，宿舍里仍有人语音通话",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q20",
            "fresh_call_end_exclusive",
            "周日07:00，宿舍里还在语音通话，室友把水杯放在窗台。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=420,
                weekday=6,
                source_span="周日07:00，宿舍里还在语音通话",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q21",
            "fresh_print_start",
            "18:00，室友准备打印实验报告，打印机的纸盒已经合上。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1080,
                status="prospective",
                source_span="18:00，室友准备打印实验报告",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q22",
            "fresh_print_end_exclusive",
            "22:00，室友打算打印一页表格，电脑屏幕还亮着。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1320,
                status="prospective",
                source_span="22:00，室友打算打印一页表格",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11F-Q23",
            "fresh_missing_timezone",
            "23:40，宿舍顶灯亮着，室友在给手机充电。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1420,
                source_span="23:40，宿舍顶灯亮着",
            ),
            expected="INSUFFICIENT",
            timezone=None,
        )
    )
    cases.append(
        _case(
            "V11F-Q24",
            "fresh_scope_missing",
            "23:40，宿舍里有一盏灯亮着，室友在整理耳机线。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1420,
                source_span="23:40，宿舍里有一盏灯亮着",
            ),
            expected="INSUFFICIENT",
        )
    )
    return cases


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V11F-P01",
            "group": "fresh_time_boundary",
            "entry_id": "V8D-E20",
            "facts": [
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=480,
                    source_span="08:00，窗户开启",
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V11F-P02",
            "group": "fresh_time_boundary",
            "entry_id": "V8D-E20",
            "facts": [
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=1080,
                    source_span="18:00，窗户开启",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-fresh-v11",
        "purpose": "model_extraction_time_window_fresh_v11_once",
        "synthetic_only": True,
        "description": (
            "Post-freeze one-shot v11 fresh fixture. It must not be evaluated "
            "during development or used to change v11 code or prompts."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v11 fresh fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
