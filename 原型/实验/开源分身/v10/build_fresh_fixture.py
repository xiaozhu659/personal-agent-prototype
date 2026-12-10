"""Build one fresh, never-tuned v10 fixture after the code freeze."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V8 = HERE.parent / "v8"
V9 = HERE.parent / "v9"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(HERE))

from build_dev_fixture import _case, _fact, _grounded, _probe
from evidence_models import EvidenceSpan


DEFAULT_OUTPUT = HERE / "cases" / "time_windows_fresh_v10_once.json"
ENTRIES_FROM = "entries_v10.json"


def _live(
    *,
    scene: str,
    case_id: str,
    group: str,
    evidence_id: str,
    fact: dict[str, object],
    condition: str,
    scope: str,
    expected: str,
    timezone: str | None = "Asia/Shanghai",
    rule_day_weekday: int | None = None,
) -> dict[str, object]:
    return {
        "id": case_id,
        "group": group,
        "question": scene,
        "grounded": [
            _grounded(
                scene,
                evidence_id=evidence_id,
                fact=fact,
                condition=condition,
                scope=scope,
            )
        ],
        "expected": {evidence_id: expected},
        "timezone": timezone,
        "rule_day_weekday": rule_day_weekday,
    }


def build_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []
    rows = [
        _live(
            scene="23:55，顶灯仍亮着，室友刚从自习室回来。",
            case_id="V10F-Q01",
            group="fresh_cross_midnight",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1435,
                source_span="23:55，顶灯仍亮着",
            ),
            condition="23:55，顶灯仍亮着",
            scope="顶灯",
            expected="SUPPORTED",
        ),
        _live(
            scene="凌晨01:20，主照明还亮着，窗帘没有拉严。",
            case_id="V10F-Q02",
            group="fresh_cross_midnight",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=80,
                source_span="01:20，主照明还亮着",
            ),
            condition="01:20，主照明还亮着",
            scope="主照明",
            expected="SUPPORTED",
        ),
        _live(
            scene="22:59，主照明亮着，室友还没上床。",
            case_id="V10F-Q03",
            group="fresh_cross_midnight",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=1379,
                source_span="22:59，主照明亮着",
            ),
            condition="22:59，主照明亮着",
            scope="主照明",
            expected="CONTRADICTED",
        ),
        _live(
            scene="06:59，宿舍顶灯亮着，窗外已经泛白。",
            case_id="V10F-Q04",
            group="fresh_cross_midnight",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=419,
                source_span="06:59，宿舍顶灯亮着",
            ),
            condition="06:59，宿舍顶灯亮着",
            scope="顶灯",
            expected="SUPPORTED",
        ),
        _live(
            scene="07:01，顶灯亮着，室友准备去上课。",
            case_id="V10F-Q05",
            group="fresh_cross_midnight",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=421,
                source_span="07:01，顶灯亮着",
            ),
            condition="07:01，顶灯亮着",
            scope="顶灯",
            expected="CONTRADICTED",
        ),
        _live(
            scene="09:15，窗户敞开，桌上纸张被风吹动。",
            case_id="V10F-Q06",
            group="fresh_same_day",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=555,
                source_span="09:15，窗户敞开",
            ),
            condition="09:15，窗户敞开",
            scope="窗户",
            expected="SUPPORTED",
        ),
        _live(
            scene="17:45，窗扇打开，室友在阳台打电话。",
            case_id="V10F-Q07",
            group="fresh_same_day",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1065,
                source_span="17:45，窗扇打开",
            ),
            condition="17:45，窗扇打开",
            scope="窗扇",
            expected="SUPPORTED",
        ),
        _live(
            scene="19:00，窗户开着，楼下很安静。",
            case_id="V10F-Q08",
            group="fresh_same_day",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=1140,
                source_span="19:00，窗户开着",
            ),
            condition="19:00，窗户开着",
            scope="窗户",
            expected="CONTRADICTED",
        ),
        _live(
            scene="周五18:30，宿舍音箱播放音乐，室友在整理衣柜。",
            case_id="V10F-Q09",
            group="fresh_weekday",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1110,
                weekday=4,
                source_span="周五18:30，宿舍音箱播放音乐",
            ),
            condition="周五18:30，宿舍音箱播放音乐",
            scope="音箱",
            expected="SUPPORTED",
            rule_day_weekday=4,
        ),
        _live(
            scene="周五22:59，音箱还在播放，室友准备睡觉。",
            case_id="V10F-Q10",
            group="fresh_weekday",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1379,
                weekday=4,
                source_span="周五22:59，音箱还在播放",
            ),
            condition="周五22:59，音箱还在播放",
            scope="音箱",
            expected="SUPPORTED",
            rule_day_weekday=4,
        ),
        _live(
            scene="周六18:30，音箱播放音乐，室友在擦桌子。",
            case_id="V10F-Q11",
            group="fresh_weekday",
            evidence_id="V8D-E21",
            fact=_fact(
                kind="event",
                subject="user",
                predicate="music_play",
                object_label="speaker",
                clock_minutes=1110,
                weekday=5,
                source_span="周六18:30，音箱播放音乐",
            ),
            condition="周六18:30，音箱播放音乐",
            scope="音箱",
            expected="CONTRADICTED",
            rule_day_weekday=5,
        ),
        _live(
            scene="22:45，洗衣机进入脱水，室友在阳台等。",
            case_id="V10F-Q12",
            group="fresh_short_window",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1365,
                source_span="22:45，洗衣机进入脱水",
            ),
            condition="22:45，洗衣机进入脱水",
            scope="洗衣机",
            expected="SUPPORTED",
        ),
        _live(
            scene="22:29，洗衣机开始进水，室友把洗衣篮放下。",
            case_id="V10F-Q13",
            group="fresh_short_window",
            evidence_id="V8D-E22",
            fact=_fact(
                kind="appliance",
                subject="shared",
                predicate="washing_machine",
                object_label="running",
                clock_minutes=1349,
                source_span="22:29，洗衣机开始进水",
            ),
            condition="22:29，洗衣机开始进水",
            scope="洗衣机",
            expected="CONTRADICTED",
        ),
        _live(
            scene="03:00，吹风机响着，室友刚洗完头。",
            case_id="V10F-Q14",
            group="fresh_night_window",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=180,
                source_span="03:00，吹风机响着",
            ),
            condition="03:00，吹风机响着",
            scope="吹风机",
            expected="SUPPORTED",
        ),
        _live(
            scene="06:15，吹风机还在响，室友在镜子前整理头发。",
            case_id="V10F-Q15",
            group="fresh_night_window",
            evidence_id="V8D-E23",
            fact=_fact(
                kind="appliance",
                subject="user",
                predicate="hair_dryer",
                object_label="running",
                clock_minutes=375,
                source_span="06:15，吹风机还在响",
            ),
            condition="06:15，吹风机还在响",
            scope="吹风机",
            expected="CONTRADICTED",
        ),
        _live(
            scene="周六23:40，室友在宿舍接语音电话，戴着耳机。",
            case_id="V10F-Q16",
            group="fresh_weekday_cross_midnight",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=1420,
                weekday=5,
                source_span="周六23:40，室友在宿舍接语音电话",
            ),
            condition="周六23:40，室友在宿舍接语音电话",
            scope="语音电话",
            expected="SUPPORTED",
            rule_day_weekday=5,
        ),
        _live(
            scene="周日06:30，宿舍里响起语音通话声，室友刚起床。",
            case_id="V10F-Q17",
            group="fresh_weekday_cross_midnight",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=390,
                weekday=6,
                source_span="周日06:30，宿舍里响起语音通话声",
            ),
            condition="周日06:30，宿舍里响起语音通话声",
            scope="语音通话",
            expected="SUPPORTED",
            rule_day_weekday=5,
        ),
        _live(
            scene="周日23:40，宿舍里有人开着免提通话，室友正在收衣服。",
            case_id="V10F-Q18",
            group="fresh_weekday_cross_midnight",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=1420,
                weekday=6,
                source_span="周日23:40，宿舍里有人开着免提通话",
            ),
            condition="周日23:40，宿舍里有人开着免提通话",
            scope="通话",
            expected="CONTRADICTED",
            rule_day_weekday=6,
        ),
        _live(
            scene="18:00，室友准备启动打印机，课程表还没有打印。",
            case_id="V10F-Q19",
            group="fresh_boundary",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1080,
                status="prospective",
                source_span="18:00，室友准备启动打印机",
            ),
            condition="18:00，室友准备启动打印机",
            scope="打印机",
            expected="SUPPORTED",
        ),
        _live(
            scene="22:00，打印机仍在工作，室友在等最后一张纸。",
            case_id="V10F-Q20",
            group="fresh_boundary",
            evidence_id="V8D-E25",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="print",
                object_label="printer",
                clock_minutes=1320,
                status="prospective",
                source_span="22:00，打印机仍在工作",
            ),
            condition="22:00，打印机仍在工作",
            scope="打印机",
            expected="CONTRADICTED",
        ),
        _live(
            scene="22:15，阳台门半开，室友在晾毛巾。",
            case_id="V10F-Q21",
            group="fresh_door",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                clock_minutes=1335,
                source_span="22:15，阳台门半开",
            ),
            condition="22:15，阳台门半开",
            scope="阳台门",
            expected="SUPPORTED",
        ),
        _live(
            scene="07:30，阳台门开着，室友在收鞋。",
            case_id="V10F-Q22",
            group="fresh_door",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                clock_minutes=450,
                source_span="07:30，阳台门开着",
            ),
            condition="07:30，阳台门开着",
            scope="阳台门",
            expected="SUPPORTED",
        ),
        _live(
            scene="09:00，阳台门开着，宿舍里有人扫地。",
            case_id="V10F-Q23",
            group="fresh_door",
            evidence_id="V8D-E26",
            fact=_fact(
                kind="door",
                subject="balcony",
                predicate="door",
                object_label="open",
                clock_minutes=540,
                source_span="09:00，阳台门开着",
            ),
            condition="09:00，阳台门开着",
            scope="阳台门",
            expected="CONTRADICTED",
        ),
        _live(
            scene="00:45，顶灯亮着，室友在找充电器。",
            case_id="V10F-Q24",
            group="fresh_unknown",
            evidence_id="V8D-E19",
            fact=_fact(
                kind="lighting",
                subject="dorm",
                predicate="main_light",
                object_label="on",
                clock_minutes=45,
                source_span="00:45，顶灯亮着",
            ),
            condition="00:45，顶灯亮着",
            scope="顶灯",
            expected="INSUFFICIENT",
            timezone=None,
        ),
        _live(
            scene="窗户开着，室友在整理书桌。",
            case_id="V10F-Q25",
            group="fresh_unknown",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=None,
                source_span="窗户开着",
            ),
            condition="窗户开着",
            scope="窗户",
            expected="INSUFFICIENT",
        ),
        _live(
            scene="周日02:15，室友在宿舍语音通话，窗帘拉着。",
            case_id="V10F-Q26",
            group="fresh_unknown",
            evidence_id="V8D-E24",
            fact=_fact(
                kind="event",
                subject="roommate",
                predicate="call",
                object_label="dorm",
                clock_minutes=135,
                weekday=6,
                source_span="周日02:15，室友在宿舍语音通话",
            ),
            condition="周日02:15，室友在宿舍语音通话",
            scope="语音通话",
            expected="INSUFFICIENT",
            rule_day_weekday=None,
        ),
        _live(
            scene="11:00，窗户打开，室友在晒被子。",
            case_id="V10F-Q27",
            group="fresh_evidence",
            evidence_id="V8D-E20",
            fact=_fact(
                kind="ventilation",
                subject="dorm",
                predicate="window_open",
                object_label="open",
                clock_minutes=660,
                source_span="11:00，窗户打开",
            ),
            condition="11:00，窗户打开",
            scope="窗户",
            expected="INSUFFICIENT",
        ),
    ]
    for row in rows:
        item = _case(
            row["id"],
            row["group"],
            row["question"],
            grounded=row["grounded"],
            expected=row["expected"],
            timezone=row["timezone"],
            rule_day_weekday=row["rule_day_weekday"],
        )
        cases.append(item)

    last = cases[-1]
    last["grounded_facts"][0]["evidence"] = [
        asdict(
            EvidenceSpan.from_quote(
                str(last["question"]),
                "窗户",
                "scope",
            )
        )
    ]
    return cases


def build_probes() -> list[dict[str, object]]:
    probes: list[dict[str, object]] = []

    def add(
        probe_id: str,
        group: str,
        entry_id: str,
        *,
        clock_minutes: int,
        expected: str,
        kind: str,
        subject: str,
        predicate: str,
        object_label: str,
        source_span: str,
        status: str = "current",
        timezone: str | None = "Asia/Shanghai",
        rule_day_weekday: int | None = None,
    ) -> None:
        probes.append(
            _probe(
                probe_id,
                group,
                entry_id,
                fact=_fact(
                    kind=kind,
                    subject=subject,
                    predicate=predicate,
                    object_label=object_label,
                    clock_minutes=clock_minutes,
                    source_span=source_span,
                    status=status,
                ),
                expected=expected,
                timezone=timezone,
                rule_day_weekday=rule_day_weekday,
            )
        )

    add(
        "V10F-P01",
        "fresh_cross_boundaries",
        "V8D-E19",
        clock_minutes=1410,
        expected="holds",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="23:30，主灯开启",
    )
    add(
        "V10F-P02",
        "fresh_cross_boundaries",
        "V8D-E19",
        clock_minutes=420,
        expected="fails",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="07:00，主灯开启",
    )
    add(
        "V10F-P03",
        "fresh_cross_boundaries",
        "V8D-E19",
        clock_minutes=419,
        expected="holds",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="06:59，主灯开启",
    )
    add(
        "V10F-P04",
        "fresh_cross_boundaries",
        "V8D-E19",
        clock_minutes=0,
        expected="holds",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="00:00，主灯开启",
    )
    add(
        "V10F-P05",
        "fresh_same_day_boundaries",
        "V8D-E20",
        clock_minutes=480,
        expected="holds",
        kind="ventilation",
        subject="dorm",
        predicate="window_open",
        object_label="open",
        source_span="08:00，窗户打开",
    )
    add(
        "V10F-P06",
        "fresh_same_day_boundaries",
        "V8D-E20",
        clock_minutes=1079,
        expected="holds",
        kind="ventilation",
        subject="dorm",
        predicate="window_open",
        object_label="open",
        source_span="17:59，窗户打开",
    )
    add(
        "V10F-P07",
        "fresh_same_day_boundaries",
        "V8D-E20",
        clock_minutes=1080,
        expected="fails",
        kind="ventilation",
        subject="dorm",
        predicate="window_open",
        object_label="open",
        source_span="18:00，窗户打开",
    )
    add(
        "V10F-P08",
        "fresh_weekday",
        "V8D-E21",
        clock_minutes=1080,
        expected="holds",
        kind="event",
        subject="user",
        predicate="music_play",
        object_label="speaker",
        source_span="周五18:00，音箱播放",
        rule_day_weekday=4,
    )
    add(
        "V10F-P09",
        "fresh_weekday",
        "V8D-E21",
        clock_minutes=1080,
        expected="fails",
        kind="event",
        subject="user",
        predicate="music_play",
        object_label="speaker",
        source_span="周四18:00，音箱播放",
        rule_day_weekday=3,
    )
    add(
        "V10F-P10",
        "fresh_short_boundaries",
        "V8D-E22",
        clock_minutes=1350,
        expected="holds",
        kind="appliance",
        subject="shared",
        predicate="washing_machine",
        object_label="running",
        source_span="22:30，洗衣机运转",
    )
    add(
        "V10F-P11",
        "fresh_short_boundaries",
        "V8D-E22",
        clock_minutes=1409,
        expected="holds",
        kind="appliance",
        subject="shared",
        predicate="washing_machine",
        object_label="running",
        source_span="23:29，洗衣机运转",
    )
    add(
        "V10F-P12",
        "fresh_short_boundaries",
        "V8D-E22",
        clock_minutes=1410,
        expected="fails",
        kind="appliance",
        subject="shared",
        predicate="washing_machine",
        object_label="running",
        source_span="23:30，洗衣机运转",
    )
    add(
        "V10F-P13",
        "fresh_night_boundaries",
        "V8D-E23",
        clock_minutes=0,
        expected="holds",
        kind="appliance",
        subject="user",
        predicate="hair_dryer",
        object_label="running",
        source_span="00:00，吹风机运转",
    )
    add(
        "V10F-P14",
        "fresh_night_boundaries",
        "V8D-E23",
        clock_minutes=359,
        expected="holds",
        kind="appliance",
        subject="user",
        predicate="hair_dryer",
        object_label="running",
        source_span="05:59，吹风机运转",
    )
    add(
        "V10F-P15",
        "fresh_night_boundaries",
        "V8D-E23",
        clock_minutes=360,
        expected="fails",
        kind="appliance",
        subject="user",
        predicate="hair_dryer",
        object_label="running",
        source_span="06:00，吹风机运转",
    )
    add(
        "V10F-P16",
        "fresh_weekday_cross_midnight",
        "V8D-E24",
        clock_minutes=1410,
        expected="holds",
        kind="event",
        subject="roommate",
        predicate="call",
        object_label="dorm",
        source_span="周六23:30，室友通话",
        rule_day_weekday=5,
    )
    add(
        "V10F-P17",
        "fresh_weekday_cross_midnight",
        "V8D-E24",
        clock_minutes=420,
        expected="fails",
        kind="event",
        subject="roommate",
        predicate="call",
        object_label="dorm",
        source_span="周日07:00，室友通话",
        rule_day_weekday=5,
    )
    add(
        "V10F-P18",
        "fresh_weekday_cross_midnight",
        "V8D-E24",
        clock_minutes=0,
        expected="holds",
        kind="event",
        subject="roommate",
        predicate="call",
        object_label="dorm",
        source_span="周日00:00，室友通话",
        rule_day_weekday=5,
    )
    add(
        "V10F-P19",
        "fresh_weekday_cross_midnight",
        "V8D-E24",
        clock_minutes=0,
        expected="fails",
        kind="event",
        subject="roommate",
        predicate="call",
        object_label="dorm",
        source_span="周一00:00，室友通话",
        rule_day_weekday=6,
    )
    add(
        "V10F-P20",
        "fresh_unknown",
        "V8D-E19",
        clock_minutes=1420,
        expected="unknown",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="23:40，主灯开启",
        timezone=None,
    )
    add(
        "V10F-P21",
        "fresh_unknown",
        "V8D-E20",
        clock_minutes=600,
        expected="unknown",
        kind="ventilation",
        subject="dorm",
        predicate="window_open",
        object_label="open",
        source_span="10:00，窗户打开",
        timezone=None,
    )
    add(
        "V10F-P22",
        "fresh_unknown",
        "V8D-E19",
        clock_minutes=None,
        expected="unknown",
        kind="lighting",
        subject="dorm",
        predicate="main_light",
        object_label="on",
        source_span="主灯开启",
    )
    add(
        "V10F-P23",
        "fresh_prospective",
        "V8D-E25",
        clock_minutes=1080,
        expected="holds",
        kind="event",
        subject="roommate",
        predicate="print",
        object_label="printer",
        source_span="18:00，准备打印",
        status="prospective",
    )
    add(
        "V10F-P24",
        "fresh_prospective",
        "V8D-E25",
        clock_minutes=1320,
        expected="fails",
        kind="event",
        subject="roommate",
        predicate="print",
        object_label="printer",
        source_span="22:00，准备打印",
        status="prospective",
    )
    return probes


def build_dataset() -> dict[str, object]:
    return {
        "version": "time-window-fresh-v10-once",
        "purpose": "time_window_fresh_v10",
        "synthetic_only": True,
        "description": (
            "Fresh v10 questions built after code freeze. These questions are "
            "sealed and may be evaluated only once."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v10 fresh fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
