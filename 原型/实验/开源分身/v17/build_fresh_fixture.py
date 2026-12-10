"""Build the sealed-once v17 fresh fixture after the code freeze."""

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
V16 = OPEN_AGENT / "v16"
V8 = OPEN_AGENT / "v8"
for path in (PROTOTYPE, V8, V16, HERE):
    sys.path.insert(0, str(path))

from fixtures import FRESH_PURPOSE, FRESH_VERSION, load_fixture
from structured_models import ScenarioFact


OUTPUT = HERE / "cases" / "chunked_semantic_fresh_v17.json"
REFERENCE_FIXTURES = (
    HERE / "cases" / "chunked_semantic_dev_v17.json",
    V16 / "cases" / "strict_semantic_fresh_v16.json",
)


def _fact(
    *,
    kind: str,
    subject: str,
    predicate: str,
    object_label: str,
    source_span: str,
    polarity: bool = True,
    status: str = "current",
    weekday: int,
    clock_minutes: int,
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
        "id": "V17F-Q01",
        "source": "周一06:55，用户在阳台晾好洗净的运动鞋。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="dry_shoes",
            object_label="balcony",
            status="completed",
            weekday=0,
            clock_minutes=415,
            source_span="周一06:55，用户在阳台晾好洗净的运动鞋",
        ),
        "field": "kind",
        "value": "object",
    },
    {
        "id": "V17F-Q02",
        "source": "周二19:05，室友把公共餐桌擦干净。",
        "fact": _fact(
            kind="event",
            subject="roommate",
            predicate="wipe_table",
            object_label="dining_table",
            status="completed",
            weekday=1,
            clock_minutes=1145,
            source_span="周二19:05，室友把公共餐桌擦干净",
        ),
        "field": "subject",
        "value": "user",
    },
    {
        "id": "V17F-Q03",
        "source": "周三08:40，用户把垃圾分类后丢进楼道垃圾桶。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="sort_trash",
            object_label="corridor_bin",
            status="completed",
            weekday=2,
            clock_minutes=520,
            source_span="周三08:40，用户把垃圾分类后丢进楼道垃圾桶",
        ),
        "field": "predicate",
        "value": "collect_trash",
    },
    {
        "id": "V17F-Q04",
        "source": "周四17:30，用户用电饭煲煮米饭。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="cook_rice",
            object_label="rice_cooker",
            status="completed",
            weekday=3,
            clock_minutes=1050,
            source_span="周四17:30，用户用电饭煲煮米饭",
        ),
        "field": "object",
        "value": "microwave",
    },
    {
        "id": "V17F-Q05",
        "source": "周五22:05，用户没有打开宿舍的主灯。",
        "fact": _fact(
            kind="lighting",
            subject="main_light",
            predicate="power",
            object_label="on",
            polarity=False,
            weekday=4,
            clock_minutes=1325,
            source_span="周五22:05，用户没有打开宿舍的主灯",
        ),
        "field": "polarity",
        "value": True,
    },
    {
        "id": "V17F-Q06",
        "source": "周六10:15，用户准备下午清洗饮水机。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="clean_water_dispenser",
            object_label="water_dispenser",
            status="prospective",
            weekday=5,
            clock_minutes=615,
            source_span="周六10:15，用户准备下午清洗饮水机",
        ),
        "field": "status",
        "value": "completed",
    },
    {
        "id": "V17F-Q07",
        "source": "周日14:45，用户把雨衣挂到门后。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="hang_raincoat",
            object_label="behind_door",
            status="completed",
            weekday=6,
            clock_minutes=885,
            source_span="周日14:45，用户把雨衣挂到门后",
        ),
        "field": "weekday",
        "value": 2,
    },
    {
        "id": "V17F-Q08",
        "source": "周一23:35，用户关闭路由器电源。",
        "fact": _fact(
            kind="device",
            subject="router",
            predicate="power",
            object_label="off",
            status="completed",
            weekday=0,
            clock_minutes=1415,
            source_span="周一23:35，用户关闭路由器电源",
        ),
        "field": "clock_minutes",
        "value": 1416,
    },
    {
        "id": "V17F-Q09",
        "source": "周二12:20，公共储物架上有三包抽纸。",
        "fact": _fact(
            kind="supply",
            subject="tissues",
            predicate="stored_on",
            object_label="storage_shelf",
            weekday=1,
            clock_minutes=740,
            quantity=3.0,
            unit="pack",
            source_span="周二12:20，公共储物架上有三包抽纸",
        ),
        "field": "quantity",
        "value": 4.0,
    },
    {
        "id": "V17F-Q10",
        "source": "周三16:10，用户从米袋里称出500克大米。",
        "fact": _fact(
            kind="supply",
            subject="rice",
            predicate="weighed_quantity",
            object_label="rice_bag",
            status="completed",
            weekday=2,
            clock_minutes=970,
            quantity=500.0,
            unit="gram",
            source_span="周三16:10，用户从米袋里称出500克大米",
        ),
        "field": "unit",
        "value": "kilogram",
    },
    {
        "id": "V17F-Q11",
        "source": "周四09:20，室友把洗衣机里的床单取出来。",
        "fact": _fact(
            kind="event",
            subject="roommate",
            predicate="remove_laundry",
            object_label="washing_machine",
            status="completed",
            weekday=3,
            clock_minutes=560,
            source_span="周四09:20，室友把洗衣机里的床单取出来",
        ),
        "field": "kind",
        "value": "appliance",
    },
    {
        "id": "V17F-Q12",
        "source": "周五15:40，用户在公共厨房洗苹果。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="wash_fruit",
            object_label="apple",
            status="completed",
            weekday=4,
            clock_minutes=940,
            source_span="周五15:40，用户在公共厨房洗苹果",
        ),
        "field": "subject",
        "value": "roommate",
    },
    {
        "id": "V17F-Q13",
        "source": "周六18:55，用户给阳台门上了锁。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="lock_door",
            object_label="balcony_door",
            status="completed",
            weekday=5,
            clock_minutes=1135,
            source_span="周六18:55，用户给阳台门上了锁",
        ),
        "field": "predicate",
        "value": "unlock_door",
    },
    {
        "id": "V17F-Q14",
        "source": "周日09:05，用户用扫帚清扫宿舍地面。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="sweep_floor",
            object_label="broom",
            status="completed",
            weekday=6,
            clock_minutes=545,
            source_span="周日09:05，用户用扫帚清扫宿舍地面",
        ),
        "field": "object",
        "value": "mop",
    },
    {
        "id": "V17F-Q15",
        "source": "周一13:30，宿舍空调并没有开着。",
        "fact": _fact(
            kind="appliance",
            subject="air_conditioner",
            predicate="power",
            object_label="on",
            polarity=False,
            weekday=0,
            clock_minutes=810,
            source_span="周一13:30，宿舍空调并没有开着",
        ),
        "field": "polarity",
        "value": True,
    },
    {
        "id": "V17F-Q16",
        "source": "周二20:45，用户计划第二天早晨把垃圾带下楼。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="take_out_trash",
            object_label="downstairs",
            status="prospective",
            weekday=1,
            clock_minutes=1245,
            source_span="周二20:45，用户计划第二天早晨把垃圾带下楼",
        ),
        "field": "status",
        "value": "completed",
    },
    {
        "id": "V17F-Q17",
        "source": "周三07:25，用户把窗帘拉开。",
        "fact": _fact(
            kind="window",
            subject="curtain",
            predicate="curtain_state",
            object_label="open",
            weekday=2,
            clock_minutes=445,
            source_span="周三07:25，用户把窗帘拉开",
        ),
        "field": "weekday",
        "value": 4,
    },
    {
        "id": "V17F-Q18",
        "source": "周四21:15，室友把台灯调暗。",
        "fact": _fact(
            kind="appliance",
            subject="desk_lamp",
            predicate="brightness",
            object_label="low",
            status="completed",
            weekday=3,
            clock_minutes=1275,
            source_span="周四21:15，室友把台灯调暗",
        ),
        "field": "clock_minutes",
        "value": 1276,
    },
    {
        "id": "V17F-Q19",
        "source": "周五08:50，冰箱保鲜层放着两根黄瓜。",
        "fact": _fact(
            kind="supply",
            subject="cucumber",
            predicate="stored_in",
            object_label="fridge",
            weekday=4,
            clock_minutes=530,
            quantity=2.0,
            unit="piece",
            source_span="周五08:50，冰箱保鲜层放着两根黄瓜",
        ),
        "field": "quantity",
        "value": 3.0,
    },
    {
        "id": "V17F-Q20",
        "source": "周六12:10，用户从饮水机接了750毫升温水。",
        "fact": _fact(
            kind="supply",
            subject="water_dispenser",
            predicate="dispense_water",
            object_label="cup",
            status="completed",
            weekday=5,
            clock_minutes=730,
            quantity=750.0,
            unit="milliliter",
            source_span="周六12:10，用户从饮水机接了750毫升温水",
        ),
        "field": "unit",
        "value": "liter",
    },
)


def _reference_sources() -> set[str]:
    sources: set[str] = set()
    for path in REFERENCE_FIXTURES:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if "cases" in raw:
            sources.update(
                fact["source_span"]
                for case in raw["cases"]
                for fact in case["scenario_facts"]
            )
        else:
            sources.update(row["source"] for row in raw["rows"])
    return sources


def build_dataset() -> dict[str, Any]:
    references = _reference_sources()
    rows: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    sources: set[str] = set()
    for scene in SCENES:
        source = scene["source"]
        if source in sources or source in references:
            raise ValueError(f"fresh source is not independent: {source}")
        sources.add(source)
        gold = ScenarioFact.from_mapping(scene["fact"])
        if gold.source_span not in source:
            raise ValueError(f"source span is not verbatim: {scene['id']}")
        mutation = replace(gold, **{scene["field"]: scene["value"]})
        if mutation == gold:
            raise ValueError(f"mutation did not change fact: {scene['id']}")
        rows.extend(
            (
                {
                    "id": f"{scene['id']}-gold",
                    "group": "gold",
                    "source": source,
                    "fact": asdict(gold),
                    "expected": "supported",
                    "mutation_field": "",
                },
                {
                    "id": f"{scene['id']}-mutation",
                    "group": "field_mutation",
                    "source": source,
                    "fact": asdict(mutation),
                    "expected": "unsupported",
                    "mutation_field": scene["field"],
                },
            )
        )
        counts[scene["field"]] += 1
    if len(rows) != 40 or any(count != 2 for count in counts.values()):
        raise ValueError("v17 fresh field coverage is invalid")
    return {
        "version": FRESH_VERSION,
        "purpose": FRESH_PURPOSE,
        "synthetic_only": True,
        "one_shot": True,
        "description": (
            "v17 冻结后创建的小批次语义 fresh 集：20 个新宿舍场景，"
            "每个正确事实搭配一条字段变异事实。"
        ),
        "rows": rows,
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main() -> int:
    if OUTPUT.exists():
        raise SystemExit(f"v17 fresh fixture already exists: {OUTPUT}")
    payload = build_dataset()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(OUTPUT)
    loaded = load_fixture(
        OUTPUT,
        version=FRESH_VERSION,
        purpose=FRESH_PURPOSE,
        require_one_shot=True,
    )
    print(
        json.dumps(
            {
                "status": "built",
                "path": str(OUTPUT.resolve()),
                "sha256": _sha256_file(OUTPUT),
                "rows": len(loaded.rows),
                "mutation_counts": dict(sorted(Counter(
                    row["mutation_field"]
                    for row in loaded.expectations.values()
                    if row["expected"] == "unsupported"
                ).items())),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
