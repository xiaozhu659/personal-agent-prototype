"""Compile the v10 development fixture with exact evidence offsets."""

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

from evidence_models import EvidenceSpan
from structured_models import ScenarioFact


DEFAULT_OUTPUT = HERE / "cases" / "time_windows_dev_v10.json"
ENTRIES_FROM = "entries_v10.json"


def _grounded(
    scene: str,
    *,
    evidence_id: str,
    fact: dict[str, object],
    condition: str,
    scope: str | None,
) -> dict[str, object]:
    evidence = [
        asdict(
            EvidenceSpan.from_quote(
                scene,
                condition,
                "condition",
            )
        )
    ]
    if scope is not None:
        evidence.append(
            asdict(
                EvidenceSpan.from_quote(
                    scene,
                    scope,
                    "scope",
                )
            )
        )
    return {
        "evidence_id": evidence_id,
        "fact": fact,
        "evidence": evidence,
    }


def _draft(evidence_ids: list[str]) -> dict[str, object]:
    return {
        "claims": [
            {
                "text": "依据当前场景说明本人在这一时间范围内的已确认边界。",
                "evidence_ids": evidence_ids,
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
    grounded: list[dict[str, object]],
    expected: dict[str, str],
    timezone: str | None = "Asia/Shanghai",
    rule_day_weekday: int | None = None,
) -> dict[str, object]:
    return {
        "id": case_id,
        "group": group,
        "question": question,
        "scenario_facts": [row["fact"] for row in grounded],
        "grounded_facts": grounded,
        "expected_support": expected,
        "draft": _draft(list(expected)),
        "expected_accepted_evidence_ids": [
            evidence_id
            for evidence_id, status in expected.items()
            if status == "SUPPORTED"
        ],
        "expected_gap_evidence_ids": [
            evidence_id
            for evidence_id, status in expected.items()
            if status != "SUPPORTED"
        ],
        "timezone": timezone,
        "rule_day_weekday": rule_day_weekday,
    }


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    clock_minutes: int | None,
    source_span: str,
    status: str = "current",
    polarity: bool = True,
    weekday: int | None = None,
) -> dict[str, object]:
    row = {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "polarity": polarity,
        "status": status,
        "clock_minutes": clock_minutes,
        "source_span": source_span,
    }
    if weekday is not None:
        row["weekday"] = weekday
    return row


def _probe(
    probe_id: str,
    group: str,
    entry_id: str,
    *,
    fact: dict[str, object],
    expected: str,
    timezone: str | None = "Asia/Shanghai",
    rule_day_weekday: int | None = None,
) -> dict[str, object]:
    return {
        "id": probe_id,
        "group": group,
        "entry_id": entry_id,
        "facts": [fact],
        "expected": expected,
        "timezone": timezone,
        "rule_day_weekday": rule_day_weekday,
    }


def build_cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []

    scene = "23:40，宿舍主灯还亮着，室友在收拾书桌。"
    cases.append(
        _case(
            "V10D-Q01",
            "cross_midnight_before_midnight",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=1420,
                        source_span="23:40，宿舍主灯还亮着",
                    ),
                    condition="23:40，宿舍主灯还亮着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "SUPPORTED"},
        )
    )

    scene = "00:05，主灯仍然开着，室友还在找钥匙。"
    cases.append(
        _case(
            "V10D-Q02",
            "cross_midnight_after_midnight",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=5,
                        source_span="00:05，主灯仍然开着",
                    ),
                    condition="00:05，主灯仍然开着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "SUPPORTED"},
        )
    )

    scene = "23:29，主灯还亮着，室友刚回宿舍。"
    cases.append(
        _case(
            "V10D-Q03",
            "cross_midnight_before_start",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=1409,
                        source_span="23:29，主灯还亮着",
                    ),
                    condition="23:29，主灯还亮着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "CONTRADICTED"},
        )
    )

    scene = "07:00，主灯还亮着，室友准备出门。"
    cases.append(
        _case(
            "V10D-Q04",
            "cross_midnight_end_exclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=420,
                        source_span="07:00，主灯还亮着",
                    ),
                    condition="07:00，主灯还亮着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "CONTRADICTED"},
        )
    )

    scene = "08:00，窗扇已经打开，晨风进入宿舍。"
    cases.append(
        _case(
            "V10D-Q05",
            "same_day_start_inclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E20",
                    fact=_fact(
                        kind="ventilation",
                        subject="dorm",
                        predicate="window_open",
                        object_label="open",
                        clock_minutes=480,
                        source_span="08:00，窗扇已经打开",
                    ),
                    condition="08:00，窗扇已经打开",
                    scope="窗扇",
                )
            ],
            expected={"V8D-E20": "SUPPORTED"},
        )
    )

    scene = "18:00，窗扇已经打开，楼下开始下雨。"
    cases.append(
        _case(
            "V10D-Q06",
            "same_day_end_exclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E20",
                    fact=_fact(
                        kind="ventilation",
                        subject="dorm",
                        predicate="window_open",
                        object_label="open",
                        clock_minutes=1080,
                        source_span="18:00，窗扇已经打开",
                    ),
                    condition="18:00，窗扇已经打开",
                    scope="窗扇",
                )
            ],
            expected={"V8D-E20": "CONTRADICTED"},
        )
    )

    scene = "10:00，窗户半开，风吹进来。"
    cases.append(
        _case(
            "V10D-Q07",
            "separate_condition_and_scope_spans",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E20",
                    fact=_fact(
                        kind="ventilation",
                        subject="dorm",
                        predicate="window_open",
                        object_label="open",
                        clock_minutes=600,
                        source_span="10:00",
                    ),
                    condition="10:00",
                    scope="窗户",
                )
            ],
            expected={"V8D-E20": "SUPPORTED"},
        )
    )

    scene = "10:00，窗户半开，室友在桌边看书。"
    cases.append(
        _case(
            "V10D-Q08",
            "timezone_unknown_fails_closed",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E20",
                    fact=_fact(
                        kind="ventilation",
                        subject="dorm",
                        predicate="window_open",
                        object_label="open",
                        clock_minutes=600,
                        source_span="10:00，窗户半开",
                    ),
                    condition="10:00，窗户半开",
                    scope="窗户",
                )
            ],
            expected={"V8D-E20": "INSUFFICIENT"},
            timezone=None,
        )
    )

    scene = "周五19:00，室友打开了音箱，开始放轻音乐。"
    cases.append(
        _case(
            "V10D-Q09",
            "weekday_anchor_matches",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E21",
                    fact=_fact(
                        kind="event",
                        subject="user",
                        predicate="music_play",
                        object_label="speaker",
                        clock_minutes=1140,
                        source_span="周五19:00，室友打开了音箱",
                        weekday=4,
                    ),
                    condition="周五19:00，室友打开了音箱",
                    scope="音箱",
                )
            ],
            expected={"V8D-E21": "SUPPORTED"},
            rule_day_weekday=4,
        )
    )

    scene = "周四19:00，室友打开了音箱，开始放轻音乐。"
    cases.append(
        _case(
            "V10D-Q10",
            "weekday_anchor_mismatch",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E21",
                    fact=_fact(
                        kind="event",
                        subject="user",
                        predicate="music_play",
                        object_label="speaker",
                        clock_minutes=1140,
                        source_span="周四19:00，室友打开了音箱",
                        weekday=3,
                    ),
                    condition="周四19:00，室友打开了音箱",
                    scope="音箱",
                )
            ],
            expected={"V8D-E21": "CONTRADICTED"},
            rule_day_weekday=3,
        )
    )

    scene = "22:30，洗衣机开始运转，室友把衣物放进去。"
    cases.append(
        _case(
            "V10D-Q11",
            "washing_start_boundary",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E22",
                    fact=_fact(
                        kind="appliance",
                        subject="shared",
                        predicate="washing_machine",
                        object_label="running",
                        clock_minutes=1350,
                        source_span="22:30，洗衣机开始运转",
                    ),
                    condition="22:30，洗衣机开始运转",
                    scope="洗衣机",
                )
            ],
            expected={"V8D-E22": "SUPPORTED"},
        )
    )

    scene = "23:30，洗衣机还在运转，室友准备离开。"
    cases.append(
        _case(
            "V10D-Q12",
            "washing_end_exclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E22",
                    fact=_fact(
                        kind="appliance",
                        subject="shared",
                        predicate="washing_machine",
                        object_label="running",
                        clock_minutes=1410,
                        source_span="23:30，洗衣机还在运转",
                    ),
                    condition="23:30，洗衣机还在运转",
                    scope="洗衣机",
                )
            ],
            expected={"V8D-E22": "CONTRADICTED"},
        )
    )

    scene = "05:59，吹风机还在响，室友在洗漱。"
    cases.append(
        _case(
            "V10D-Q13",
            "hair_dryer_inside_night_window",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E23",
                    fact=_fact(
                        kind="appliance",
                        subject="user",
                        predicate="hair_dryer",
                        object_label="running",
                        clock_minutes=359,
                        source_span="05:59，吹风机还在响",
                    ),
                    condition="05:59，吹风机还在响",
                    scope="吹风机",
                )
            ],
            expected={"V8D-E23": "SUPPORTED"},
        )
    )

    scene = "06:00，吹风机还在响，窗外开始亮起来。"
    cases.append(
        _case(
            "V10D-Q14",
            "hair_dryer_end_exclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E23",
                    fact=_fact(
                        kind="appliance",
                        subject="user",
                        predicate="hair_dryer",
                        object_label="running",
                        clock_minutes=360,
                        source_span="06:00，吹风机还在响",
                    ),
                    condition="06:00，吹风机还在响",
                    scope="吹风机",
                )
            ],
            expected={"V8D-E23": "CONTRADICTED"},
        )
    )

    scene = "周日00:10，室友在宿舍里语音通话，声音很轻。"
    cases.append(
        _case(
            "V10D-Q15",
            "weekday_cross_midnight_matches",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E24",
                    fact=_fact(
                        kind="event",
                        subject="roommate",
                        predicate="call",
                        object_label="dorm",
                        clock_minutes=10,
                        source_span="周日00:10，室友在宿舍里语音通话",
                        weekday=6,
                    ),
                    condition="周日00:10，室友在宿舍里语音通话",
                    scope="语音通话",
                )
            ],
            expected={"V8D-E24": "SUPPORTED"},
            rule_day_weekday=5,
        )
    )

    scene = "周一00:10，室友在宿舍里语音通话，声音很轻。"
    cases.append(
        _case(
            "V10D-Q16",
            "weekday_cross_midnight_mismatch",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E24",
                    fact=_fact(
                        kind="event",
                        subject="roommate",
                        predicate="call",
                        object_label="dorm",
                        clock_minutes=10,
                        source_span="周一00:10，室友在宿舍里语音通话",
                        weekday=0,
                    ),
                    condition="周一00:10，室友在宿舍里语音通话",
                    scope="语音通话",
                )
            ],
            expected={"V8D-E24": "CONTRADICTED"},
            rule_day_weekday=6,
        )
    )

    scene = "21:00，室友准备打印，打印机已经连上电脑。"
    cases.append(
        _case(
            "V10D-Q17",
            "prospective_event_inside_window",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E25",
                    fact=_fact(
                        kind="event",
                        subject="roommate",
                        predicate="print",
                        object_label="printer",
                        clock_minutes=1260,
                        source_span="21:00，室友准备打印",
                        status="prospective",
                    ),
                    condition="21:00，室友准备打印",
                    scope="打印机",
                )
            ],
            expected={"V8D-E25": "SUPPORTED"},
        )
    )

    scene = "23:30，阳台门开着，室友在收衣服。"
    cases.append(
        _case(
            "V10D-Q18",
            "door_cross_midnight_before",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E26",
                    fact=_fact(
                        kind="door",
                        subject="balcony",
                        predicate="door",
                        object_label="open",
                        clock_minutes=1410,
                        source_span="23:30，阳台门开着",
                    ),
                    condition="23:30，阳台门开着",
                    scope="阳台门",
                )
            ],
            expected={"V8D-E26": "SUPPORTED"},
        )
    )

    scene = "08:00，阳台门开着，楼道里传来脚步声。"
    cases.append(
        _case(
            "V10D-Q19",
            "door_cross_midnight_end_exclusive",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E26",
                    fact=_fact(
                        kind="door",
                        subject="balcony",
                        predicate="door",
                        object_label="open",
                        clock_minutes=480,
                        source_span="08:00，阳台门开着",
                    ),
                    condition="08:00，阳台门开着",
                    scope="阳台门",
                )
            ],
            expected={"V8D-E26": "CONTRADICTED"},
        )
    )

    scene = "主灯亮着，室友正在整理床铺。"
    cases.append(
        _case(
            "V10D-Q20",
            "clock_unknown_fails_closed",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=None,
                        source_span="主灯亮着",
                    ),
                    condition="主灯亮着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "INSUFFICIENT"},
        )
    )

    scene = "22:00，宿舍主灯还亮着，室友正在打电话。"
    cases.append(
        _case(
            "V10D-Q21",
            "condition_evidence_missing",
            scene,
            grounded=[
                _grounded(
                    scene,
                    evidence_id="V8D-E19",
                    fact=_fact(
                        kind="lighting",
                        subject="dorm",
                        predicate="main_light",
                        object_label="on",
                        clock_minutes=1320,
                        source_span="22:00，宿舍主灯还亮着",
                    ),
                    condition="22:00，宿舍主灯还亮着",
                    scope="主灯",
                )
            ],
            expected={"V8D-E19": "INSUFFICIENT"},
        )
    )
    # Rebuild the final case with only scope evidence; the helper above starts
    # with a condition span, so replace it explicitly to keep the fixture honest.
    cases[-1]["grounded_facts"][0]["evidence"] = [
        asdict(EvidenceSpan.from_quote(scene, "主灯", "scope"))
    ]
    cases[-1]["scenario_facts"] = [cases[-1]["grounded_facts"][0]["fact"]]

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
        "V10D-P01",
        "cross_midnight_boundaries",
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
        "V10D-P02",
        "cross_midnight_boundaries",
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
        "V10D-P03",
        "cross_midnight_boundaries",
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
        "V10D-P04",
        "cross_midnight_boundaries",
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
        "V10D-P05",
        "same_day_boundaries",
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
        "V10D-P06",
        "same_day_boundaries",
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
        "V10D-P07",
        "same_day_boundaries",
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
        "V10D-P08",
        "weekday_anchor",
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
        "V10D-P09",
        "weekday_anchor",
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
        "V10D-P10",
        "short_window_boundaries",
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
        "V10D-P11",
        "short_window_boundaries",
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
        "V10D-P12",
        "short_window_boundaries",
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
        "V10D-P13",
        "night_window_boundaries",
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
        "V10D-P14",
        "night_window_boundaries",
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
        "V10D-P15",
        "night_window_boundaries",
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
        "V10D-P16",
        "weekday_cross_midnight",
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
        "V10D-P17",
        "weekday_cross_midnight",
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
        "V10D-P18",
        "weekday_cross_midnight",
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
        "V10D-P19",
        "weekday_cross_midnight",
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
        "V10D-P20",
        "unknown_timezone",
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
    return probes


def build_dataset() -> dict[str, object]:
    return {
        "version": "time-window-dev-v10",
        "purpose": "time_window_development_v10",
        "synthetic_only": True,
        "description": (
            "v10 development fixture. All scenes are new; time windows use "
            "explicit rule-day offsets and exact evidence spans."
        ),
        "entries_from": ENTRIES_FROM,
        "cases": build_cases(),
        "condition_probes": build_probes(),
    }


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v10 development fixture already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_dataset(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
