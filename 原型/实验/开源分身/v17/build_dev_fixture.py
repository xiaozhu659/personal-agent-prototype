"""Build the independent 20-row semantic development fixture for v17."""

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

from fixtures import DEV_PURPOSE, DEV_VERSION, load_fixture
from structured_models import ScenarioFact


OUTPUT = HERE / "cases" / "chunked_semantic_dev_v17.json"
REFERENCE_FIXTURES = (
    OPEN_AGENT / "v16" / "cases" / "persona_contract_dev_v16.json",
    OPEN_AGENT / "v16" / "cases" / "strict_semantic_fresh_v16.json",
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
        "id": "V17D-Q01",
        "source": "周一07:10，用户把铝合金水杯放在书桌上。",
        "fact": _fact(
            kind="object",
            subject="water_bottle",
            predicate="placed_on",
            object_label="desk",
            weekday=0,
            clock_minutes=430,
            source_span="周一07:10，用户把铝合金水杯放在书桌上",
        ),
        "field": "kind",
        "value": "appliance",
    },
    {
        "id": "V17D-Q02",
        "source": "周二18:20，室友给绿萝浇水。",
        "fact": _fact(
            kind="event",
            subject="roommate",
            predicate="water_plant",
            object_label="potted_plant",
            status="completed",
            weekday=1,
            clock_minutes=1100,
            source_span="周二18:20，室友给绿萝浇水",
        ),
        "field": "subject",
        "value": "user",
    },
    {
        "id": "V17D-Q03",
        "source": "周三12:05，用户在食堂吃完午饭。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="finish_lunch",
            object_label="canteen",
            status="completed",
            weekday=2,
            clock_minutes=725,
            source_span="周三12:05，用户在食堂吃完午饭",
        ),
        "field": "predicate",
        "value": "start_lunch",
    },
    {
        "id": "V17D-Q04",
        "source": "周四20:10，室友用平板电脑看课程视频。",
        "fact": _fact(
            kind="event",
            subject="roommate",
            predicate="watch_course_video",
            object_label="tablet",
            status="current",
            weekday=3,
            clock_minutes=1210,
            source_span="周四20:10，室友用平板电脑看课程视频",
        ),
        "field": "object",
        "value": "phone",
    },
    {
        "id": "V17D-Q05",
        "source": "周五06:45，用户关闭了正在响的手机闹钟。",
        "fact": _fact(
            kind="device",
            subject="phone_alarm",
            predicate="alarm_active",
            object_label="off",
            status="completed",
            weekday=4,
            clock_minutes=405,
            source_span="周五06:45，用户关闭了正在响的手机闹钟",
        ),
        "field": "polarity",
        "value": False,
    },
    {
        "id": "V17D-Q06",
        "source": "周六09:30，用户准备下午去图书馆还书。",
        "fact": _fact(
            kind="event",
            subject="user",
            predicate="return_book",
            object_label="library",
            status="prospective",
            weekday=5,
            clock_minutes=570,
            source_span="周六09:30，用户准备下午去图书馆还书",
        ),
        "field": "status",
        "value": "completed",
    },
    {
        "id": "V17D-Q07",
        "source": "周日13:25，用户把晾干的毛巾收回柜子。",
        "fact": _fact(
            kind="location",
            subject="towel",
            predicate="stored_in",
            object_label="wardrobe",
            status="completed",
            weekday=6,
            clock_minutes=805,
            source_span="周日13:25，用户把晾干的毛巾收回柜子",
        ),
        "field": "weekday",
        "value": 0,
    },
    {
        "id": "V17D-Q08",
        "source": "周一22:40，用户给手机插上充电线。",
        "fact": _fact(
            kind="appliance",
            subject="phone",
            predicate="charging",
            object_label="on",
            status="completed",
            weekday=0,
            clock_minutes=1360,
            source_span="周一22:40，用户给手机插上充电线",
        ),
        "field": "clock_minutes",
        "value": 1361,
    },
    {
        "id": "V17D-Q09",
        "source": "周二11:15，公共冰箱里有四盒酸奶。",
        "fact": _fact(
            kind="supply",
            subject="yogurt",
            predicate="stored_in",
            object_label="shared_fridge",
            weekday=1,
            clock_minutes=675,
            quantity=4.0,
            unit="box",
            source_span="周二11:15，公共冰箱里有四盒酸奶",
        ),
        "field": "quantity",
        "value": 5.0,
    },
    {
        "id": "V17D-Q10",
        "source": "周三17:50，用户往加湿器里加入0.6升水。",
        "fact": _fact(
            kind="supply",
            subject="humidifier",
            predicate="water_volume",
            object_label="water",
            status="completed",
            weekday=2,
            clock_minutes=1070,
            quantity=0.6,
            unit="liter",
            source_span="周三17:50，用户往加湿器里加入0.6升水",
        ),
        "field": "unit",
        "value": "milliliter",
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
            raise ValueError(f"development source is not independent: {source}")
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
    if len(rows) != 20 or any(count != 1 for count in counts.values()):
        raise ValueError("v17 development mutation coverage is invalid")
    return {
        "version": DEV_VERSION,
        "purpose": DEV_PURPOSE,
        "synthetic_only": True,
        "one_shot": False,
        "description": (
            "v17 小批次语义开发集：10 个新宿舍场景，"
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
        raise SystemExit(f"development fixture already exists: {OUTPUT}")
    payload = build_dataset()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(OUTPUT)
    loaded = load_fixture(
        OUTPUT,
        version=DEV_VERSION,
        purpose=DEV_PURPOSE,
        require_one_shot=False,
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
