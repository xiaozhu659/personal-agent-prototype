"""Build the v12 live-development fixture."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_dev_v12.json"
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
    cases: list[dict[str, object]] = []
    cases.extend(
        [
            _case(
                "V12D-Q01",
                "cross_midnight_inside",
                "23:40，室友关掉台灯，但宿舍主照明仍然亮着，准备洗漱。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1420,
                    source_span="23:40，室友关掉台灯，但宿舍主照明仍然亮着",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q02",
                "cross_midnight_after_midnight",
                "06:55，天还没完全亮，顶灯开着，室友在找校园卡。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=415,
                    source_span="06:55，天还没完全亮，顶灯开着",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q03",
                "cross_midnight_end_exclusive",
                "07:00，宿舍大灯仍开着，室友准备出门。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=420,
                    source_span="07:00，宿舍大灯仍开着",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q04",
                "cross_midnight_before_start",
                "22:50，主灯亮着，室友在吹头发。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1370,
                    source_span="22:50，主灯亮着",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q05",
                "same_day_start_inclusive",
                "08:00，窗户推开通风，室友把昨晚的衣服叠好。",
                evidence_id="V8D-E20",
                fact=_fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=480,
                    source_span="08:00，窗户推开通风",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q06",
                "same_day_inside",
                "17:40，窗扇保持打开，室友把洗好的袜子收进柜子。",
                evidence_id="V8D-E20",
                fact=_fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=1060,
                    source_span="17:40，窗扇保持打开",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q07",
                "same_day_end_exclusive",
                "18:00，窗户仍然敞开，室友打开台灯看讲义。",
                evidence_id="V8D-E20",
                fact=_fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=1080,
                    source_span="18:00，窗户仍然敞开",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q08",
                "weekday_anchor_match",
                "周五18:50，书桌旁的小音箱正在播放音乐，室友晾毛巾。",
                evidence_id="V8D-E21",
                fact=_fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1130,
                    weekday=4,
                    source_span="周五18:50，书桌旁的小音箱正在播放音乐",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q09",
                "weekday_anchor_mismatch",
                "周六19:10，音响放着歌，室友在找充电器。",
                evidence_id="V8D-E21",
                fact=_fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1150,
                    weekday=5,
                    source_span="周六19:10，音响放着歌",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q10",
                "short_window_inside",
                "22:40，洗衣机进入漂洗程序，室友把洗衣液收进柜子。",
                evidence_id="V8D-E22",
                fact=_fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1360,
                    source_span="22:40，洗衣机进入漂洗程序",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q11",
                "short_window_end_exclusive",
                "23:30，洗衣设备仍在转动，室友把晾衣架撑开。",
                evidence_id="V8D-E22",
                fact=_fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1410,
                    source_span="23:30，洗衣设备仍在转动",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q12",
                "night_window_inside",
                "05:20，风筒持续响着，室友站在镜子前整理头发。",
                evidence_id="V8D-E23",
                fact=_fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    clock_minutes=320,
                    source_span="05:20，风筒持续响着",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q13",
                "night_window_end_exclusive",
                "06:00，吹风机已经停止运转，室友把插头拔掉了。",
                evidence_id="V8D-E23",
                fact=_fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    polarity=False,
                    clock_minutes=360,
                    source_span="06:00，吹风机已经停止运转",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q14",
                "weekday_cross_midnight_before",
                "周六23:45，室友在宿舍里接语音电话，耳机只戴了一边。",
                evidence_id="V8D-E24",
                fact=_fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=1425,
                    weekday=5,
                    source_span="周六23:45，室友在宿舍里接语音电话",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q15",
                "weekday_cross_midnight_after",
                "周日06:40，室友还在语音通话，窗帘已经拉开。",
                evidence_id="V8D-E24",
                fact=_fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=400,
                    weekday=6,
                    source_span="周日06:40，室友还在语音通话",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q16",
                "weekday_cross_midnight_end",
                "周日07:00，室友仍在宿舍里打电话，手里拿着书包。",
                evidence_id="V8D-E24",
                fact=_fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=420,
                    weekday=6,
                    source_span="周日07:00，室友仍在宿舍里打电话",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q17",
                "prospective_print_inside",
                "20:15，室友打算打印社团报名表，打印机已经连上电脑。",
                evidence_id="V8D-E25",
                fact=_fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1215,
                    status="prospective",
                    source_span="20:15，室友打算打印社团报名表",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q18",
                "completed_print_conflict",
                "21:30，室友用打印机打完了社团报名表，正把纸叠好。",
                evidence_id="V8D-E25",
                fact=_fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1290,
                    status="completed",
                    source_span="21:30，室友用打印机打完了社团报名表",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q19",
                "door_cross_midnight_inside",
                "22:30，阳台门敞开着，室友把洗净的鞋放到架子上。",
                evidence_id="V8D-E26",
                fact=_fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1350,
                    source_span="22:30，阳台门敞开着",
                ),
                expected="SUPPORTED",
            ),
            _case(
                "V12D-Q20",
                "door_cross_midnight_end",
                "08:00，推拉门还开着，室友把晾衣杆收回阳台。",
                evidence_id="V8D-E26",
                fact=_fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=480,
                    source_span="08:00，推拉门还开着",
                ),
                expected="CONTRADICTED",
            ),
            _case(
                "V12D-Q21",
                "missing_timezone",
                "23:35，主灯亮着，室友把耳机放进收纳盒。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1415,
                    source_span="23:35，主灯亮着",
                ),
                expected="INSUFFICIENT",
                timezone=None,
            ),
            _case(
                "V12D-Q22",
                "missing_clock",
                "顶灯亮着，室友在整理床铺。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=None,
                    source_span="顶灯亮着",
                ),
                expected="INSUFFICIENT",
            ),
            _case(
                "V12D-Q23",
                "scope_not_bound",
                "22:40，房间里的一盏灯亮着，室友在找充电器。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1360,
                    source_span="22:40，房间里的一盏灯亮着",
                ),
                expected="INSUFFICIENT",
            ),
            _case(
                "V12D-Q24",
                "separate_scope_and_condition_spans",
                "23:50，台灯开着，但主灯没有关。",
                evidence_id="V8D-E19",
                fact=_fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1430,
                    source_span="23:50，台灯开着，但主灯没有关",
                ),
                expected="SUPPORTED",
            ),
        ]
    )
    return cases


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V12D-P01",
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
            "id": "V12D-P02",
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
        "version": "model-extraction-dev-v12",
        "purpose": "model_extraction_resilience_development_v12",
        "synthetic_only": True,
        "description": (
            "v12 live-development fixture for exact template-core extraction, "
            "safe per-case degradation, and explicit evidence time windows."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v12 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
