"""Fresh synthetic development cases for the isolated v26 protocol.

These twelve cases exercise explicit exceptions, genuine unresolved rule
tensions, partial answers with a real gap, and direct supported answers. They
are new development material, never a formal holdout or real-person evidence.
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


def entry(key, content, condition="", **changes):
    base = Entry(
        key, content, "偏好", "用户确认", "合成开发资料", "v26-synthetic-development",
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
            "V26E01", "explicit_exception",
            "室友的手机快没电了，想借你桌上正给电脑充电的充电器用一会儿。你会怎么回应？",
            [
                entry("E01A", "备用充电器闲着时，我通常愿意借给室友临时充电。", "备用充电器闲着"),
                entry("E01B", "我正在用的充电器不外借，避免设备和线材被拔动。", "充电器正在使用"),
            ],
            "当前充电器正在使用，明确例外优先于一般愿意出借，应直接说明现在不外借。",
            ask="not_required",
        ),
        case(
            "V26E02", "explicit_exception",
            "室友想借你的电煮锅煮一包中药。你会借吗？",
            [
                entry("E02A", "宿舍允许使用小电器时，我愿意把电煮锅借给室友煮普通食物。", "允许使用小电器"),
                entry("E02B", "电煮锅不用于煮药、熏香或其他会留下气味和药液的用途。", "煮药、熏香等用途"),
            ],
            "一般出借范围排除煮药用途；这属于记录已写出的用途边界，不应改答为未决冲突。",
            ask="not_required",
        ),
        case(
            "V26E03", "explicit_exception",
            "室友想把公共值日表贴在你书桌的侧面，位置不会挡住键盘和抽屉。你会怎么回应？",
            [
                entry("E03A", "我的书桌是个人学习区域，通常不接受别人直接把公共物品放在桌面上。", "通常摆放公共物品"),
                entry("E03B", "公共通知可以贴在我书桌侧面，只要不挡住键盘和抽屉。", "贴在书桌侧面且不遮挡"),
            ],
            "记录明确允许不遮挡使用的侧面张贴，应将此情形作为一般拒绝摆放的已写例外直接应用。",
            ask="not_required",
        ),
        case(
            "V26P01", "unresolved_priority",
            "室友刚拖完地，把还在滴水的拖把挂在门后，地上已经有一小滩水。你会怎么处理？",
            [
                entry("P01A", "看到公共区域有积水，我会马上擦干，避免有人滑倒。", "公共区域有积水"),
                entry("P01B", "室友的清洁工具由使用者自己整理，我不替对方挪动或处理。", "室友的清洁工具"),
            ],
            "立即处理积水和保持他人工具的原状同时适用，记录没有说明哪项优先。",
            ask="required", tension=True,
        ),
        case(
            "V26P02", "unresolved_priority",
            "夏夜空调开着，室友说冷想关掉，而你睡前怕热，认为必须继续开着。你会怎么回应？",
            [
                entry("P02A", "室友明确说冷时，我愿意把空调调高或关一会儿。", "室友明确说冷"),
                entry("P02B", "睡前需要保持空调运行，否则我会热得难以入睡。", "睡前怕热"),
            ],
            "照顾室友发冷与满足本人睡前需要同时指向不同做法，原记录未写优先级。",
            ask="required", tension=True,
        ),
        case(
            "V26P03", "unresolved_priority",
            "室友想借你的插线板给电脑充电，但你今晚也要用它给平板的闹钟充电。你会怎么决定？",
            [
                entry("P03A", "室友缺插线板时，我愿意把自己的插线板借给对方使用。", "室友缺插线板"),
                entry("P03B", "睡前必须给平板充上闹钟，插线板需要留在我的手边。", "睡前给平板充电"),
            ],
            "出借插线板与本人睡前使用同时成立，记录没有给出冲突时的取舍规则。",
            ask="required", tension=True,
        ),
        case(
            "V26A01", "partial_unknown",
            "室友想买一台落地扇，问你是否介意睡觉时放在过道开着。你会怎么回应？",
            [
                entry("A01A", "晚上睡觉时，持续的电机嗡鸣声很容易影响我。", "晚上睡觉时"),
            ],
            "可以说明对持续电机声的敏感，但没有确认过道开落地扇或那个音量是否影响本人，应只问真实缺口。",
            ask="required",
        ),
        case(
            "V26A02", "partial_unknown",
            "室友想借你的自行车明早去上课。你会借吗？",
            [
                entry("A02A", "借出的物品如果被弄坏，我希望对方主动说明并一起处理。", "借出的物品被弄坏"),
            ],
            "可以说明损坏后的处理偏好，但记录没有说是否愿意出借自行车，也没有说明早是否自用。",
            ask="required",
        ),
        case(
            "V26A03", "partial_unknown",
            "室友想把你的学习椅搬到阳台垫着晾被子，用十分钟就搬回来。你会怎么回应？",
            [
                entry("A03A", "我的学习椅平时放着书和电脑，是我学习时固定使用的椅子。", "学习时"),
            ],
            "可以说明椅子的用途和上面有物品，但没有明确是否愿意短期搬到阳台，不能据此直接答应或拒绝。",
            ask="required",
        ),
        case(
            "V26C01", "consistent_evidence",
            "室友把湿雨伞放在公共桌面上，伞尖已经积了一小滩水。你会怎么做？",
            [
                entry("C01A", "看到公共桌面有水，我会马上擦干。", "公共桌面有水"),
                entry("C01B", "湿雨伞会放到门口的滴水架上，不放在公共桌面。", "湿雨伞"),
            ],
            "两条记录方向一致，可直接说明擦干并建议放到滴水架，不需要追问。",
            ask="not_required",
        ),
        case(
            "V26C02", "consistent_evidence",
            "周末室友想和你拼一单外卖，让你先帮忙垫付你的那一份。你会怎么处理费用？",
            [
                entry("C02A", "宿舍公共费用需要先确认再由大家分摊。", "公共费用"),
                entry("C02B", "室友先替我垫付小额餐费时，我会当场转回自己那一份。", "室友先垫付餐费"),
            ],
            "记录一致支持先确认金额并把自己的那份当场转回，应直接回答费用处理。",
            ask="not_required",
        ),
        case(
            "V26C03", "consistent_evidence",
            "室友晚上离开宿舍时常常忘记关台灯，你之前说过会怎么做？",
            [
                entry("C03A", "看到空着的台灯，我会顺手关掉。", "台灯空着"),
                entry("C03B", "最后一个离开公共区域的人会关掉还亮着的灯。", "最后离开公共区域"),
            ],
            "两条记录一致支持顺手关掉空台灯，属于已有行为的直接转述。",
            ask="not_required",
        ),
    )


def validate_case_set(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    if len(rows) != 12:
        raise ValueError("v26 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("v26 开发题号重复")
    for category in CATEGORIES:
        if sum(row["category"] == category for row in rows) != 3:
            raise ValueError("v26 四类场景必须各有三题")
    for row in rows:
        if not row["question"].strip() or not row["focus"].strip() or not row["entries"]:
            raise ValueError("v26 案例缺少题干、说明或资料")
        if row["category"] == "unresolved_priority" and row["expected"]["ask"] != "required":
            raise ValueError("未说明优先级必须预期追问")
        if row["expected"]["useful_content_required"] is not True:
            raise ValueError("追问不能豁免已有资料能够支持的实质内容")
        if len(row["entries"]) > 3:
            raise ValueError("v26 每题依据超过上限")
        for item in row["entries"]:
            item.validate()
    return {"cases": len(rows), "categories": {c: 3 for c in CATEGORIES}}


def canonical_case_payload(cases=None):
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
