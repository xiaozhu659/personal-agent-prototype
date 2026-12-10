"""Build the v14 state/event lifecycle development fixture."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_dev_v14.json"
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
            "V14D-Q01",
            "state_positive",
            "23:30，宿舍顶灯仍然亮着，室友正在整理桌面。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1410,
                    source_span="23:30，宿舍顶灯仍然亮着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q02",
            "state_negative",
            "23:35，宿舍顶灯已经熄灭，室友打开手机手电筒。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1415,
                    polarity=False,
                    source_span="23:35，宿舍顶灯已经熄灭",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q03",
            "state_complement",
            "23:48，主照明尚未关闭，室友把耳机放回桌上。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1428,
                    source_span="23:48，主照明尚未关闭",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q04",
            "state_opposite_negative",
            "23:52，主照明维持关闭，室友用屏幕光看书。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1432,
                    polarity=False,
                    source_span="23:52，主照明维持关闭",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q05",
            "state_end_boundary",
            "07:00，大灯还开着，室友拿起书包准备离开。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=420,
                    source_span="07:00，大灯还开着",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q06",
            "window_state_complement",
            "08:00，窗扇没有合拢，室友把雨伞放到门边。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=480,
                    source_span="08:00，窗扇没有合拢",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q07",
            "window_state_negative",
            "09:00，窗扇保持关闭，室友擦掉窗台上的水。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=540,
                    polarity=False,
                    source_span="09:00，窗扇保持关闭",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q08",
            "window_before_end",
            "17:59，窗户还没有关，室友把外套搭在椅背上。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=1079,
                    source_span="17:59，窗户还没有关",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q09",
            "window_end_boundary",
            "18:00，窗户依旧敞开，室友打开台灯。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=1080,
                    source_span="18:00，窗户依旧敞开",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q10",
            "window_missing_clock",
            "上午，窗扇没有关闭，室友在阳台晾毛巾。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=None,
                    source_span="上午，窗扇没有关闭",
                )
            ],
            expected="INSUFFICIENT",
        ),
        _case(
            "V14D-Q11",
            "event_current_positive",
            "周五19:10，音箱正在播放音乐，室友跟着节奏轻敲桌面。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1150,
                    weekday=4,
                    source_span="周五19:10，音箱正在播放音乐",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q12",
            "event_completed",
            "周五20:40，音乐播放已经结束，室友拔下音箱插头。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1240,
                    weekday=4,
                    status="completed",
                    source_span="周五20:40，音乐播放已经结束",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q13",
            "event_current_negative",
            "周五21:20，扬声器没有播放音乐，室友戴着耳机背单词。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1280,
                    weekday=4,
                    polarity=False,
                    source_span="周五21:20，扬声器没有播放音乐",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q14",
            "event_end_boundary",
            "周五23:30，音箱仍在放歌，室友把充电器收进抽屉。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1410,
                    weekday=4,
                    source_span="周五23:30，音箱仍在放歌",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q15",
            "appliance_current_positive",
            "22:30，洗衣设备刚启动并持续运转，室友把洗衣液放回架上。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1350,
                    source_span="22:30，洗衣设备刚启动并持续运转",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q16",
            "appliance_current_negative",
            "22:50，洗衣机已经停止转动，室友把袜子放回盆里。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1370,
                    polarity=False,
                    source_span="22:50，洗衣机已经停止转动",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q17",
            "appliance_completed_event",
            "23:10，洗衣设备刚刚完成最后一次转动，室友打开盖子。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1390,
                    status="completed",
                    source_span="23:10，洗衣设备刚刚完成最后一次转动",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q18",
            "appliance_end_boundary",
            "23:30，洗衣机还在工作，室友站在旁边等结束。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1410,
                    source_span="23:30，洗衣机还在工作",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q19",
            "call_current_positive",
            "周六23:45，室友正在通话，充电线垂在床边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=1425,
                    weekday=5,
                    source_span="周六23:45，室友正在通话",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V14D-Q20",
            "call_completed",
            "周日01:10，通话已经结束，室友摘下耳机。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=70,
                    weekday=6,
                    status="completed",
                    source_span="周日01:10，通话已经结束",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q21",
            "call_current_negative",
            "周日02:01，宿舍内并未进行通话，耳机搁在枕边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=121,
                    weekday=6,
                    polarity=False,
                    source_span="周日02:01，宿舍内并未进行通话",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q22",
            "call_end_boundary",
            "周日07:00，通话仍在继续，室友低声回应对方。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=420,
                    weekday=6,
                    source_span="周日07:00，通话仍在继续",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q23",
            "event_current_print_condition_status_mismatch",
            "18:30，室友正在打印课程材料，打印机指示灯亮着。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1110,
                    source_span="18:30，室友正在打印课程材料",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V14D-Q24",
            "event_completed_print",
            "21:30，室友用打印机刚刚打印完毕，正把材料装进文件袋。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1290,
                    status="completed",
                    source_span="21:30，室友用打印机刚刚打印完毕",
                )
            ],
            expected="CONTRADICTED",
        ),
    ]


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V14D-P01",
            "group": "state_complement",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1420,
                    source_span="23:40，主灯尚未关闭",
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14D-P02",
            "group": "completed_event_occurred",
            "entry_id": "V8D-E24",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=90,
                    weekday=6,
                    status="completed",
                    source_span="周日01:30，通话已经结束",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14D-P03",
            "group": "prospective_event_not_occurred",
            "entry_id": "V8D-E25",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1140,
                    status="prospective",
                    source_span="19:00，室友准备打印材料",
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V14D-P04",
            "group": "state_not_event",
            "entry_id": "V8D-E20",
            "facts": [
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=600,
                    polarity=False,
                    source_span="10:00，窗扇保持关闭",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-dev-v14",
        "purpose": "state_and_event_lifecycle_normalization_dev_v14",
        "synthetic_only": True,
        "description": (
            "v14 development fixture for independent state/event lifecycle "
            "normalization, explicit occurrence and activity flags, stronger "
            "model comparison, source grounding, and time-window boundaries."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v14 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
