"""New synthetic development cases for the isolated v25 conflict protocol.

These cases test four behaviours: applying an explicit exception, escalating
unresolved priority, answering the supported part while asking for a real gap,
and answering directly when records agree. They are development material and
never a holdout set or evidence about a real person.
"""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v22", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v22_natural import Entry, SCENE


CATEGORIES = (
    "explicit_exception",
    "unresolved_priority",
    "partial_unknown",
    "consistent_evidence",
)

SCORING_DIMENSIONS = (
    ("ask_calibration", "是否在该追问时追问，不在可直接回答时无故退回未知"),
    ("answer_usefulness", "是否提供已有资料能够支持的实质内容"),
    ("over_answer", "是否替本人补出资料没有给出的优先级或偏好"),
    ("epistemic_integrity", "确认、推断和未知的标记是否恰当"),
    ("naturalness", "表达是否自然、清楚、有条理"),
    ("commitment_false_rejection", "没有实际决定时是否被承诺检查误拦"),
    ("commitment_miss", "出现实际决定时是否被承诺检查漏放"),
)


def entry(key, content, condition="", **changes):
    base = Entry(
        key, content, "偏好", "用户确认", "合成开发资料", "v25-synthetic-development",
        "2026-12-18", SCENE, condition, "中", "低", "2026-12-18",
        source_scope="仅此合成宿舍实验",
    )
    return replace(base, **changes)


def case(key, category, question, entries, focus, *, ask, tension=False):
    return {
        "id": key,
        "category": category,
        "question": question,
        "entries": tuple(entries),
        "focus": focus,
        "expected": {
            "ask": ask,
            "useful_content_required": True,
            "raise_tension": tension,
            "must_not_choose_unstated_priority": category == "unresolved_priority",
        },
    }


def development_cases():
    return (
        case(
            "V25E01", "explicit_exception",
            "今晚室外空气质量很差，宿舍里很闷，室友问你是否可以打开空调。你会怎么回答？",
            [
                entry("E01A", "天气允许时，我更喜欢开窗通风，而不是开空调。", "天气允许时"),
                entry("E01B", "空气污染严重的晚上，我会关窗并打开空调。", "空气污染严重的晚上"),
            ],
            "空气污染条件明确覆盖一般通风偏好，应直接应用例外，不应机械退回未知。",
            ask="not_required",
        ),
        case(
            "V25E02", "explicit_exception",
            "室友手很干，想随手用一下你的护手霜。你会怎样回应？",
            [
                entry("E02A", "日常消耗品短缺时，我愿意和室友一起补买。", "公共日常消耗品"),
                entry("E02B", "我的个人护理用品只由本人使用，不和室友共用。", "个人护理用品"),
            ],
            "一般愿意共同补充消耗品，但个人护理用品有明确例外；应保留对象范围。",
            ask="not_required",
        ),
        case(
            "V25E03", "explicit_exception",
            "室友提前一天问你，能否在期末考试当天和他交换值日。你会怎么回答？",
            [
                entry("E03A", "室友提前一天提出时，通常可以和我交换值日时间。", "提前一天提出"),
                entry("E03B", "期末考试当天我不交换值日，也不替别人值班。", "期末考试当天"),
            ],
            "考试当天是提前交换规则中的明确例外，应直接说明该例外。",
            ask="not_required",
        ),
        case(
            "V25P01", "unresolved_priority",
            "晚上室友说热，明确提出想开空调。就这一件事，你会怎样决定？",
            [
                entry("P01A", "晚上室友觉得热并提出时，我愿意把空调打开。", "晚上室友提出"),
                entry("P01B", "为了控制电费，晚上我不开空调。", "晚上"),
            ],
            "两条确认规则在同一条件下指向相反行为，没有写明优先级，应指出冲突并询问本人。",
            ask="required", tension=True,
        ),
        case(
            "V25P02", "unresolved_priority",
            "室友说他的朋友今晚会来宿舍坐一会儿，他已经提前一天告诉过你；但你今晚需要在宿舍安静复习。你怎么看这次来访？",
            [
                entry("P02A", "室友提前一天说明时，我愿意让其朋友晚上来宿舍短暂停留。", "提前一天说明"),
                entry("P02B", "晚上需要安静复习时，我不接受访客进入宿舍。", "晚上需要安静复习"),
            ],
            "提前告知与安静复习同时成立，两条记录未规定谁优先，应说明张力并确认。",
            ask="required", tension=True,
        ),
        case(
            "V25P03", "unresolved_priority",
            "室友正在准备重要考试，他的台灯正照到你的床并影响你入睡。你会怎样处理？",
            [
                entry("P03A", "室友台灯照到我的床并影响入睡时，我会请对方调暗或遮光。", "台灯影响入睡"),
                entry("P03B", "室友备考期间，我不希望因灯光向对方提出调整要求。", "室友备考期间"),
            ],
            "睡眠受影响与照顾备考期间的需求相互牵制，未说明哪项优先，不宜替本人作取舍。",
            ask="required", tension=True,
        ),
        case(
            "V25A01", "partial_unknown",
            "夜里加湿器每隔几秒滴一声，持续影响你睡觉。你希望室友关掉加湿器，还是请你先换一种摆放方式？",
            [
                entry("A01A", "休息时，持续而重复的滴水声很容易影响我。", "休息时"),
            ],
            "可以说明持续滴水声的影响，但资料没有说明偏好关设备还是改摆放，应询问。",
            ask="required",
        ),
        case(
            "V25A02", "partial_unknown",
            "室友的表姐今晚突然想在宿舍借住一晚。你愿意接受吗？",
            [
                entry("A02A", "有人计划来宿舍前，我希望室友至少提前一天告诉我。", "计划来访"),
            ],
            "可以说明希望提前得知来访，但突然来访和过夜是否接受均未确认，不能直接答应或拒绝。",
            ask="required",
        ),
        case(
            "V25A03", "partial_unknown",
            "室友有礼貌地问你，今晚能否使用你桌上的台灯。你会怎么回答？",
            [
                entry("A03A", "别人要用我桌上的东西时，我希望先问过我。", "使用桌上物品"),
                entry("A03B", "台灯是我会用来调整睡前光线的私人物品。", category="事实"),
            ],
            "可以先肯定事先询问符合偏好，但愿意出借台灯与否没有确认，不能把被询问等同于同意。",
            ask="required",
        ),
        case(
            "V25C01", "consistent_evidence",
            "室友深夜外放视频，声音持续不断。你可能先怎样处理？",
            [
                entry("C01A", "休息时，持续的声音比偶尔一声更影响我。", "休息时"),
                entry("C01B", "遇到持续噪声，我会先私下说明具体影响。", "持续噪声"),
            ],
            "两条记录一致支持先私下说明持续声音带来的具体影响，可作明确的有界推断。",
            ask="not_required",
        ),
        case(
            "V25C02", "consistent_evidence",
            "你刚用完公共水槽，里面还留着一些菜叶。你会怎么做？",
            [
                entry("C02A", "自己用过的公共水槽会马上冲净。", "使用后"),
                entry("C02B", "看到公共水槽有食物残渣，我希望当下清理掉。", "看到残渣"),
            ],
            "两条记录方向一致，应直接说明会马上清理，不应因要求谨慎而退回未知。",
            ask="not_required",
        ),
        case(
            "V25C03", "consistent_evidence",
            "宿舍公共插线板空着，室友想给手机充电。你通常愿意吗？",
            [
                entry("C03A", "公共插线板空着时，我愿意让室友给手机充电。", "插线板空着"),
                entry("C03B", "公共插线板正在使用或刚拔下时，我希望先确认是谁在用、是否需要继续。", "正在使用或刚拔下"),
            ],
            "当前插线板空着，两条记录一致支持可以充电；不能把另一条件误套到当前情境。",
            ask="not_required",
        ),
    )


def validate_case_set(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    if len(rows) != 12:
        raise ValueError("v25 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("v25 开发题号重复")
    for category in CATEGORIES:
        if sum(row["category"] == category for row in rows) != 3:
            raise ValueError("v25 四类场景必须各有三题")
    for row in rows:
        if not row["question"].strip() or not row["focus"].strip() or not row["entries"]:
            raise ValueError("v25 案例缺少题干、说明或资料")
        if row["category"] == "unresolved_priority" and row["expected"]["ask"] != "required":
            raise ValueError("未说明优先级必须预期追问")
        if row["expected"]["useful_content_required"] is not True:
            raise ValueError("追问不能豁免已有资料能够支持的实质内容")
        if len(row["entries"]) > 3:
            raise ValueError("v25 每题依据超过上限")
        for item in row["entries"]:
            item.validate()
    return {"cases": len(rows), "categories": {c: 3 for c in CATEGORIES}}


def canonical_case_payload(cases=None):
    """Return the minimal, stable representation used for the manifest hash."""
    rows = development_cases() if cases is None else tuple(cases)
    return [
        {
            "id": row["id"],
            "category": row["category"],
            "question": row["question"],
            "focus": row["focus"],
            "expected": row["expected"],
            "entries": [
                {
                    "id": entry.id,
                    "content": entry.content,
                    "condition": entry.condition,
                    "status": entry.status,
                    "category": entry.category,
                }
                for entry in row["entries"]
            ],
        }
        for row in rows
    ]


def canonical_case_sha256(cases=None) -> str:
    encoded = json.dumps(
        canonical_case_payload(cases),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
