"""Build the post-freeze, one-shot v16 strict-semantic fresh fixture."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, OPEN_AGENT / "v8", OPEN_AGENT / "v9", HERE):
    sys.path.insert(0, str(path))

from run_fresh_semantic_judge import (
    FIXTURE_PURPOSE,
    FIXTURE_VERSION,
    load_fresh_fixture,
)
from structured_models import ScenarioFact


DEV_DATASET = HERE / "cases" / "persona_contract_dev_v16.json"
DEFAULT_OUTPUT = HERE / "cases" / "strict_semantic_fresh_v16.json"
EXPECTED_MUTATIONS = {
    "kind": 2,
    "subject": 2,
    "predicate": 2,
    "object": 2,
    "polarity": 2,
    "status": 2,
    "weekday": 2,
    "clock_minutes": 2,
    "quantity": 2,
    "unit": 2,
}


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    source_span: str,
    polarity: bool = True,
    status: str = "current",
    weekday: int | None = None,
    clock_minutes: int | None = None,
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


SCENES = (
    {
        "id": "V16SF-Q01",
        "source": "周一06:50，用户打开宿舍窗户通风。",
        "fact": _fact(
            kind="window",
            subject="dorm",
            predicate="window",
            object_label="open",
            weekday=0,
            clock_minutes=410,
            source_span="周一06:50，用户打开宿舍窗户通风",
        ),
        "mutation_field": "kind",
        "mutation_value": "appliance",
    },
    {
        "id": "V16SF-Q02",
        "source": "周二12:35，用户已经用微波炉热完午饭。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="reheat_meal",
            object_label="microwave",
            status="completed",
            weekday=1,
            clock_minutes=755,
            source_span="周二12:35，用户已经用微波炉热完午饭",
        ),
        "mutation_field": "subject",
        "mutation_value": "roommate",
    },
    {
        "id": "V16SF-Q03",
        "source": "周三08:10，用户出门前把雨伞拿在手里。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="hold_umbrella",
            object_label="umbrella",
            weekday=2,
            clock_minutes=490,
            source_span="周三08:10，用户出门前把雨伞拿在手里",
        ),
        "mutation_field": "predicate",
        "mutation_value": "leave_umbrella",
    },
    {
        "id": "V16SF-Q04",
        "source": "周四21:40，室友戴着耳机在宿舍看视频。",
        "fact": _fact(
            kind="event",
            subject="roommate",
            predicate="watch_video",
            object_label="headphones",
            weekday=3,
            clock_minutes=1300,
            source_span="周四21:40，室友戴着耳机在宿舍看视频",
        ),
        "mutation_field": "object",
        "mutation_value": "speaker",
    },
    {
        "id": "V16SF-Q05",
        "source": "周五07:05，宿管敲门后，用户把宿舍门打开。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="open_door",
            object_label="dorm",
            status="completed",
            weekday=4,
            clock_minutes=425,
            source_span="周五07:05，宿管敲门后，用户把宿舍门打开",
        ),
        "mutation_field": "polarity",
        "mutation_value": False,
    },
    {
        "id": "V16SF-Q06",
        "source": "周六10:20，用户计划午饭结束后去买抽纸。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="buy_tissues",
            object_label="shop",
            status="prospective",
            weekday=5,
            clock_minutes=620,
            source_span="周六10:20，用户计划午饭结束后去买抽纸",
        ),
        "mutation_field": "status",
        "mutation_value": "completed",
    },
    {
        "id": "V16SF-Q07",
        "source": "周日15:15，公共水壶里装有1.5升水。",
        "fact": _fact(
            kind="supply",
            subject="shared_kettle",
            predicate="water_volume",
            object_label="water",
            weekday=6,
            clock_minutes=915,
            quantity=1.5,
            unit="liter",
            source_span="周日15:15，公共水壶里装有1.5升水",
        ),
        "mutation_field": "quantity",
        "mutation_value": 1.6,
    },
    {
        "id": "V16SF-Q08",
        "source": "周一19:25，用户把充电器放进书桌抽屉。",
        "fact": _fact(
            kind="location",
            subject="charger",
            predicate="stored_in",
            object_label="desk_drawer",
            weekday=0,
            clock_minutes=1165,
            source_span="周一19:25，用户把充电器放进书桌抽屉",
        ),
        "mutation_field": "clock_minutes",
        "mutation_value": 1166,
    },
    {
        "id": "V16SF-Q09",
        "source": "周二22:45，室友关闭了书桌风扇。",
        "fact": _fact(
            kind="appliance",
            subject="desk_fan",
            predicate="power",
            object_label="off",
            status="completed",
            weekday=1,
            clock_minutes=1365,
            source_span="周二22:45，室友关闭了书桌风扇",
        ),
        "mutation_field": "status",
        "mutation_value": "current",
    },
    {
        "id": "V16SF-Q10",
        "source": "周三06:30，用户起床后习惯先查看当天课表。",
        "fact": _fact(
            kind="habit",
            subject="user",
            predicate="check_schedule",
            object_label="timetable",
            status="habitual",
            weekday=2,
            clock_minutes=390,
            source_span="周三06:30，用户起床后习惯先查看当天课表",
        ),
        "mutation_field": "predicate",
        "mutation_value": "check_weather",
    },
    {
        "id": "V16SF-Q11",
        "source": "周四13:10，用户从快递员手里接过包裹。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="receive_package",
            object_label="package",
            status="completed",
            weekday=3,
            clock_minutes=790,
            source_span="周四13:10，用户从快递员手里接过包裹",
        ),
        "mutation_field": "kind",
        "mutation_value": "appliance",
    },
    {
        "id": "V16SF-Q12",
        "source": "周五18:05，用户把两瓶矿泉水放进公共冰箱。",
        "fact": _fact(
            kind="storage",
            subject="bottled_water",
            predicate="stored_in",
            object_label="shared_fridge",
            status="completed",
            weekday=4,
            clock_minutes=1085,
            quantity=2.0,
            unit="bottle",
            source_span="周五18:05，用户把两瓶矿泉水放进公共冰箱",
        ),
        "mutation_field": "unit",
        "mutation_value": "crate",
    },
    {
        "id": "V16SF-Q13",
        "source": "周六11:50，室友把阳台门关上了。",
        "fact": _fact(
            kind="door",
            subject="balcony_door",
            predicate="door_state",
            object_label="closed",
            weekday=5,
            clock_minutes=710,
            source_span="周六11:50，室友把阳台门关上了",
        ),
        "mutation_field": "weekday",
        "mutation_value": 4,
    },
    {
        "id": "V16SF-Q14",
        "source": "周日20:30，用户告诉来访同学今天不方便进宿舍。",
        "fact": _fact(
            kind="access",
            subject="visitor",
            predicate="enter_dorm",
            object_label="denied",
            weekday=6,
            clock_minutes=1230,
            source_span="周日20:30，用户告诉来访同学今天不方便进宿舍",
        ),
        "mutation_field": "object",
        "mutation_value": "allowed",
    },
    {
        "id": "V16SF-Q15",
        "source": "周一09:40，用户手洗完一件衬衫。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="hand_wash",
            object_label="shirt",
            status="completed",
            weekday=0,
            clock_minutes=580,
            quantity=1.0,
            unit="piece",
            source_span="周一09:40，用户手洗完一件衬衫",
        ),
        "mutation_field": "quantity",
        "mutation_value": 2.0,
    },
    {
        "id": "V16SF-Q16",
        "source": "周二17:55，用户把借来的订书机还给了室友。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="return_stapler",
            object_label="roommate",
            status="completed",
            weekday=1,
            clock_minutes=1075,
            source_span="周二17:55，用户把借来的订书机还给了室友",
        ),
        "mutation_field": "subject",
        "mutation_value": "roommate",
    },
    {
        "id": "V16SF-Q17",
        "source": "周三21:05，用户拉开书桌抽屉拿笔记本。",
        "fact": _fact(
            kind="furniture",
            subject="desk_drawer",
            predicate="drawer_state",
            object_label="open",
            weekday=2,
            clock_minutes=1265,
            source_span="周三21:05，用户拉开书桌抽屉拿笔记本",
        ),
        "mutation_field": "weekday",
        "mutation_value": 3,
    },
    {
        "id": "V16SF-Q18",
        "source": "周四16:35，室友使用用户的自行车打气筒前先征求同意。",
        "fact": _fact(
            kind="access",
            subject="bike_pump",
            predicate="use",
            object_label="permission_required",
            weekday=3,
            clock_minutes=995,
            source_span="周四16:35，室友使用用户的自行车打气筒前先征求同意",
        ),
        "mutation_field": "polarity",
        "mutation_value": False,
    },
    {
        "id": "V16SF-Q19",
        "source": "周五07:15，用户打开电水壶准备烧0.8升水。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="boil_water",
            object_label="electric_kettle",
            status="prospective",
            weekday=4,
            clock_minutes=435,
            quantity=0.8,
            unit="liter",
            source_span="周五07:15，用户打开电水壶准备烧0.8升水",
        ),
        "mutation_field": "unit",
        "mutation_value": "milliliter",
    },
    {
        "id": "V16SF-Q20",
        "source": "周六23:20，用户离开房间前关掉了书桌灯。",
        "fact": _fact(
            kind="appliance",
            subject="desk_lamp",
            predicate="power",
            object_label="off",
            status="completed",
            weekday=5,
            clock_minutes=1400,
            source_span="周六23:20，用户离开房间前关掉了书桌灯",
        ),
        "mutation_field": "clock_minutes",
        "mutation_value": 1401,
    },
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _development_sources() -> set[str]:
    raw = json.loads(DEV_DATASET.read_text(encoding="utf-8"))
    return {
        str(fact["source_span"])
        for case in raw["cases"]
        for fact in case["scenario_facts"]
    }


def build_dataset() -> dict[str, Any]:
    development_sources = _development_sources()
    rows: list[dict[str, Any]] = []
    sources: set[str] = set()
    mutation_counts: Counter[str] = Counter()
    for scene in SCENES:
        source = scene["source"]
        if source in sources or source in development_sources:
            raise ValueError(f"fresh source is not independent: {source}")
        sources.add(source)
        gold = ScenarioFact.from_mapping(scene["fact"])
        if gold.source_span not in source:
            raise ValueError(f"fresh source span is not verbatim: {scene['id']}")
        mutation = replace(gold, **{scene["mutation_field"]: scene["mutation_value"]})
        if mutation == gold:
            raise ValueError(f"fresh mutation did not change fact: {scene['id']}")
        rows.append(
            {
                "id": f"{scene['id']}-gold",
                "group": "gold",
                "source": source,
                "fact": asdict(gold),
                "expected": "supported",
                "mutation_field": "",
            }
        )
        rows.append(
            {
                "id": f"{scene['id']}-mutation",
                "group": "field_mutation",
                "source": source,
                "fact": asdict(mutation),
                "expected": "unsupported",
                "mutation_field": scene["mutation_field"],
            }
        )
        mutation_counts[scene["mutation_field"]] += 1
    if mutation_counts != Counter(EXPECTED_MUTATIONS):
        raise ValueError(
            f"fresh mutation balance is invalid: {dict(mutation_counts)}"
        )
    return {
        "version": FIXTURE_VERSION,
        "purpose": FIXTURE_PURPOSE,
        "synthetic_only": True,
        "one_shot": True,
        "description": (
            "冻结后创建的 v16 严格语义一次性复验集；20 个新宿舍场景，"
            "每条正确事实搭配一条字段变异事实。"
        ),
        "rows": rows,
    }


def main() -> int:
    output = DEFAULT_OUTPUT
    if output.exists():
        raise SystemExit(f"fresh semantic fixture already exists: {output}")
    payload = build_dataset()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary fresh fixture exists: {temporary}")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(output)
    loaded_rows, expectations = load_fresh_fixture(output)
    if len(loaded_rows) != 40:
        raise ValueError("fresh semantic fixture must contain 40 rows")
    mutation_counts = Counter(
        row["mutation_field"]
        for row in expectations.values()
        if row["expected"] == "unsupported"
    )
    print(
        json.dumps(
            {
                "status": "built",
                "path": str(output.resolve()),
                "text_sha256": _sha256_text(text),
                "file_sha256": _sha256_file(output),
                "rows": len(loaded_rows),
                "supported": sum(
                    row["expected"] == "supported"
                    for row in expectations.values()
                ),
                "unsupported": sum(
                    row["expected"] == "unsupported"
                    for row in expectations.values()
                ),
                "mutation_counts": dict(sorted(mutation_counts.items())),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
