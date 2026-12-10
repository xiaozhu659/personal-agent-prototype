"""Build the sealed-once v13 fresh fixture after the code freeze."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_fresh_v13_once.json"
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
            "V13F-Q01",
            "main_light_start_inclusive",
            "23:30，宿舍顶灯还没关，室友压低声量翻看明天要用的资料。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:30，宿舍顶灯还没关",
                    clock_minutes=1410,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q02",
            "main_light_inside_after_midnight",
            "凌晨02:40，主照明持续亮着，室友在桌边给手机充电。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="凌晨02:40，主照明持续亮着",
                    clock_minutes=160,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q03",
            "main_light_end_exclusive",
            "07:00，大灯照亮房间，室友拉开窗帘。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="07:00，大灯照亮房间",
                    clock_minutes=420,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q04",
            "main_light_before_start",
            "23:29，顶灯已经打开，室友把洗漱包放到椅子上。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:29，顶灯已经打开",
                    clock_minutes=1409,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q05",
            "window_start_inclusive",
            "08:00，窗扇尚未合拢，室友把雨伞撑开晾在门口。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="08:00，窗扇尚未合拢",
                    clock_minutes=480,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q06",
            "window_inside",
            "13:45，窗户一直开着，室友给桌边的小盆栽补水。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="13:45，窗户一直开着",
                    clock_minutes=825,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q07",
            "window_end_exclusive",
            "18:00，窗户仍未关闭，室友从阳台收下袜子。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    source_span="18:00，窗户仍未关闭",
                    clock_minutes=1080,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q08",
            "curtain_not_window",
            "10:10，窗帘拉开，窗扇状态没说，室友擦干洗手台边缘。",
            evidence_id="V8D-E20",
            facts=[],
            expected="INSUFFICIENT",
        ),
        _case(
            "V13F-Q09",
            "music_start_inclusive",
            "周五18:00，音箱开始播放歌曲，室友把椅子转向书桌。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五18:00，音箱开始播放歌曲",
                    clock_minutes=1080,
                    weekday=4,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q10",
            "music_current_negative",
            "周五20:15，扬声器没有播放声音，室友戴着耳机查单词。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五20:15，扬声器没有播放声音",
                    clock_minutes=1215,
                    weekday=4,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q11",
            "music_end_exclusive",
            "周五23:00，音响没有关，室友准备收起桌上的水杯。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周五23:00，音响没有关",
                    clock_minutes=1380,
                    weekday=4,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q12",
            "music_weekday_mismatch",
            "周六18:30，音箱播放相声，室友擦桌角。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    source_span="周六18:30，音箱播放相声",
                    clock_minutes=1110,
                    weekday=5,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q13",
            "washer_start_inclusive",
            "22:30，洗衣机刚开始注水转动，室友把洗衣篮推到门后。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="22:30，洗衣机刚开始注水转动",
                    clock_minutes=1350,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q14",
            "washer_inside",
            "23:29，洗衣设备还在工作，室友把柔顺剂放回柜子。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="23:29，洗衣设备还在工作",
                    clock_minutes=1409,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q15",
            "washer_end_exclusive",
            "23:30，洗衣机已经停下，室友掀开盖子晾一会儿。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="23:30，洗衣机已经停下",
                    clock_minutes=1410,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q16",
            "washer_current_negative",
            "22:45，洗衣设备没有转动，室友把衣服留在篮子里。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    source_span="22:45，洗衣设备没有转动",
                    clock_minutes=1365,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q17",
            "dryer_start_inclusive",
            "00:00，吹风机开始出风，室友站在镜子前分区吹头发。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="00:00，吹风机开始出风",
                    clock_minutes=0,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q18",
            "dryer_inside",
            "05:59，风筒仍在工作，室友把梳子放在洗手台边。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="05:59，风筒仍在工作",
                    clock_minutes=359,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q19",
            "dryer_end_exclusive",
            "06:00，吹风机结束运行，室友把插头收进盒里。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="06:00，吹风机结束运行",
                    clock_minutes=360,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q20",
            "dryer_current_negative",
            "03:15，风筒没有启动，室友用毛巾擦头发。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    source_span="03:15，风筒没有启动",
                    clock_minutes=195,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q21",
            "call_start_inclusive",
            "周六23:30，室友接通语音电话，充电线搭在桌边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周六23:30，室友接通语音电话",
                    clock_minutes=1410,
                    weekday=5,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q22",
            "call_after_midnight",
            "周日06:59，室友还在通话，宿舍里只亮着屏幕光。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日06:59，室友还在通话",
                    clock_minutes=419,
                    weekday=6,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q23",
            "call_end_exclusive_completed",
            "周日07:00，室友已经挂断电话，把耳机放回盒子。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日07:00，室友已经挂断电话",
                    clock_minutes=420,
                    weekday=6,
                    status="completed",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q24",
            "call_current_negative",
            "周日02:20，室友没有在通话，耳机搁在枕边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    source_span="周日02:20，室友没有在通话",
                    clock_minutes=140,
                    weekday=6,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q25",
            "printer_start_inclusive",
            "18:00，室友准备用打印机打印报名表，电脑上的文件已经打开。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="18:00，室友准备用打印机打印报名表",
                    clock_minutes=1080,
                    status="prospective",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q26",
            "printer_missing_timezone",
            "19:40，室友打算用打印机打印一页材料，书桌上摆着U盘。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="19:40，室友打算用打印机打印一页材料",
                    clock_minutes=1180,
                    status="prospective",
                )
            ],
            expected="INSUFFICIENT",
            timezone=None,
        ),
        _case(
            "V13F-Q27",
            "printer_prospective_negative",
            "20:30，室友计划不再打印材料，打印机没有启动。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="20:30，室友计划不再打印材料",
                    clock_minutes=1230,
                    status="prospective",
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q28",
            "printer_end_exclusive",
            "22:00，室友准备打印明天用的表格，打印纸已经装好。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="22:00，室友准备打印明天用的表格",
                    clock_minutes=1320,
                    status="prospective",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q29",
            "door_start_inclusive",
            "23:30，阳台门没有合拢，室友把水盆端回室内。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="23:30，阳台门没有合拢",
                    clock_minutes=1410,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q30",
            "door_inside_after_midnight",
            "凌晨04:15，推拉门敞开，室友在室内收拾行李。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="凌晨04:15，推拉门敞开",
                    clock_minutes=255,
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13F-Q31",
            "door_end_exclusive",
            "08:00，阳台门依然没有关上，室友背起书包。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="08:00，阳台门依然没有关上",
                    clock_minutes=480,
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13F-Q32",
            "door_current_negative",
            "23:20，推拉门紧闭，室友把拖鞋收进门边鞋架。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="23:20，推拉门紧闭",
                    clock_minutes=1400,
                    polarity=False,
                )
            ],
            expected="CONTRADICTED",
        ),
    ]


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V13F-P01",
            "group": "canonical_negative_relation",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    source_span="23:35，顶灯没亮",
                    clock_minutes=1415,
                    polarity=False,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13F-P02",
            "group": "canonical_positive_state",
            "entry_id": "V8D-E26",
            "facts": [
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    source_span="23:35，阳台门未关严",
                    clock_minutes=1415,
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13F-P03",
            "group": "prospective_negative",
            "entry_id": "V8D-E25",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    source_span="20:00，室友不准备打印",
                    clock_minutes=1200,
                    status="prospective",
                    polarity=False,
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13F-P04",
            "group": "incomplete_relation",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="desk_light",
                    object_label="on",
                    source_span="23:35，书桌灯亮着",
                    clock_minutes=1415,
                )
            ],
            "expected": "unknown",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-fresh-v13-once",
        "purpose": "model_extraction_fresh_v13_once",
        "synthetic_only": True,
        "description": (
            "Sealed-once v13 fresh fixture for canonical object preservation, "
            "orthogonal polarity and temporal status, source grounding, scope "
            "restraint, and explicit time-window boundaries."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v13 fresh fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
