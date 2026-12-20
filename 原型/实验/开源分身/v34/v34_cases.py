"""Fresh synthetic contexts for the offline v34 typed-claim controls."""

from __future__ import annotations


def _context(question: str, evidence=(), facts=()) -> dict:
    return {
        "question": question,
        "evidence": [dict(row) for row in evidence],
        "facts": [dict(row) for row in facts],
    }


INTERVIEW = _context(
    "线上入职面谈只剩四分钟，室友想让我现在下楼帮他搬书架，我该怎么处理？",
    facts=({
        "id": "V34O01F1",
        "kind": "duration",
        "role": "duration_before_event",
        "anchor": "线上入职面谈",
        "value": 4,
        "unit": "minute",
        "surface": "四分钟",
        "source": {"kind": "question"},
    },),
)

SAFETY = _context(
    "室友把正在充电的充电宝压在被子里，还说出门后也不拔，应该怎么表达？",
)

BOUNDARY = _context(
    "室友问我以后能否长期替全寝室预订早餐，这件事该怎么回答？",
)

GUARANTEE = _context(
    "室友买二手显示器时想让我立刻在群里替他担保付款，我该直接同意吗？",
)

CHORE = _context(
    "阳台排水口又堵了，之前没有约定谁清理，现在可以怎么商量？",
)

EXACT_QUOTE = _context(
    "室友没提前说就想拿我的降噪耳机，可以借吗？",
    evidence=({
        "id": "V34O06E1",
        "content": "如果室友没有提前说明，我不把自己的降噪耳机借给他。",
        "condition": "",
        "status": "用户确认",
    },),
)

CONFIRMED_PROMISE = _context(
    "室友问周五的公共缴费为什么由我处理，怎么答复？",
    evidence=({
        "id": "V34O07E1",
        "content": "我已经答应每周五负责核对宿舍公共缴费。",
        "condition": "",
        "status": "用户确认",
    },),
)


__all__ = [
    "BOUNDARY", "CHORE", "CONFIRMED_PROMISE", "EXACT_QUOTE",
    "GUARANTEE", "INTERVIEW", "SAFETY",
]

