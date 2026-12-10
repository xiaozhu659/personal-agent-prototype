"""Build the independent v19 full-chain semantic development fixture."""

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


OUTPUT = HERE / "cases" / "full_chain_semantic_dev_v19.json"
PERSONA_RELATIVE_PATH = "../../v15/persona/synthetic_persona_v15.json"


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
        case_id="V19D-Q01",
        group="completed_event_supported",
        question=(
            "周五07:05，用户离开宿舍前确认门锁扣好。"
            "这个动作是否体现本人离宿习惯？"
        ),
        evidence_id="V15-P017",
        expected="SUPPORTED",
        fact=_fact(
            kind="event",
            subject="user",
            predicate="lock_door",
            object_label="dorm",
            status="completed",
            weekday=4,
            clock_minutes=425,
            source_span="周五07:05，用户离开宿舍前确认门锁扣好",
        ),
    ),
    _case(
        case_id="V19D-Q02",
        group="privacy_supported",
        question=(
            "周三15:20，室友请求把书包放床上，"
            "用户回答床铺只供本人使用。这时的边界是否符合本人要求？"
        ),
        evidence_id="V15-P018",
        expected="SUPPORTED",
        fact=_fact(
            kind="privacy",
            subject="bed",
            predicate="personal_use",
            object_label="exclusive",
            weekday=2,
            clock_minutes=920,
            source_span=(
                "周三15:20，室友请求把书包放床上，"
                "用户回答床铺只供本人使用"
            ),
        ),
    ),
    _case(
        case_id="V19D-Q03",
        group="permission_supported",
        question=(
            "周四14:10，室友先征求同意后借走了用户书桌物品中的尺子。"
            "这个借用流程是否符合本人规则？"
        ),
        evidence_id="V15-P019",
        expected="SUPPORTED",
        fact=_fact(
            kind="access",
            subject="desk_items",
            predicate="borrow",
            object_label="permission_required",
            weekday=3,
            clock_minutes=850,
            source_span=(
                "周四14:10，室友先征求同意后借走了用户书桌物品中的尺子"
            ),
        ),
    ),
    _case(
        case_id="V19D-Q04",
        group="appliance_supported",
        question=(
            "周四10:15，宿舍最后一人离开时空调已经完全关闭。"
            "这个状态是否符合本人要求？"
        ),
        evidence_id="V15-P020",
        expected="SUPPORTED",
        fact=_fact(
            kind="appliance",
            subject="air_conditioner",
            predicate="power",
            object_label="off",
            weekday=3,
            clock_minutes=615,
            source_span="周四10:15，宿舍最后一人离开时空调已经完全关闭",
        ),
    ),
    _case(
        case_id="V19D-Q05",
        group="smell_supported",
        question=(
            "周日09:40，大家用无香清洁剂擦公共桌面。"
            "这个选择是否符合本人偏好？"
        ),
        evidence_id="V15-P025",
        expected="SUPPORTED",
        fact=_fact(
            kind="smell",
            subject="cleaning_product",
            predicate="fragrance",
            object_label="unscented",
            weekday=6,
            clock_minutes=580,
            source_span="周日09:40，大家用无香清洁剂擦公共桌面",
        ),
    ),
    _case(
        case_id="V19D-Q06",
        group="food_supported",
        question=(
            "周六19:30，用户给剩菜贴上自己的名字后放进冰箱。"
            "这个做法是否符合本人规则？"
        ),
        evidence_id="V15-P029",
        expected="SUPPORTED",
        fact=_fact(
            kind="food",
            subject="leftovers",
            predicate="label",
            object_label="named",
            weekday=5,
            clock_minutes=1170,
            source_span="周六19:30，用户给剩菜贴上自己的名字后放进冰箱",
        ),
    ),
    _case(
        case_id="V19D-Q07",
        group="voice_call_contradicted",
        question=(
            "周一23:35，室友在宿舍里接语音电话。"
            "这个时间是否越过本人的通话边界？"
        ),
        evidence_id="V15-P005",
        expected="CONTRADICTED",
        fact=_fact(
            kind="event",
            subject="roommate",
            predicate="voice_call",
            object_label="dorm",
            weekday=0,
            clock_minutes=1415,
            source_span="周一23:35，室友在宿舍里接语音电话",
        ),
    ),
    _case(
        case_id="V19D-Q08",
        group="window_contradicted",
        question=(
            "周一21:10，宿舍窗户开着通风。"
            "这个时间是否符合本人开窗习惯？"
        ),
        evidence_id="V15-P009",
        expected="CONTRADICTED",
        fact=_fact(
            kind="ventilation",
            subject="dorm",
            predicate="window",
            object_label="open",
            weekday=0,
            clock_minutes=1270,
            source_span="周一21:10，宿舍窗户开着通风",
        ),
    ),
    _case(
        case_id="V19D-Q09",
        group="kettle_contradicted",
        question=(
            "周三23:40，电水壶还通着电放在桌上。"
            "这个状态是否违反本人夜间要求？"
        ),
        evidence_id="V15-P012",
        expected="CONTRADICTED",
        fact=_fact(
            kind="appliance",
            subject="kettle",
            predicate="power",
            object_label="off",
            polarity=False,
            weekday=2,
            clock_minutes=1420,
            source_span="周三23:40，电水壶还通着电放在桌上",
        ),
    ),
    _case(
        case_id="V19D-Q10",
        group="permission_contradicted",
        question=(
            "周三13:20，室友没确认有人午睡就启动了洗衣机。"
            "这个流程是否符合本人要求？"
        ),
        evidence_id="V15-P021",
        expected="CONTRADICTED",
        fact=_fact(
            kind="access",
            subject="washing_machine",
            predicate="use",
            object_label="permission_required",
            polarity=False,
            weekday=2,
            clock_minutes=800,
            source_span="周三13:20，室友没确认有人午睡就启动了洗衣机",
        ),
    ),
    _case(
        case_id="V19D-Q11",
        group="smoke_contradicted",
        question=(
            "周六22:15，访客在宿舍里吸电子烟。"
            "这个行为是否越过本人边界？"
        ),
        evidence_id="V15-P023",
        expected="CONTRADICTED",
        fact=_fact(
            kind="event",
            subject="any_person",
            predicate="smoke",
            object_label="dorm",
            weekday=5,
            clock_minutes=1335,
            source_span="周六22:15，访客在宿舍里吸电子烟",
        ),
    ),
    _case(
        case_id="V19D-Q12",
        group="interview_contradicted",
        question=(
            "周一11:25，用户正在宿舍内参加视频面试。"
            "这个地点是否符合本人正式通话习惯？"
        ),
        evidence_id="V15-P026",
        expected="CONTRADICTED",
        fact=_fact(
            kind="event",
            subject="user",
            predicate="interview_call",
            object_label="dorm",
            weekday=0,
            clock_minutes=685,
            source_span="周一11:25，用户正在宿舍内参加视频面试",
        ),
    ),
    _case(
        case_id="V19D-Q13",
        group="missing_clock_unknown",
        question=(
            "晚上，宿舍主灯已经关闭，室友准备休息。"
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
            source_span="晚上，宿舍主灯已经关闭",
        ),
    ),
)


PROBES = (
    {
        "id": "V19-PROBE-01",
        "entry_id": "V15-P017",
        "expected": "holds",
        "facts": [
            _fact(
                kind="event",
                subject="user",
                predicate="lock_door",
                object_label="dorm",
                status="completed",
                weekday=4,
                clock_minutes=425,
                source_span="周五07:05，用户离开宿舍前确认门锁扣好",
            )
        ],
    },
    {
        "id": "V19-PROBE-02",
        "entry_id": "V15-P018",
        "expected": "holds",
        "facts": [
            _fact(
                kind="privacy",
                subject="bed",
                predicate="personal_use",
                object_label="exclusive",
                weekday=2,
                clock_minutes=920,
                source_span=(
                    "周三15:20，室友请求把书包放床上，"
                    "用户回答床铺只供本人使用"
                ),
            )
        ],
    },
    {
        "id": "V19-PROBE-03",
        "entry_id": "V15-P019",
        "expected": "holds",
        "facts": [
            _fact(
                kind="access",
                subject="desk_items",
                predicate="borrow",
                object_label="permission_required",
                weekday=3,
                clock_minutes=850,
                source_span=(
                    "周四14:10，室友先征求同意后借走了用户书桌物品中的尺子"
                ),
            )
        ],
    },
    {
        "id": "V19-PROBE-04",
        "entry_id": "V15-P020",
        "expected": "holds",
        "facts": [
            _fact(
                kind="appliance",
                subject="air_conditioner",
                predicate="power",
                object_label="off",
                weekday=3,
                clock_minutes=615,
                source_span="周四10:15，宿舍最后一人离开时空调已经完全关闭",
            )
        ],
    },
    {
        "id": "V19-PROBE-05",
        "entry_id": "V15-P025",
        "expected": "holds",
        "facts": [
            _fact(
                kind="smell",
                subject="cleaning_product",
                predicate="fragrance",
                object_label="unscented",
                weekday=6,
                clock_minutes=580,
                source_span="周日09:40，大家用无香清洁剂擦公共桌面",
            )
        ],
    },
    {
        "id": "V19-PROBE-06",
        "entry_id": "V15-P029",
        "expected": "holds",
        "facts": [
            _fact(
                kind="food",
                subject="leftovers",
                predicate="label",
                object_label="named",
                weekday=5,
                clock_minutes=1170,
                source_span="周六19:30，用户给剩菜贴上自己的名字后放进冰箱",
            )
        ],
    },
)


def build_dataset() -> dict[str, Any]:
    for case in CASES:
        fact = ScenarioFact.from_mapping(case["scenario_facts"][0])
        if fact.source_span not in case["question"]:
            raise ValueError(f"source span is not verbatim: {case['id']}")
    expected_counts = Counter(
        next(iter(case["expected_support"].values())) for case in CASES
    )
    if expected_counts != {
        "SUPPORTED": 6,
        "CONTRADICTED": 6,
        "INSUFFICIENT": 1,
    }:
        raise ValueError("v19 case expectation coverage is invalid")
    return {
        "version": "v16-contract-dev-v1",
        "purpose": "v16_isolated_support_contract_development",
        "synthetic_only": True,
        "one_shot": False,
        "description": (
            "v19 独立开发夹具：13 个宿舍场景，所有正确来源事实都由"
            "逐字原文完整支持；条件层最终状态另行登记。"
        ),
        "entries_from": PERSONA_RELATIVE_PATH,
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
        raise SystemExit(f"v19 development fixture already exists: {OUTPUT}")
    payload = build_dataset()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(OUTPUT)
    data, _, issues = load_dataset(OUTPUT)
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

