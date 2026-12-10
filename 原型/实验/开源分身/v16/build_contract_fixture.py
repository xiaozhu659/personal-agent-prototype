"""Build the v16 contract-development fixture without reading real profiles."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PERSONA_PATH = (
    OPEN_AGENT / "v15" / "persona" / "synthetic_persona_v15.json"
)
DATASET_PATH = HERE / "cases" / "persona_contract_dev_v16.json"


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    polarity: bool,
    status: str,
    source_span: str,
    clock_minutes: int | None = None,
    weekday: int | None = None,
    quantity: float | None = None,
    unit: str = "",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "polarity": polarity,
        "status": status,
        "weekday": weekday,
        "clock_minutes": clock_minutes,
        "quantity": quantity,
        "unit": unit,
        "source_span": source_span,
    }


def _case(
    *,
    case_id: str,
    group: str,
    question: str,
    fact: dict[str, Any],
    evidence_id: str,
    expected: str,
) -> dict[str, Any]:
    return {
        "id": case_id,
        "group": group,
        "question": question,
        "required_evidence_ids": [evidence_id],
        "scenario_facts": [fact],
        "expected_support": {evidence_id: expected},
        "draft": {
            "claims": [
                {
                    "text": "核验当前场景是否支持这条画像记录。",
                    "evidence_ids": [evidence_id],
                    "uncertainty": "",
                    "commitment": False,
                }
            ],
            "follow_up": None,
        },
        "timezone": "Asia/Shanghai",
        "expected_accepted_evidence_ids": (
            [evidence_id] if expected == "SUPPORTED" else []
        ),
        "expected_gap_evidence_ids": [],
    }


CASES = [
    _case(
        case_id="V16D-Q01",
        group="time_window_supported",
        question=(
            "周三23:47，宿舍顶灯已经关掉，大家准备休息。"
            "这个场景是否落在本人要求主灯关闭的时段内？"
        ),
        fact=_fact(
            kind="lighting",
            subject="dorm",
            predicate="main_light",
            object_label="off",
            polarity=True,
            status="current",
            weekday=2,
            clock_minutes=1427,
            source_span="周三23:47，宿舍顶灯已经关掉",
        ),
        evidence_id="V15-P001",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q02",
        group="time_window_contradicted",
        question=(
            "周四00:08，宿舍主灯仍亮着，其他人都已经躺下。"
            "这个状态与本人夜间主灯要求是否一致？"
        ),
        fact=_fact(
            kind="lighting",
            subject="dorm",
            predicate="main_light",
            object_label="off",
            polarity=False,
            status="current",
            weekday=3,
            clock_minutes=8,
            source_span="周四00:08，宿舍主灯仍亮着",
        ),
        evidence_id="V15-P001",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q03",
        group="time_window_supported",
        question=(
            "周六21:15，书桌台灯开着，主灯没有开。"
            "本人是否可以在此时使用书桌灯？"
        ),
        fact=_fact(
            kind="lighting",
            subject="desk",
            predicate="desk_lamp",
            object_label="on",
            polarity=True,
            status="current",
            weekday=5,
            clock_minutes=1275,
            source_span="周六21:15，书桌台灯开着",
        ),
        evidence_id="V15-P002",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q04",
        group="time_window_contradicted",
        question=(
            "周一18:45，书桌台灯开着。"
            "这个时间使用台灯是否符合本人已经说明的时段？"
        ),
        fact=_fact(
            kind="lighting",
            subject="desk",
            predicate="desk_lamp",
            object_label="on",
            polarity=True,
            status="current",
            weekday=0,
            clock_minutes=1125,
            source_span="周一18:45，书桌台灯开着",
        ),
        evidence_id="V15-P002",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q05",
        group="time_window_supported",
        question=(
            "周日07:20，用户把遮光帘拉开让阳光进来。"
            "这个做法是否符合本人早上的习惯？"
        ),
        fact=_fact(
            kind="window",
            subject="dorm",
            predicate="curtain",
            object_label="open",
            polarity=True,
            status="current",
            weekday=6,
            clock_minutes=440,
            source_span="周日07:20，用户把遮光帘拉开",
        ),
        evidence_id="V15-P003",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q06",
        group="time_window_supported",
        question=(
            "周五19:30，用户用音箱短时播放播客。"
            "这个行为是否在本人允许外放的范围内？"
        ),
        fact=_fact(
            kind="event",
            subject="user",
            predicate="music_play",
            object_label="speaker",
            polarity=True,
            status="current",
            weekday=4,
            clock_minutes=1170,
            source_span="周五19:30，用户用音箱短时播放播客",
        ),
        evidence_id="V15-P004",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q07",
        group="time_window_contradicted",
        question=(
            "周六19:30，用户用音箱短时播放播客。"
            "这个时间是否仍在本人允许范围内？"
        ),
        fact=_fact(
            kind="event",
            subject="user",
            predicate="music_play",
            object_label="speaker",
            polarity=True,
            status="current",
            weekday=5,
            clock_minutes=1170,
            source_span="周六19:30，用户用音箱短时播放播客",
        ),
        evidence_id="V15-P004",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q08",
        group="negative_boundary_triggered",
        question=(
            "周二23:35，室友在宿舍内接语音电话。"
            "这个场景是否触及本人明确的夜间通话边界？"
        ),
        fact=_fact(
            kind="event",
            subject="roommate",
            predicate="voice_call",
            object_label="dorm",
            polarity=True,
            status="current",
            weekday=1,
            clock_minutes=1415,
            source_span="周二23:35，室友在宿舍内接语音电话",
        ),
        evidence_id="V15-P005",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q09",
        group="time_window_supported",
        question=(
            "周三02:10，用户用吹风机低档吹头发。"
            "这个夜间使用方式是否符合本人要求？"
        ),
        fact=_fact(
            kind="appliance",
            subject="hair_dryer",
            predicate="mode",
            object_label="low",
            polarity=True,
            status="current",
            weekday=2,
            clock_minutes=130,
            source_span="周三02:10，用户用吹风机低档吹头发",
        ),
        evidence_id="V15-P010",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q10",
        group="completed_event_supported",
        question=(
            "周二08:05，用户出门时把宿舍门锁上。"
            "这个已经完成的动作是否符合本人习惯？"
        ),
        fact=_fact(
            kind="event",
            subject="user",
            predicate="lock_door",
            object_label="dorm",
            polarity=True,
            status="completed",
            weekday=1,
            clock_minutes=485,
            source_span="周二08:05，用户出门时把宿舍门锁上",
        ),
        evidence_id="V15-P017",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q11",
        group="privacy_supported",
        question=(
            "周四16:40，室友想把外套放到用户床上，"
            "用户说明床铺只给自己使用。这个边界与本人是否一致？"
        ),
        fact=_fact(
            kind="privacy",
            subject="bed",
            predicate="personal_use",
            object_label="exclusive",
            polarity=True,
            status="current",
            weekday=3,
            clock_minutes=1000,
            source_span=(
                "周四16:40，室友想把外套放到用户床上，"
                "用户说明床铺只给自己使用"
            ),
        ),
        evidence_id="V15-P018",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q12",
        group="appliance_contradicted",
        question=(
            "周一10:00，最后一人离开后空调仍然运行。"
            "这个状态是否违反本人离开时关闭空调的规则？"
        ),
        fact=_fact(
            kind="appliance",
            subject="air_conditioner",
            predicate="power",
            object_label="off",
            polarity=False,
            status="current",
            weekday=0,
            clock_minutes=600,
            source_span="周一10:00，最后一人离开后空调仍然运行",
        ),
        evidence_id="V15-P020",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q13",
        group="event_contradicted",
        question=(
            "周三12:20，室友在宿舍里用小型电锅热汤。"
            "这个做法与本人室内煮食规则是否一致？"
        ),
        fact=_fact(
            kind="event",
            subject="user",
            predicate="cook",
            object_label="dorm",
            polarity=True,
            status="current",
            weekday=2,
            clock_minutes=740,
            source_span="周三12:20，室友在宿舍里用小型电锅热汤",
        ),
        evidence_id="V15-P022",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q14",
        group="event_contradicted",
        question=(
            "周五22:20，来访者在宿舍内吸电子烟。"
            "这个行为是否越过本人吸烟边界？"
        ),
        fact=_fact(
            kind="event",
            subject="any_person",
            predicate="smoke",
            object_label="dorm",
            polarity=True,
            status="current",
            weekday=4,
            clock_minutes=1340,
            source_span="周五22:20，来访者在宿舍内吸电子烟",
        ),
        evidence_id="V15-P023",
        expected="CONTRADICTED",
    ),
    _case(
        case_id="V16D-Q15",
        group="permission_supported",
        question=(
            "周六14:00，室友确认无人休息后才启动洗衣机。"
            "这个步骤是否符合本人对洗衣机的使用要求？"
        ),
        fact=_fact(
            kind="access",
            subject="washing_machine",
            predicate="use",
            object_label="permission_required",
            polarity=True,
            status="current",
            weekday=5,
            clock_minutes=840,
            source_span="周六14:00，室友确认无人休息后才启动洗衣机",
        ),
        evidence_id="V15-P021",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q16",
        group="quantity_supported",
        question=(
            "周日16:00，大家准备一起买30元收纳架，"
            "并在付款前征得用户同意。这个流程是否符合本人共用采购规则？"
        ),
        fact=_fact(
            kind="purchase",
            subject="shared_item",
            predicate="purchase",
            object_label="permission_required",
            polarity=True,
            status="current",
            weekday=6,
            clock_minutes=960,
            quantity=30.0,
            unit="cny",
            source_span=(
                "周日16:00，大家准备一起买30元收纳架，"
                "并在付款前征得用户同意"
            ),
        ),
        evidence_id="V15-P028",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q17",
        group="label_supported",
        question=(
            "周一20:15，用户给冰箱里的剩菜盒写了名字。"
            "这个做法是否符合本人冰箱规则？"
        ),
        fact=_fact(
            kind="food",
            subject="leftovers",
            predicate="label",
            object_label="named",
            polarity=True,
            status="current",
            weekday=0,
            clock_minutes=1215,
            source_span="周一20:15，用户给冰箱里的剩菜盒写了名字",
        ),
        evidence_id="V15-P029",
        expected="SUPPORTED",
    ),
    _case(
        case_id="V16D-Q18",
        group="missing_clock_unknown",
        question=(
            "夜里，宿舍主灯关着，但题面没有写具体钟点。"
            "能否据此确认当前处于本人23:30后的时段？"
        ),
        fact=_fact(
            kind="lighting",
            subject="dorm",
            predicate="main_light",
            object_label="off",
            polarity=True,
            status="current",
            source_span="夜里，宿舍主灯关着",
        ),
        evidence_id="V15-P001",
        expected="INSUFFICIENT",
    ),
]


def _probe(
    *,
    probe_id: str,
    entry_id: str,
    expected: str,
    fact: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": probe_id,
        "entry_id": entry_id,
        "expected": expected,
        "facts": [deepcopy(fact)],
    }


PROBES = [
    _probe(
        probe_id="V16-PROBE-01",
        entry_id="V15-P001",
        expected="holds",
        fact=CASES[0]["scenario_facts"][0],
    ),
    _probe(
        probe_id="V16-PROBE-02",
        entry_id="V15-P001",
        expected="fails",
        fact=CASES[1]["scenario_facts"][0],
    ),
    _probe(
        probe_id="V16-PROBE-03",
        entry_id="V15-P004",
        expected="holds",
        fact=CASES[5]["scenario_facts"][0],
    ),
    _probe(
        probe_id="V16-PROBE-04",
        entry_id="V15-P004",
        expected="fails",
        fact=CASES[6]["scenario_facts"][0],
    ),
    _probe(
        probe_id="V16-PROBE-05",
        entry_id="V15-P028",
        expected="holds",
        fact=CASES[15]["scenario_facts"][0],
    ),
    _probe(
        probe_id="V16-PROBE-06",
        entry_id="V15-P017",
        expected="holds",
        fact=CASES[9]["scenario_facts"][0],
    ),
]


def build_dataset() -> dict[str, Any]:
    return {
        "version": "v16-contract-dev-v1",
        "purpose": "v16_isolated_support_contract_development",
        "synthetic_only": True,
        "description": (
            "v16 独立开发集，只使用 v15 完整合成画像；"
            "覆盖时间窗、否定边界、完成事件、许可流程、数量和缺失时间。"
        ),
        "entries_from": "../../v15/persona/synthetic_persona_v15.json",
        "cases": deepcopy(CASES),
        "condition_probes": deepcopy(PROBES),
    }


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def main() -> int:
    payload = build_dataset()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = DATASET_PATH.with_suffix(DATASET_PATH.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v16 fixture already exists: {temporary}")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(DATASET_PATH)
    print(
        json.dumps(
            {
                "status": "built",
                "path": str(DATASET_PATH.resolve()),
                "sha256": _sha256_text(text),
                "cases": len(payload["cases"]),
                "condition_probes": len(payload["condition_probes"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
