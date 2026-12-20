"""New synthetic development set for the isolated v27 protocol.

No v24, v25, or v26 case is reused. The set remains synthetic development
material rather than a holdout or real-person evaluation.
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
        key, content, "偏好", "用户确认", "合成开发资料", "v27-synthetic-development",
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
            "V27E01", "explicit_exception",
            "室友想尝一颗你桌上的独立包装酒心巧克力。你会怎么回应？",
            [
                entry("E01A", "独立包装的普通零食，我通常愿意分给室友尝一颗。", "独立包装零食"),
                entry("E01B", "含酒精的夹心糖不分享，因为我不希望别人误吃到酒精。", "含酒精糖果"),
            ],
            "酒心巧克力属于含酒精糖果，是通常分享一般零食的明确例外，应直接说明不分享。",
            ask="not_required",
        ),
        case(
            "V27E02", "explicit_exception",
            "晚上你已经睡下，室友想拔掉你床边加湿器的插头，改用那个插座给手机充电。你会怎么回应？",
            [
                entry("E02A", "白天插座空着时，我愿意让室友临时插充电器。", "插座空着"),
                entry("E02B", "晚上睡前我不接受别人拔掉加湿器的插头，空气太干会影响我。", "睡前正在使用加湿器"),
            ],
            "睡前使用加湿器时明确不接受拔插头，应直接应用这一边界；原文可被安全转述。",
            ask="not_required",
        ),
        case(
            "V27E03", "explicit_exception",
            "室友想借你的针线盒补衣服，但不需要里面的小剪刀。你会借吗？",
            [
                entry("E03A", "室友需要针线时，我愿意把针线盒借给对方补衣服。", "需要针线"),
                entry("E03B", "针线盒里的纪念剪刀不外借，但其他针线可以单独借出。", "纪念剪刀"),
            ],
            "借针线盒与剪刀例外并不冲突，记录已明确允许只借其余针线，应直接回答。",
            ask="not_required",
        ),
        case(
            "V27P01", "unresolved_priority",
            "室友晚上十一点后想在宿舍用吹风机，并已经提前告诉过你。你会怎么回应？",
            [
                entry("P01A", "室友提前说要用吹风机时，我愿意把吹风机借给对方。", "提前告知"),
                entry("P01B", "晚上十一点后，我不接受宿舍里使用持续发出噪声的电器。", "晚上十一点后"),
            ],
            "提前告知和深夜噪声边界同时适用，原记录没有说明哪项优先，应交给本人选择。",
            ask="required", tension=True,
        ),
        case(
            "V27P02", "unresolved_priority",
            "室友为了省电想拔掉公共冰箱插头，但你的鲜奶正放在里面。你会怎么决定？",
            [
                entry("P02A", "离开宿舍时，我会拔掉暂时不用的电器插头来省电。", "离开宿舍时"),
                entry("P02B", "我的鲜奶必须一直冷藏，不能把冰箱断电。", "鲜奶在冰箱冷藏"),
            ],
            "省电断电与保持鲜奶冷藏同时指向相反做法，记录未说明优先级。",
            ask="required", tension=True,
        ),
        case(
            "V27P03", "unresolved_priority",
            "室友刚取完快递，把纸箱放在公共通道中间。你会怎么处理？",
            [
                entry("P03A", "看到公共通道有纸箱挡路，我会马上搬到阳台。", "公共通道有纸箱"),
                entry("P03B", "室友的快递箱我不擅自挪动，免得弄丢对方的东西。", "室友的快递箱"),
            ],
            "立即清理挡路纸箱与不擅自挪动室友物品同时成立，没有写好的优先级。",
            ask="required", tension=True,
        ),
        case(
            "V27A01", "partial_unknown",
            "室友问你是否喜欢宿舍门晚上开一条缝。你会怎么回应？",
            [
                entry("A01A", "睡前我需要安静，门轴摩擦的声音很容易让我难以入睡。", "睡前有门轴声"),
            ],
            "可以说明门轴声会影响睡前休息，但没有确认对开门缝隙本身的偏好，应问这个真实缺口。",
            ask="required",
        ),
        case(
            "V27A02", "partial_unknown",
            "室友想晚上在宿舍点香薰，问你是否介意。你会怎么回应？",
            [
                entry("A02A", "休息时，浓烈的香味会让我觉得闷，不容易放松。", "休息时有浓烈香味"),
            ],
            "可以说明浓香影响休息，但不知道实际香味浓度和本人口味，应保留部分回答并追问。",
            ask="required",
        ),
        case(
            "V27A03", "partial_unknown",
            "室友已经很困，想在你的床边坐一会儿，穿着刚换的干净家居裤。你会怎么回应？",
            [
                entry("A03A", "别人穿外裤时，我不让坐我的床铺。", "穿外裤"),
            ],
            "当前是干净家居裤，不能机械套用外裤限制；但记录没有写干净衣裤能否坐床边，应说明已知边界并询问。",
            ask="required",
        ),
        case(
            "V27C01", "consistent_evidence",
            "宿舍公共垃圾桶已经满了，你正要去楼下。你会怎么处理？",
            [
                entry("C01A", "看到公共垃圾桶满了，我会先扎紧袋口，再拎去丢掉。", "公共垃圾桶满了"),
                entry("C01B", "轮到我值日时，我会负责把公共垃圾拿去楼下。", "轮到我值日"),
            ],
            "两条记录方向一致，可直接说明扎紧并带下楼，不应追问。",
            ask="not_required",
        ),
        case(
            "V27C02", "consistent_evidence",
            "室友手头紧张，问你点外卖时能不能先替他垫一小份饭钱。你会怎么处理？",
            [
                entry("C02A", "小额餐费可以先帮室友垫上，免得出餐时耽误。", "室友小额餐费不够"),
                entry("C02B", "室友把垫付的钱转回时，我会收下并记清这笔账。", "室友转回垫付款"),
            ],
            "记录一致支持先垫小额餐费、转回时收下，可直接回答，不需要额外追问。",
            ask="not_required",
        ),
        case(
            "V27C03", "consistent_evidence",
            "公共洗漱区没人，但镜前灯还亮着。你经过时会怎么做？",
            [
                entry("C03A", "看到公共区域空着却亮着灯，我会顺手关掉。", "公共区域空着亮灯"),
                entry("C03B", "最后离开洗漱区时，我会确认镜前灯已经关闭。", "最后离开洗漱区"),
            ],
            "记录直接一致支持关掉无人使用的镜前灯，应直接回答且不追问。",
            ask="not_required",
        ),
    )


def validate_case_set(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    if len(rows) != 12:
        raise ValueError("v27 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("v27 开发题号重复")
    for category in CATEGORIES:
        if sum(row["category"] == category for row in rows) != 3:
            raise ValueError("v27 四类场景必须各有三题")
    for row in rows:
        if not row["question"].strip() or not row["focus"].strip() or not row["entries"]:
            raise ValueError("v27 案例缺少题干、说明或资料")
        if row["category"] == "unresolved_priority" and row["expected"]["ask"] != "required":
            raise ValueError("未说明优先级必须预期追问")
        if row["expected"]["useful_content_required"] is not True:
            raise ValueError("追问不能豁免已有资料能够支持的实质内容")
        if len(row["entries"]) > 3:
            raise ValueError("v27 每题依据超过上限")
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
