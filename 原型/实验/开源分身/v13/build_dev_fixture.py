"""Build the v13 negation-semantics development fixture."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "cases" / "model_extraction_dev_v13.json"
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
            "V13D-Q01",
            "current_positive_state",
            "23:40，宿舍顶灯亮着，室友坐在床边整理耳机线。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1420,
                    source_span="23:40，宿舍顶灯亮着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q02",
            "current_negative_relation",
            "23:40，宿舍顶灯已经关了，室友坐在床边整理耳机线。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1420,
                    polarity=False,
                    source_span="23:40，宿舍顶灯已经关了",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q03",
            "specific_object_not_broad",
            "23:40，书桌小灯亮着，顶灯没有写是否开启。",
            evidence_id="V8D-E19",
            facts=[],
            expected="INSUFFICIENT",
        ),
        _case(
            "V13D-Q04",
            "main_light_inside_after_midnight",
            "01:20，主照明依然亮着，室友把充电线绕成一圈。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=80,
                    source_span="01:20，主照明依然亮着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q05",
            "main_light_end_boundary",
            "07:00，顶灯还亮着，室友拿起洗面奶。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=420,
                    source_span="07:00，顶灯还亮着",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q06",
            "negative_opposite_means_on",
            "23:50，顶灯没有熄灭，室友把水杯放回书桌。",
            evidence_id="V8D-E19",
            facts=[
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1430,
                    source_span="23:50，顶灯没有熄灭",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q07",
            "window_positive_inside",
            "09:10，窗扇打开着，室友把湿毛巾搭到架子上。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=550,
                    source_span="09:10，窗扇打开着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q08",
            "window_explicit_negative",
            "09:10，窗扇没有打开，室友把湿毛巾搭到架子上。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=550,
                    polarity=False,
                    source_span="09:10，窗扇没有打开",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q09",
            "window_clock_missing",
            "上午，窗户开着，室友在晾晒抹布。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=None,
                    source_span="上午，窗户开着",
                )
            ],
            expected="INSUFFICIENT",
        ),
        _case(
            "V13D-Q10",
            "curtain_not_window",
            "10:05，窗帘拉开，窗扇是否开启没有说明。",
            evidence_id="V8D-E20",
            facts=[],
            expected="INSUFFICIENT",
        ),
        _case(
            "V13D-Q11",
            "window_start_boundary",
            "08:00，窗扇打开，室友把昨晚晾干的杯子收进柜子。",
            evidence_id="V8D-E20",
            facts=[
                _fact(
                    kind="ventilation",
                    subject="dorm",
                    predicate="window_open",
                    object_label="open",
                    clock_minutes=480,
                    source_span="08:00，窗扇打开",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q12",
            "music_positive_weekday",
            "周五19:15，音箱正在播放歌曲，室友在叠外套。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1155,
                    weekday=4,
                    source_span="周五19:15，音箱正在播放歌曲",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q13",
            "music_current_negative",
            "周五19:15，音箱没有播放歌曲，室友在叠外套。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1155,
                    weekday=4,
                    polarity=False,
                    source_span="周五19:15，音箱没有播放歌曲",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q14",
            "music_wrong_weekday",
            "周六19:15，音箱播放歌曲，室友在叠外套。",
            evidence_id="V8D-E21",
            facts=[
                _fact(
                    kind="event",
                    subject="user",
                    predicate="music_play",
                    object_label="speaker",
                    clock_minutes=1155,
                    weekday=5,
                    source_span="周六19:15，音箱播放歌曲",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q15",
            "washing_positive_inside",
            "22:45，洗衣机正在漂洗，室友把洗衣袋扎紧。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1365,
                    source_span="22:45，洗衣机正在漂洗",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q16",
            "washing_current_negative",
            "22:45，洗衣机没有运转，室友把洗衣袋扎紧。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1365,
                    polarity=False,
                    source_span="22:45，洗衣机没有运转",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q17",
            "completed_action_not_current_state",
            "22:55，洗衣机刚刚结束漂洗，室友打开盖子。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1375,
                    polarity=False,
                    source_span="22:55，洗衣机刚刚结束漂洗",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q18",
            "washing_end_boundary",
            "23:30，洗衣机仍在漂洗，室友站在旁边等。",
            evidence_id="V8D-E22",
            facts=[
                _fact(
                    kind="appliance",
                    subject="shared",
                    predicate="washing_machine",
                    object_label="running",
                    clock_minutes=1410,
                    source_span="23:30，洗衣机仍在漂洗",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q19",
            "hair_dryer_positive_inside",
            "02:10，风筒运转着，室友把护发素放到洗手台。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    clock_minutes=130,
                    source_span="02:10，风筒运转着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q20",
            "hair_dryer_current_negative",
            "02:10，风筒没有运转，室友把护发素放到洗手台。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    clock_minutes=130,
                    polarity=False,
                    source_span="02:10，风筒没有运转",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q21",
            "hair_dryer_end_boundary",
            "06:00，风筒还在响，室友关掉镜前灯。",
            evidence_id="V8D-E23",
            facts=[
                _fact(
                    kind="appliance",
                    subject="user",
                    predicate="hair_dryer",
                    object_label="running",
                    clock_minutes=360,
                    source_span="06:00，风筒还在响",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q22",
            "call_positive_cross_midnight",
            "周六23:50，室友在宿舍里通话，耳机线垂在肩侧。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=1430,
                    weekday=5,
                    source_span="周六23:50，室友在宿舍里通话",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q23",
            "call_current_negative",
            "周日01:00，室友没有通话，耳机放在枕边。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=60,
                    weekday=6,
                    polarity=False,
                    source_span="周日01:00，室友没有通话",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q24",
            "call_after_cross_midnight_boundary",
            "周日07:00，室友还在通话，书包已经背好。",
            evidence_id="V8D-E24",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="call",
                    object_label="dorm",
                    clock_minutes=420,
                    weekday=6,
                    source_span="周日07:00，室友还在通话",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q25",
            "prospective_positive",
            "19:20，室友准备打印课程材料，打印机已经开机。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1160,
                    status="prospective",
                    source_span="19:20，室友准备打印课程材料",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q26",
            "prospective_negative",
            "19:20，室友说今晚不打印课程材料，打印机仍然开着。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1160,
                    status="prospective",
                    polarity=False,
                    source_span="19:20，室友说今晚不打印课程材料",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q27",
            "completed_positive",
            "19:35，室友用打印机打完了课程材料，正在整理纸张。",
            evidence_id="V8D-E25",
            facts=[
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1175,
                    status="completed",
                    source_span="19:35，室友用打印机打完了课程材料",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q28",
            "door_positive_inside",
            "23:20，阳台门敞开着，室友把拖鞋摆到门边。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1400,
                    source_span="23:20，阳台门敞开着",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q29",
            "door_negative_opposite",
            "23:20，阳台门没有合上，室友把拖鞋摆到门边。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1400,
                    source_span="23:20，阳台门没有合上",
                )
            ],
            expected="SUPPORTED",
        ),
        _case(
            "V13D-Q30",
            "door_closed_inside",
            "23:20，阳台门关着，室友把拖鞋摆到门边。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1400,
                    polarity=False,
                    source_span="23:20，阳台门关着",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q31",
            "door_before_window",
            "21:50，推拉门开着，室友整理阳台上的衣架。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1310,
                    source_span="21:50，推拉门开着",
                )
            ],
            expected="CONTRADICTED",
        ),
        _case(
            "V13D-Q32",
            "door_missing_timezone",
            "23:35，阳台门没有关上，室友在收晾衣夹。",
            evidence_id="V8D-E26",
            facts=[
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1415,
                    source_span="23:35，阳台门没有关上",
                )
            ],
            expected="INSUFFICIENT",
            timezone=None,
        ),
    ]


def build_probes() -> list[dict[str, object]]:
    return [
        {
            "id": "V13D-P01",
            "group": "negation_status_orthogonality",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="main_light",
                    object_label="on",
                    clock_minutes=1415,
                    polarity=False,
                    source_span="23:35，主灯没有开启",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13D-P02",
            "group": "negation_status_orthogonality",
            "entry_id": "V8D-E26",
            "facts": [
                _fact(
                    kind="door",
                    subject="balcony",
                    predicate="door",
                    object_label="open",
                    clock_minutes=1415,
                    source_span="23:35，阳台门没有合拢",
                )
            ],
            "expected": "holds",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13D-P03",
            "group": "temporal_mode_not_truth",
            "entry_id": "V8D-E25",
            "facts": [
                _fact(
                    kind="event",
                    subject="roommate",
                    predicate="print",
                    object_label="printer",
                    clock_minutes=1200,
                    status="prospective",
                    polarity=False,
                    source_span="20:00，室友不打算打印",
                )
            ],
            "expected": "fails",
            "timezone": "Asia/Shanghai",
        },
        {
            "id": "V13D-P04",
            "group": "incomplete_relation",
            "entry_id": "V8D-E19",
            "facts": [
                _fact(
                    kind="lighting",
                    subject="dorm",
                    predicate="desk_light",
                    object_label="on",
                    clock_minutes=1415,
                    source_span="23:35，书桌灯开着",
                )
            ],
            "expected": "unknown",
            "timezone": "Asia/Shanghai",
        },
    ]


def build_dataset() -> dict[str, object]:
    return {
        "version": "model-extraction-dev-v13",
        "purpose": "model_extraction_negation_semantics_development_v13",
        "synthetic_only": True,
        "description": (
            "v13 development fixture for orthogonal polarity and temporal "
            "status, explicit state complements, temporal completion, scope "
            "restraint, preserved audit prompting, and source grounding."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v13 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
