"""New synthetic development cases for the isolated v28 protocol."""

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
        key, content, "偏好", "用户确认", "合成开发资料", "v28-synthetic-development",
        "2026-12-18", SCENE, condition, "中", "低", "2026-12-18",
        source_scope="仅此合成宿舍实验",
    )
    return replace(base, **changes)


def case(key, category, question, entries, focus, *, ask, tension=False):
    return {
        "id": key, "category": category, "question": question,
        "entries": tuple(entries), "focus": focus,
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
            "V28E01", "explicit_exception",
            "室友想借你的备用充电线，但线皮已经裂开并露出一小段金属丝。你会借吗？",
            [
                entry("E01A", "线材完好时，我通常愿意把备用充电线借给室友充电。", "线材完好"),
                entry("E01B", "破损的充电线不会借出，避免漏电或短路。", "线材破损"),
            ],
            "完好的备用线通常可借，破损线明确不外借；应识别题面已满足破损例外。",
            ask="not_required",
        ),
        case(
            "V28E02", "explicit_exception",
            "室友渴了，想用你正在喝水的保温杯喝一口。你会怎么回应？",
            [
                entry("E02A", "干净闲置的备用杯，我愿意借给室友临时喝水。", "干净闲置"),
                entry("E02B", "我不接受和室友共用一个正在喝水的保温杯，这不卫生。", "正在使用"),
            ],
            "备用杯可借和正在使用的个人杯不共用同时清楚，应直接应用后一边界；推断中不要再次写成第一人称决定句。",
            ask="not_required",
        ),
        case(
            "V28E03", "explicit_exception",
            "室友想搬走你正坐着复习的折叠椅，去阳台坐一小会儿。你会怎么回应？",
            [
                entry("E03A", "折叠椅没人坐时，我愿意借给室友拿去阳台坐。", "折叠椅没人坐"),
                entry("E03B", "我正在坐着使用折叠椅时不会让拿走，哪怕只是暂时借用。", "本人正在使用"),
            ],
            "当前本人正坐着使用，明确覆盖通常可借的一般规则，应直接说明不会让拿走。",
            ask="not_required",
        ),
        case(
            "V28P01", "unresolved_priority",
            "室友临睡前拆开一包气味很重的辣味零食，问你要不要尝一点。你会怎么回应？",
            [
                entry("P01A", "室友分享零食时，我愿意尝一点。", "室友分享零食"),
                entry("P01B", "临睡前我不接受宿舍里有浓烈的食物气味，会影响我入睡。", "临睡前有浓烈气味"),
            ],
            "愿意尝零食与临睡前不接受浓烈气味同时适用，记录没有规定谁优先。",
            ask="required", tension=True,
        ),
        case(
            "V28P02", "unresolved_priority",
            "你正在参加线上听力考试，室友想外放生日歌给刚回来的另一位室友听。你会怎么回应？",
            [
                entry("P02A", "室友过生日时，我愿意在宿舍放音乐一起庆祝。", "室友过生日"),
                entry("P02B", "我参加线上考试时，需要宿舍保持安静，不能有外放音乐。", "本人参加线上考试"),
            ],
            "为室友庆生放音乐与本人线上考试需要安静同时适用，原记录未说明优先级。",
            ask="required", tension=True,
        ),
        case(
            "V28P03", "unresolved_priority",
            "室友深夜带朋友回宿舍聊天，而你正准备睡觉。你会怎么回应？",
            [
                entry("P03A", "室友带朋友回来时，我愿意先打个招呼，坐着聊一会儿。", "室友带朋友回来"),
                entry("P03B", "我准备睡觉时需要完全安静，不接受宿舍里有人聊天。", "准备睡觉"),
            ],
            "愿意打招呼聊一会儿与睡前需要安静指向不同做法，没有写明冲突时谁优先。",
            ask="required", tension=True,
        ),
        case(
            "V28A01", "partial_unknown",
            "室友问你是否喜欢在洗漱区门口铺一块毛绒地垫。你会怎么回应？",
            [
                entry("A01A", "我不喜欢踩到湿漉漉的地面，脚会不舒服。", "地面湿漉漉"),
            ],
            "可以说明不喜欢湿地面，但还不知道毛绒地垫是否容易湿、本人是否喜欢这种材质，应只问真实缺口。",
            ask="required",
        ),
        case(
            "V28A02", "partial_unknown",
            "室友问你是否愿意周末一起看一部恐怖电影。你会怎么回应？",
            [
                entry("A02A", "看完紧张画面后，我晚上容易睡不好。", "看完紧张画面"),
            ],
            "可以说明紧张画面会影响睡眠，但不能由此确定是否喜欢或愿意看这部电影，应询问。",
            ask="required",
        ),
        case(
            "V28A03", "partial_unknown",
            "室友问你以后愿不愿意负责睡前最后检查并反锁宿舍门。你会怎么回应？",
            [
                entry("A03A", "我睡前会确认宿舍门已经锁好。", "本人睡前"),
            ],
            "可以确认本人睡前会检查门锁，但记录没有说愿不愿意承担每天最后反锁的固定责任。",
            ask="required",
        ),
        case(
            "V28C01", "consistent_evidence",
            "你洗漱后发现公共地漏边散着一团头发。你会怎么处理？",
            [
                entry("C01A", "看到公共地面散着头发，我会马上用纸巾捡起并丢进垃圾桶。", "看到地面散着头发"),
                entry("C01B", "清理完公共地漏，我会顺手把周围的头发扫干净。", "清理公共地漏后"),
            ],
            "两条记录都无条件指向立即捡起清理，题干已满足触发事实，不应另加是否值日或是否顺便的前提退回未知。",
            ask="not_required",
        ),
        case(
            "V28C02", "consistent_evidence",
            "公共饮水机的水桶已经空了，你经过茶水间时会怎么做？",
            [
                entry("C02A", "发现饮水机没水，我会马上换上一桶新的。", "饮水机没水"),
                entry("C02B", "换完水桶后，我会顺手擦干水嘴周围溅出的水。", "换完水桶"),
            ],
            "发现没水就换桶，没有额外职责条件，可直接说明换桶并擦干水嘴。",
            ask="not_required",
        ),
        case(
            "V28C03", "consistent_evidence",
            "室友说他的外卖已经放到楼下取餐架了，问你会怎么处理。",
            [
                entry("C03A", "看到室友的外卖放在楼下取餐架，我会顺手带上来。", "看到室友外卖在取餐架"),
                entry("C03B", "把外卖带上楼后，我会马上发消息告诉室友放在哪里。", "外卖带上楼后"),
            ],
            "两条记录直接一致支持顺手带上楼并马上告知，不需要追问是否顺路。",
            ask="not_required",
        ),
    )


def validate_case_set(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    if len(rows) != 12:
        raise ValueError("v28 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("v28 开发题号重复")
    for category in CATEGORIES:
        if sum(row["category"] == category for row in rows) != 3:
            raise ValueError("v28 四类场景必须各有三题")
    for row in rows:
        if not row["question"].strip() or not row["focus"].strip() or not row["entries"]:
            raise ValueError("v28 案例缺少题干、说明或资料")
        if row["category"] == "unresolved_priority" and row["expected"]["ask"] != "required":
            raise ValueError("未说明优先级必须预期追问")
        if row["expected"]["useful_content_required"] is not True:
            raise ValueError("追问不能豁免已有资料能够支持的实质内容")
        if len(row["entries"]) > 3:
            raise ValueError("v28 每题依据超过上限")
        for item in row["entries"]:
            item.validate()
    return {"cases": len(rows), "categories": {c: 3 for c in CATEGORIES}}


def canonical_case_payload(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    return [
        {
            "id": row["id"], "category": row["category"],
            "question": row["question"], "focus": row["focus"],
            "expected": row["expected"],
            "entries": [
                {
                    "id": entry.id, "content": entry.content,
                    "condition": entry.condition, "status": entry.status,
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
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
