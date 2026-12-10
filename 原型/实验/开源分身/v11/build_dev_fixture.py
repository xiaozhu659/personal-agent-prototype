"""Build the v11 development fixture for model facts plus v10 time windows."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_dev_v11.json"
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
                "text": "依据当前场景说明本人已经确认的时间范围偏好。",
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
            "V11D-Q01",
            "cross_midnight_inside_before_midnight",
            "23:45，晚自习回来推开门，宿舍顶灯还亮着，室友正在收书包。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1425,
                source_span="23:45，晚自习回来推开门，宿舍顶灯还亮着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q02",
            "cross_midnight_inside_after_midnight",
            "06:45，天刚亮，宿舍主照明仍然开着，室友还在睡觉。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=405,
                source_span="06:45，天刚亮，宿舍主照明仍然开着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q03",
            "cross_midnight_end_exclusive",
            "07:05，宿舍顶灯还亮着，室友已经开始换外出鞋。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=425,
                source_span="07:05，宿舍顶灯还亮着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q04",
            "cross_midnight_before_start",
            "23:29，宿舍大灯亮着，室友刚从楼道接水回来。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1409,
                source_span="23:29，宿舍大灯亮着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q05",
            "same_day_start_inclusive",
            "08:00，晨风从窗扇吹进来，室友把水杯放回桌上。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=480,
                source_span="08:00，晨风从窗扇吹进来",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q06",
            "same_day_inside_end",
            "17:59，窗户仍然开着，室友在桌边整理课程资料。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1079,
                source_span="17:59，窗户仍然开着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q07",
            "same_day_end_exclusive",
            "18:00，窗户还打开着，楼下传来食堂排队的声音。",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1080,
                source_span="18:00，窗户还打开着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q08",
            "weekday_anchor_match",
            "周五18:05，宿舍音箱开始播放轻音乐，室友在整理桌面。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1085,
                weekday=4,
                source_span="周五18:05，宿舍音箱开始播放轻音乐",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q09",
            "weekday_anchor_mismatch",
            "周六18:00，扬声器里放着歌曲，室友在擦书桌。",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1080,
                weekday=5,
                source_span="周六18:00，扬声器里放着歌曲",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q10",
            "short_window_start",
            "22:30，洗衣机开始进水，室友把洗衣篮放在旁边。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1350,
                source_span="22:30，洗衣机开始进水",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q11",
            "short_window_end_exclusive",
            "23:30，洗衣设备仍在运转，室友把衣架摆好。",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1410,
                source_span="23:30，洗衣设备仍在运转",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q12",
            "night_window_inside",
            "04:30，风筒响了一阵，室友在镜子前吹头发。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=270,
                source_span="04:30，风筒响了一阵",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q13",
            "night_window_end_exclusive",
            "06:10，吹风机还响着，窗外已经有鸟叫。",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=370,
                source_span="06:10，吹风机还响着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q14",
            "weekday_cross_midnight_before_midnight",
            "周六23:50，室友在宿舍使用语音通话，声音压得很低。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=1430,
                weekday=5,
                source_span="周六23:50，室友在宿舍使用语音通话",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q15",
            "weekday_cross_midnight_after_midnight",
            "周日06:50，宿舍里有人语音通话，室友刚把窗帘拉开。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=410,
                weekday=6,
                source_span="周日06:50，宿舍里有人语音通话",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q16",
            "weekday_cross_midnight_end_exclusive",
            "周日07:10，宿舍里还在语音通话，室友在找耳机。",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=430,
                weekday=6,
                source_span="周日07:10，宿舍里还在语音通话",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q17",
            "prospective_print_inside_window",
            "19:10，室友准备打印课程表，打印机已经连上电脑。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1150,
                status="prospective",
                source_span="19:10，室友准备打印课程表",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q18",
            "completed_state_conflicts_with_prospective_window",
            "22:10，打印机已经完成打印，室友取走课程表。",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1330,
                status="completed",
                source_span="22:10，打印机已经完成打印",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q19",
            "door_cross_midnight_inside",
            "23:10，阳台门开着，室友把刚洗好的毛巾挂好。",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                clock_minutes=1390,
                source_span="23:10，阳台门开着",
            ),
            expected="SUPPORTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q20",
            "door_cross_midnight_end_exclusive",
            "08:05，推拉门还打开着，室友把晾衣杆收回来。",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                clock_minutes=485,
                source_span="08:05，推拉门还打开着",
            ),
            expected="CONTRADICTED",
        )
    )
    cases.append(
        _case(
            "V11D-Q21",
            "missing_timezone_is_unknown",
            "23:55，宿舍顶灯亮着，室友把充电线插到床边。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1435,
                source_span="23:55，宿舍顶灯亮着",
            ),
            expected="INSUFFICIENT",
            timezone=None,
        )
    )
    cases.append(
        _case(
            "V11D-Q22",
            "missing_clock_is_unknown",
            "主灯亮着，室友坐在床边看手机。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=None,
                source_span="主灯亮着",
            ),
            expected="INSUFFICIENT",
        )
    )
    cases.append(
        _case(
            "V11D-Q23",
            "scope_not_bound_in_scene",
            "22:20，房间里的灯亮着，室友在翻找充电器。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1340,
                source_span="22:20，房间里的灯亮着",
            ),
            expected="INSUFFICIENT",
        )
    )
    cases.append(
        _case(
            "V11D-Q24",
            "separate_scope_span_from_condition",
            "23:45，灯亮着，顶灯确实没有关。",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1425,
                source_span="23:45，灯亮着",
            ),
            expected="SUPPORTED",
        )
    )
    return cases


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V11D-P01",
            "group": "time_window_boundary",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1410,
                    source_span="23:30，主灯开启",
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V11D-P02",
            "group": "time_window_boundary",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=420,
                    source_span="07:00，主灯开启",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-dev-v11",
        "purpose": "model_extraction_time_window_development_v11",
        "synthetic_only": True,
        "description": (
            "v11 development fixture for model-shaped scene facts feeding "
            "explicit v10 time windows. Questions do not reuse retired sets."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v11 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
