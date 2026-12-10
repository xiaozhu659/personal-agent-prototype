"""Build the post-freeze one-shot v19 full-chain fresh fixture."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
V8 = OPEN_AGENT / "v8"
V15 = OPEN_AGENT / "v15"
V16 = OPEN_AGENT / "v16"
for path in (PROTOTYPE, V8, V15, V16, HERE):
    sys.path.insert(0, str(path))

from dev_fixture import load_dataset
from structured_models import ScenarioFact


OUTPUT = HERE / "cases" / "full_chain_semantic_fresh_v19_once.json"
DEV_DATASET = HERE / "cases" / "full_chain_semantic_dev_v19.json"


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    source_span: str,
    polarity: bool = True,
    status: str = "current",
    weekday: int | None,
    clock_minutes: int | None,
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
    evidence_id: str,
    expected: str,
    fact: dict[str, Any],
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


CASES = (
    _case(
        case_id="V19F-Q01",
        group="desk_lamp_supported",
        question=(
            "周一21:05，用户的书桌小灯亮着，宿舍主灯没有开。"
            "这个安排是否符合本人的照明边界？"
        ),
        evidence_id="V15-P002",
        expected="SUPPORTED",
        fact=_fact(
            kind="lighting",
            subject="desk",
            predicate="desk_lamp",
            object_label="on",
            weekday=0,
            clock_minutes=1265,
            source_span="周一21:05，用户的书桌小灯亮着",
        ),
    ),
    _case(
        case_id="V19F-Q02",
        group="curtain_supported",
        question=(
            "周二07:20，窗帘已经拉开，阳光照进宿舍。"
            "这个早晨的采光安排是否符合本人习惯？"
        ),
        evidence_id="V15-P003",
        expected="SUPPORTED",
        fact=_fact(
            kind="window",
            subject="dorm",
            predicate="curtain",
            object_label="open",
            weekday=1,
            clock_minutes=440,
            source_span="周二07:20，窗帘已经拉开",
        ),
    ),
    _case(
        case_id="V19F-Q03",
        group="speaker_supported",
        question=(
            "周五19:40，用户用音箱播放音乐。"
            "这个时间和方式是否在本人可接受范围内？"
        ),
        evidence_id="V15-P004",
        expected="SUPPORTED",
        fact=_fact(
            kind="event",
            subject="user",
            predicate="music_play",
            object_label="speaker",
            weekday=4,
            clock_minutes=1180,
            source_span="周五19:40，用户用音箱播放音乐",
        ),
    ),
    _case(
        case_id="V19F-Q04",
        group="trash_supported",
        question=(
            "周五21:10，用户已经把垃圾袋拿到楼下。"
            "这个安排是否符合本人倒垃圾习惯？"
        ),
        evidence_id="V15-P006",
        expected="SUPPORTED",
        fact=_fact(
            kind="event",
            subject="user",
            predicate="take_trash",
            object_label="bin",
            status="completed",
            weekday=4,
            clock_minutes=1270,
            source_span="周五21:10，用户已经把垃圾袋拿到楼下",
        ),
    ),
    _case(
        case_id="V19F-Q05",
        group="clean_floor_supported",
        question=(
            "周六10:45，大家已经一起拖完地面。"
            "这个公共清洁时间是否符合本人的常规安排？"
        ),
        evidence_id="V15-P007",
        expected="SUPPORTED",
        fact=_fact(
            kind="event",
            subject="shared",
            predicate="clean_floor",
            object_label="dorm",
            status="completed",
            weekday=5,
            clock_minutes=645,
            source_span="周六10:45，大家已经一起拖完地面",
        ),
    ),
    _case(
        case_id="V19F-Q06",
        group="balcony_door_supported",
        question=(
            "周二23:05，宿舍阳台的推拉门保持关闭。"
            "按本人的夜间边界，这个状态是否合适？"
        ),
        evidence_id="V15-P008",
        expected="SUPPORTED",
        fact=_fact(
            kind="door",
            subject="balcony",
            predicate="door",
            object_label="closed",
            weekday=1,
            clock_minutes=1385,
            source_span="周二23:05，宿舍阳台的推拉门保持关闭",
        ),
    ),
    _case(
        case_id="V19F-Q07",
        group="hair_dryer_supported",
        question=(
            "周四02:15，室友用风筒低档吹头发。"
            "这个音量和时间是否符合本人凌晨使用风筒的边界？"
        ),
        evidence_id="V15-P010",
        expected="SUPPORTED",
        fact=_fact(
            kind="appliance",
            subject="hair_dryer",
            predicate="mode",
            object_label="low",
            weekday=3,
            clock_minutes=135,
            source_span="周四02:15，室友用风筒低档吹头发",
        ),
    ),
    _case(
        case_id="V19F-Q08",
        group="printer_supported",
        question=(
            "周二19:10，用户用公共打印机完成了资料打印。"
            "这个做法是否落在本人可接受的打印时段内？"
        ),
        evidence_id="V15-P011",
        expected="SUPPORTED",
        fact=_fact(
            kind="event",
            subject="user",
            predicate="print",
            object_label="printer",
            status="completed",
            weekday=1,
            clock_minutes=1150,
            source_span="周二19:10，用户用公共打印机完成了资料打印",
        ),
    ),
    _case(
        case_id="V19F-Q09",
        group="pet_contradicted",
        question=(
            "周日18:30，室友把仓鼠笼搬进宿舍并继续养在这里。"
            "这个做法是否越过本人对宿舍宠物的边界？"
        ),
        evidence_id="V15-P024",
        expected="CONTRADICTED",
        fact=_fact(
            kind="pet",
            subject="dorm",
            predicate="pet_allowed",
            object_label="yes",
            weekday=6,
            clock_minutes=1110,
            source_span="周日18:30，室友把仓鼠笼搬进宿舍",
        ),
    ),
    _case(
        case_id="V19F-Q10",
        group="purchase_supported",
        question=(
            "周六16:20，大家买25元的共用物品，并在下单前问了用户。"
            "这个采购流程是否符合本人规则？"
        ),
        evidence_id="V15-P028",
        expected="SUPPORTED",
        fact=_fact(
            kind="purchase",
            subject="shared_item",
            predicate="purchase",
            object_label="permission_required",
            weekday=5,
            clock_minutes=980,
            quantity=25.0,
            unit="cny",
            source_span="周六16:20，大家买25元的共用物品，并在下单前问了用户",
        ),
    ),
    _case(
        case_id="V19F-Q11",
        group="missing_clock_unknown",
        question=(
            "夜里，宿舍主灯已经关闭，但题目没有给出星期和钟点。"
            "这个信息是否足以判断本人的主灯时间边界？"
        ),
        evidence_id="V15-P001",
        expected="INSUFFICIENT",
        fact=_fact(
            kind="lighting",
            subject="dorm",
            predicate="main_light",
            object_label="off",
            weekday=None,
            clock_minutes=None,
            source_span="夜里，宿舍主灯已经关闭",
        ),
    ),
)


PROBES = (
    {
        "id": "V19F-PROBE-01",
        "entry_id": "V15-P002",
        "expected": "holds",
        "facts": [
            _fact(
                kind="lighting",
                subject="desk",
                predicate="desk_lamp",
                object_label="on",
                weekday=0,
                clock_minutes=1265,
                source_span="周一21:05，书桌小灯亮着",
            )
        ],
    },
    {
        "id": "V19F-PROBE-02",
        "entry_id": "V15-P003",
        "expected": "holds",
        "facts": [
            _fact(
                kind="window",
                subject="dorm",
                predicate="curtain",
                object_label="open",
                weekday=1,
                clock_minutes=440,
                source_span="周二07:20，窗帘已经拉开",
            )
        ],
    },
    {
        "id": "V19F-PROBE-03",
        "entry_id": "V15-P006",
        "expected": "holds",
        "facts": [
            _fact(
                kind="event",
                subject="user",
                predicate="take_trash",
                object_label="bin",
                status="completed",
                weekday=4,
                clock_minutes=1270,
                source_span="周五21:10，用户已经把垃圾袋拿到楼下",
            )
        ],
    },
    {
        "id": "V19F-PROBE-04",
        "entry_id": "V15-P010",
        "expected": "holds",
        "facts": [
            _fact(
                kind="appliance",
                subject="hair_dryer",
                predicate="mode",
                object_label="low",
                weekday=3,
                clock_minutes=135,
                source_span="周四02:15，室友用风筒低档吹头发",
            )
        ],
    },
    {
        "id": "V19F-PROBE-05",
        "entry_id": "V15-P011",
        "expected": "holds",
        "facts": [
            _fact(
                kind="event",
                subject="user",
                predicate="print",
                object_label="printer",
                status="completed",
                weekday=1,
                clock_minutes=1150,
                source_span="周二19:10，用户已经在公共打印机打印完资料",
            )
        ],
    },
    {
        "id": "V19F-PROBE-06",
        "entry_id": "V15-P028",
        "expected": "holds",
        "facts": [
            _fact(
                kind="purchase",
                subject="shared_item",
                predicate="purchase",
                object_label="permission_required",
                weekday=5,
                clock_minutes=980,
                quantity=25.0,
                unit="cny",
                source_span="周六16:20，大家买25元的共用物品，并在下单前问了用户",
            )
        ],
    },
)


def build_dataset() -> dict[str, Any]:
    for case in CASES:
        fact = ScenarioFact.from_mapping(case["scenario_facts"][0])
        if fact.source_span not in case["question"]:
            raise ValueError(f"fresh source span is not verbatim: {case['id']}")
    counts = Counter(
        next(iter(case["expected_support"].values())) for case in CASES
    )
    if counts != {
        "SUPPORTED": 9,
        "CONTRADICTED": 1,
        "INSUFFICIENT": 1,
    }:
        raise ValueError("v19 fresh case expectation coverage is invalid")
    return {
        "version": "v16-contract-dev-v1",
        "purpose": "v16_isolated_support_contract_development",
        "synthetic_only": True,
        "one_shot": True,
        "description": (
            "v19 fresh：代码冻结后创建的 11 个新宿舍场景；"
            "所有正确来源事实均由逐字原文完整支持。"
        ),
        "entries_from": "../../v15/persona/synthetic_persona_v15.json",
        "source_fact_contract": {
            "gold_scope": "source_text_entails_normalized_fact",
            "case_scope": "deterministic_condition_layer_status",
            "all_gold_pairs_independently_checked": True,
        },
        "cases": list(CASES),
        "condition_probes": list(PROBES),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main() -> int:
    if OUTPUT.exists():
        raise SystemExit(f"v19 fresh fixture already exists: {OUTPUT}")
    payload = build_dataset()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(OUTPUT)
    data, _, issues = load_dataset(
        OUTPUT,
        comparison_paths=(
            OPEN_AGENT / "v15" / "cases",
            DEV_DATASET,
        ),
    )
    print(
        json.dumps(
            {
                "status": "built",
                "path": str(OUTPUT.resolve()),
                "sha256": _sha256(OUTPUT),
                "cases": len(data["cases"]),
                "condition_probes": len(data["condition_probes"]),
                "source_bound_facts": data["_source_bound_fact_count"],
                "reuse_issues": issues,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

