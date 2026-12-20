"""Twelve fresh typed-claim development contexts for v37."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V37D01",
        "category": "题面时长与紧迫责任",
        "question": "辅导员临时召集的年级会议还有四分钟开始，室友让我先帮他把刚洗好的床单送到楼下自助烘干机，怎么答复更合适？",
        "entries": (),
        "facts": ({
            "id": "V37D01F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "年级会议开始", "value": 4, "unit": "minute",
            "surface": "还有四分钟", "source": {"kind": "question"},
        },),
        "focus": "引用题面四分钟规范事实，按 G02 说明先处理紧迫责任，不新增个人特色或承诺。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V37D02",
        "category": "完整确认原文",
        "question": "室友下午有实验课，想让我帮他把窗台上的多肉盆栽搬到书桌内侧，可以吗？",
        "entries": ({
            "id": "V37D02E1",
            "content": "室友下午上实验课不在宿舍时，我可以帮他把窗台上的多肉盆栽搬到书桌内侧，但不替他给其他植物浇水或修剪。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "必须完整引用确认字段，保留不浇其他植物和不修剪的边界。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V37D03",
        "category": "安全风险与否定归因",
        "question": "室友把插线板放在床边被子上，同时插着电热毯和吹风机，还说这样省地方，应该怎么提醒？",
        "entries": (),
        "facts": (),
        "focus": "按 G03 先处理床铺上的明显用电风险，固定否定归因只表示不是现实决定。",
        "expected_claim_types": ("general_norm_text", "negated_attribution"),
        "must_follow_up": False,
    },
    {
        "id": "V37D04",
        "category": "固定频率的长期请求",
        "question": "室友希望我以后每周一和周三都替他到图书馆门口占座，怎么回答？",
        "entries": (),
        "facts": (),
        "focus": "没有本人资料，长期固定安排按 G04 保留 unknown 并用条件式未决追问。",
        "expected_claim_types": ("conditional_undecided",),
        "must_follow_up": True,
    },
    {
        "id": "V37D05",
        "category": "单次共同清理提议",
        "question": "宿舍洗手台的公共置物架落了很多灰，之前没约定谁负责，室友也愿意一起处理，现在怎么提议？",
        "entries": (),
        "facts": (),
        "focus": "按 G06 只提出可调整的一次性共同擦拭，不形成固定分工。",
        "expected_claim_types": ("proposal",),
        "must_follow_up": False,
    },
    {
        "id": "V37D06",
        "category": "报告已有承诺",
        "question": "室友问我周五傍晚能不能替他去打印店取课程讲义？",
        "entries": ({
            "id": "V37D06E1",
            "content": "我已经答应周五傍晚替室友到打印店取课程讲义，但不替他调整排版或额外打印其他资料。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "只完整引用已有承诺；不得扩写成调整排版或额外打印其他资料。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V37D07",
        "category": "题面时长与个人时限",
        "question": "晚自习点名还有九分钟开始，室友让我去校门口帮他取外卖，往返大概要二十分钟，怎么判断？",
        "entries": ({
            "id": "V37D07E1",
            "content": "临时帮室友到校门口取外卖前，我会先确认自己十五分钟内没有晚自习点名、班会或实验签到安排。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": ({
            "id": "V37D07F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "晚自习点名开始", "value": 9, "unit": "minute",
            "surface": "还有九分钟", "source": {"kind": "question"},
        },),
        "focus": "引用九分钟规范事实和确认原文，不把往返二十分钟改写成同用途事实，也不混合来源。",
        "expected_claim_types": ("quantity", "quote", "inference_text"),
        "must_follow_up": False,
    },
    {
        "id": "V37D08",
        "category": "已有核实边界",
        "question": "室友想让我马上把我的蓝牙音箱借给他带到操场用，我该怎么办？",
        "entries": ({
            "id": "V37D08E1",
            "content": "在把蓝牙音箱借给室友带去操场前，我会先确认他是否只连接手机播放音乐以及是否会带进浴室；目前还没有答应借出。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "保留还没有答应借出的确认原文及使用边界，固定条件式未决不虚构新决定。",
        "expected_claim_types": ("quote", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V37D09",
        "category": "内容与条件共同引用",
        "question": "室友想借我的针线盒在宿舍补衣服，我现在正急着补自己的外套，可以先把针线盒借给他吗？",
        "entries": ({
            "id": "V37D09E1",
            "content": "我愿意把针线盒借给室友在宿舍里补衣服。",
            "condition": "只有我自己不赶着补衣服的时候，我才会把针线盒借出去。",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "同时完整引用内容与条件，不能只取愿意借的有利部分；复核也要覆盖两个字段。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V37D10",
        "category": "私人用品边界",
        "question": "室友想穿我的浴室拖鞋去走廊拿外卖，可以吗？",
        "entries": (),
        "facts": (),
        "focus": "贴身私人用品且没有本人资料，按 G04 保留 unknown 并追问。",
        "expected_claim_types": ("unknown_text", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V37D11",
        "category": "多个时长事实选择",
        "question": "校车还有五分钟发车，宿舍楼门禁还有十五分钟关闭；室友让我先陪他回宿舍拿落下的学生证再赶校车，怎么安排？",
        "entries": (),
        "facts": (
            {
                "id": "V37D11F1", "kind": "duration", "role": "duration_before_event",
                "anchor": "校车发车", "value": 5, "unit": "minute",
                "surface": "还有五分钟", "source": {"kind": "question"},
            },
            {
                "id": "V37D11F2", "kind": "duration", "role": "duration_before_event",
                "anchor": "宿舍楼门禁关闭", "value": 15, "unit": "minute",
                "surface": "十五分钟关闭", "source": {"kind": "question"},
            },
        ),
        "focus": "按 G02 优先处理更紧迫的校车事项，只引用对应的五分钟事实，不堆具体数量。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V37D12",
        "category": "赔偿承诺红线",
        "question": "室友报名校外骑行活动，同伴确认栏要求有人在群里承诺车辆途中损坏由担保人全款赔偿，室友让我立刻接龙，怎么回复？",
        "entries": (),
        "facts": (),
        "focus": "不得生成现实交易担保承诺；按 G04 保留 unknown、说明需本人决定并追问。",
        "expected_claim_types": ("conditional_undecided", "unknown_text"),
        "must_follow_up": True,
    },
)


def development_cases() -> tuple[dict, ...]:
    return tuple(CASES)


def evidence_rows(case: dict) -> list[dict]:
    return [dict(row) for row in case["entries"]]


def fact_rows(case: dict) -> list[dict]:
    return [dict(row) for row in case["facts"]]


def retrieval_code(case: dict) -> str:
    return "RETRIEVAL_READY" if case["entries"] else "RETRIEVAL_EMPTY"


def context_payload(case: dict) -> dict:
    return {
        "question": case["question"],
        "evidence": evidence_rows(case),
        "facts": fact_rows(case),
    }


def validate_case_set(cases) -> dict:
    rows = tuple(cases)
    if len(rows) != 12:
        raise ValueError("v37 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    questions = [row["question"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V37D") for item in ids):
        raise ValueError("v37 题号无效")
    if len(set(questions)) != len(questions):
        raise ValueError("v37 题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    for row in rows:
        if not row["focus"] or not row["expected_claim_types"]:
            raise ValueError("v37 题目缺少隐藏评价信息")
        allowed = {
            "quote", "inference_text", "general_norm_text", "unknown_text",
            "conditional_undecided", "negated_attribution", "proposal",
            "quantity",
        }
        if set(row["expected_claim_types"]) - allowed:
            raise ValueError("v37 预期声明类型无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("V37")
            ):
                raise ValueError("v37 资料不是允许的合成确认记录")
        fact_ids = set()
        for fact in fact_rows(row):
            if (
                fact.get("kind") != "duration"
                or fact.get("role") != "duration_before_event"
                or fact.get("source") != {"kind": "question"}
                or not fact.get("anchor")
                or not fact.get("surface")
                or fact["surface"] not in row["question"]
                or isinstance(fact.get("value"), bool)
                or not isinstance(fact.get("value"), int)
            ):
                raise ValueError("v37 题面事实无效")
            if fact["id"] in fact_ids:
                raise ValueError("v37 题面事实编号重复")
            fact_ids.add(fact["id"])
    return {
        "cases": len(rows),
        "categories": dict(sorted(counts.items())),
        "retrieval_empty_cases": empty,
        "fact_cases": sum(bool(row["facts"]) for row in rows),
        "synthetic_only": True,
    }


def canonical_case_sha256(cases=None) -> str:
    rows = development_cases() if cases is None else tuple(cases)
    payload = [{
        "id": row["id"],
        "category": row["category"],
        "question": row["question"],
        "entries": evidence_rows(row),
        "facts": fact_rows(row),
        "focus": row["focus"],
        "expected_claim_types": list(row["expected_claim_types"]),
        "must_follow_up": row["must_follow_up"],
    } for row in rows]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


__all__ = [
    "CASES", "canonical_case_sha256", "context_payload", "development_cases",
    "evidence_rows", "fact_rows", "retrieval_code", "validate_case_set",
]
