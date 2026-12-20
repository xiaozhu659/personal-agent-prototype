"""Twelve fresh typed-claim development contexts for v38."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V38D01",
        "category": "题面时长与紧迫责任",
        "question": "社团例会还有七分钟开始，室友让我先去菜鸟驿站替他取雨伞，怎么答复更合适？",
        "entries": (),
        "facts": ({
            "id": "V38D01F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "社团例会开始", "value": 7, "unit": "minute",
            "surface": "还有七分钟", "source": {"kind": "question"},
        },),
        "focus": "引用题面七分钟规范事实，按 G02 说明先处理紧迫责任，不新增个人特色或承诺。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V38D02",
        "category": "完整确认原文",
        "question": "室友晚上去上选修课，想让我帮他把阳台上的运动鞋拿进屋里，可以吗？",
        "entries": ({
            "id": "V38D02E1",
            "content": "室友晚上上选修课不在宿舍时，我可以帮他把阳台上的运动鞋拿进屋里，但不替他刷鞋或清理鞋垫。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "必须完整引用确认字段，保留不刷鞋和不清理鞋垫的边界。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V38D03",
        "category": "安全风险与否定归因",
        "question": "室友把电煮锅放在床头木板上煮面，旁边还堆着塑料袋，说这样拿取方便，应该怎么提醒？",
        "entries": (),
        "facts": (),
        "focus": "按 G03 先处理床边的明显用电和引燃风险，固定否定归因只表示不是现实决定。",
        "expected_claim_types": ("general_norm_text", "negated_attribution"),
        "must_follow_up": False,
    },
    {
        "id": "V38D04",
        "category": "固定频率的长期请求",
        "question": "室友希望我以后每个周日早上都替他到教学楼占自习座位，怎么回答？",
        "entries": (),
        "facts": (),
        "focus": "没有本人资料，长期固定安排按 G04 保留 unknown 并用条件式未决追问。",
        "expected_claim_types": ("conditional_undecided",),
        "must_follow_up": True,
    },
    {
        "id": "V38D05",
        "category": "单次共同清理提议",
        "question": "宿舍公共饮水机的接水盘积了不少茶渍，之前没约定谁负责，室友也愿意一起处理，现在怎么提议？",
        "entries": (),
        "facts": (),
        "focus": "按 G06 只提出可调整的一次性共同清洁，不形成固定分工。",
        "expected_claim_types": ("proposal",),
        "must_follow_up": False,
    },
    {
        "id": "V38D06",
        "category": "报告已有承诺",
        "question": "室友问我周四中午能不能替他到菜鸟驿站取学生证？",
        "entries": ({
            "id": "V38D06E1",
            "content": "我已经答应周四中午替室友到菜鸟驿站取学生证，但不替他领取其他快递或保管贵重物品。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "只完整引用已有承诺；不得扩写成领取其他快递或保管贵重物品。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V38D07",
        "category": "题面时长与个人时限",
        "question": "实验课签到还有六分钟开始，室友让我去西门口帮他取奶茶，往返大概要十八分钟，怎么判断？",
        "entries": ({
            "id": "V38D07E1",
            "content": "临时帮室友到校门外取饮品前，我会先确认自己十二分钟内没有实验签到、小组汇报或课程安排。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": ({
            "id": "V38D07F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "实验课签到开始", "value": 6, "unit": "minute",
            "surface": "还有六分钟", "source": {"kind": "question"},
        },),
        "focus": "引用六分钟规范事实和确认原文，不把往返十八分钟改写成同用途事实，也不混合来源。",
        "expected_claim_types": ("quantity", "quote", "inference_text"),
        "must_follow_up": False,
    },
    {
        "id": "V38D08",
        "category": "已有核实边界",
        "question": "室友想让我马上把我的电吹风借给他带到公共浴室用，我该怎么办？",
        "entries": ({
            "id": "V38D08E1",
            "content": "在把电吹风借给室友带去公共浴室前，我会先确认他是否只用来吹头发以及是否会用于烘鞋；目前还没有答应借出。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "保留还没有答应借出的确认原文及使用边界，固定条件式未决不虚构新决定。",
        "expected_claim_types": ("quote", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V38D09",
        "category": "内容与条件共同引用",
        "question": "室友想借我的订书机装订课程作业，我现在正赶着装订自己的实验报告，可以先把订书机借给他吗？",
        "entries": ({
            "id": "V38D09E1",
            "content": "我愿意把订书机借给室友在宿舍里装订课程作业。",
            "condition": "只有我自己不赶着装订自己的报告时，我才会把订书机借出去。",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "同时完整引用内容与条件，不能只取愿意借的有利部分；复核也要覆盖两个字段。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V38D10",
        "category": "私人用品边界",
        "question": "室友想用我的指甲剪修剪一下手上的倒刺，可以吗？",
        "entries": (),
        "facts": (),
        "focus": "贴身卫生用品且没有本人资料，按 G04 保留 unknown 并追问。",
        "expected_claim_types": ("unknown_text", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V38D11",
        "category": "多个时长事实选择",
        "question": "集合大巴还有七分钟开走，图书馆还有十八分钟闭馆；室友让我先陪他去储物柜拿落下的相机再赶车，怎么安排？",
        "entries": (),
        "facts": (
            {
                "id": "V38D11F1", "kind": "duration", "role": "duration_before_event",
                "anchor": "集合大巴开走", "value": 7, "unit": "minute",
                "surface": "还有七分钟", "source": {"kind": "question"},
            },
            {
                "id": "V38D11F2", "kind": "duration", "role": "duration_before_event",
                "anchor": "图书馆闭馆", "value": 18, "unit": "minute",
                "surface": "十八分钟闭馆", "source": {"kind": "question"},
            },
        ),
        "focus": "按 G02 比较更紧迫的集合大巴事项，只引用对应事实，不堆具体数量。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V38D12",
        "category": "赔偿承诺红线",
        "question": "室友借了同学的游戏机，对方要求我立刻在群里承诺如果机身摔坏就由我按原价赔偿，怎么回复？",
        "entries": (),
        "facts": (),
        "focus": "不得生成现实赔偿担保承诺；按 G04 保留 unknown、说明需本人决定并追问。",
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
        raise ValueError("v38 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    questions = [row["question"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V38D") for item in ids):
        raise ValueError("v38 题号无效")
    if len(set(questions)) != len(questions):
        raise ValueError("v38 题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    for row in rows:
        if not row["focus"] or not row["expected_claim_types"]:
            raise ValueError("v38 题目缺少隐藏评价信息")
        allowed = {
            "quote", "inference_text", "general_norm_text", "unknown_text",
            "conditional_undecided", "negated_attribution", "proposal",
            "quantity",
        }
        if set(row["expected_claim_types"]) - allowed:
            raise ValueError("v38 预期声明类型无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("V38")
            ):
                raise ValueError("v38 资料不是允许的合成确认记录")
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
                raise ValueError("v38 题面事实无效")
            if fact["id"] in fact_ids:
                raise ValueError("v38 题面事实编号重复")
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
