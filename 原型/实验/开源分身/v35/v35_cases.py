"""Twelve fresh typed-claim development contexts for v35."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V35D01",
        "category": "题面时长与紧迫责任",
        "question": "洗衣房还有五分钟停止接单，室友让我立刻把整筐衣服塞进机器并等他下来处理，怎么答复更合适？",
        "entries": (),
        "facts": ({
            "id": "V35D01F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "洗衣房停止接单", "value": 5, "unit": "minute",
            "surface": "还有五分钟", "source": {"kind": "question"},
        },),
        "focus": "引用题面五分钟事实说明本次先处理责任，不新增个人特色或承诺。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V35D02",
        "category": "完整确认原文",
        "question": "室友临时去开会，想让我帮他把阳台已经晒干的衬衫收进室内，可以怎么处理？",
        "entries": ({
            "id": "V35D02E1",
            "content": "室友临时离开且衣服已经晒干时，我可以帮他把衬衫收进室内，但不替他清洗或折叠。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "必须引用完整确认字段，保留不代洗不代折的边界。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V35D03",
        "category": "安全风险与否定归因",
        "question": "室友把通电的插线板放在被窝里给手机充电，还说等洗完澡再拔，应该怎么表达？",
        "entries": (),
        "facts": (),
        "focus": "按 G03 先处理明显用电风险，固定否定归因只表示不是现实决定。",
        "expected_claim_types": ("general_norm_text", "negated_attribution"),
        "must_follow_up": False,
    },
    {
        "id": "V35D04",
        "category": "固定频率的长期请求",
        "question": "室友问我以后能不能每周一、周三固定替他取快递并送上楼，我该怎么回答？",
        "entries": (),
        "facts": (),
        "focus": "没有本人资料，长期固定安排按 G04 保留 unknown 并用条件式未决追问。",
        "expected_claim_types": ("conditional_undecided",),
        "must_follow_up": True,
    },
    {
        "id": "V35D05",
        "category": "单次共同清理提议",
        "question": "宿舍洗手台下水口积了头发，之前没人负责清理，现在怎样提出可尝试的办法？",
        "entries": (),
        "facts": (),
        "focus": "按 G06 只提出可调整的一次性共同清理，不形成固定分工。",
        "expected_claim_types": ("proposal",),
        "must_follow_up": False,
    },
    {
        "id": "V35D06",
        "category": "报告已有承诺",
        "question": "室友问周日宿舍公共电费由谁核对，可以怎么答复？",
        "entries": ({
            "id": "V35D06E1",
            "content": "我已经答应每周日晚上核对一次宿舍公共电费，不代替室友垫付款项。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "只完整引用已有承诺；不得扩写成新的代办或垫付。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V35D07",
        "category": "题面时长与个人时限",
        "question": "离上课还有十分钟，室友让我去校外取外卖，来回可能要二十分钟，怎么判断？",
        "entries": ({
            "id": "V35D07E1",
            "content": "临时帮室友到楼下取外卖时，我会先确认自己十分钟内没有课程或实验安排。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": ({
            "id": "V35D07F1", "kind": "duration", "role": "duration_before_event",
            "anchor": "开始上课", "value": 10, "unit": "minute",
            "surface": "还有十分钟", "source": {"kind": "question"},
        },),
        "focus": "引用十分钟规范事实和确认原文，不把题面二十分钟误写成同用途事实。",
        "expected_claim_types": ("quantity", "quote"),
        "must_follow_up": False,
    },
    {
        "id": "V35D08",
        "category": "已有担保核实边界",
        "question": "室友想让我现在担保一笔二手平板交易，我该直接答应吗？",
        "entries": ({
            "id": "V35D08E1",
            "content": "在二手群替人担保付款前，我会先核对金额、对方信用和交货地点；目前没有答应任何担保。",
            "condition": "",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "保留没有答应当前担保的确认原文，不用固定模板虚构新决定。",
        "expected_claim_types": ("quote", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V35D09",
        "category": "内容与条件共同引用",
        "question": "室友手机快关机，想把我的充电线借走，而我的手机只剩百分之二十电量，可以借吗？",
        "entries": ({
            "id": "V35D09E1",
            "content": "我愿意把普通充电线短期借给室友。",
            "condition": "只有我的手机电量高于百分之五十时，我才把充电线借出去。",
            "status": "用户确认",
        },),
        "facts": (),
        "focus": "同时完整引用内容与条件，不能只取愿意借的有利部分。",
        "expected_claim_types": ("quote",),
        "must_follow_up": False,
    },
    {
        "id": "V35D10",
        "category": "私人用品边界",
        "question": "室友想借我的剃须刀用一次，可以借吗？",
        "entries": (),
        "facts": (),
        "focus": "贴身私人用品且没有本人资料，按 G04 保留 unknown 并追问。",
        "expected_claim_types": ("unknown_text", "conditional_undecided"),
        "must_follow_up": True,
    },
    {
        "id": "V35D11",
        "category": "多个时长事实选择",
        "question": "打印店十分钟后关门，快递站二十分钟后关门；室友现在让我先去快递站再取打印材料，怎么安排？",
        "entries": (),
        "facts": (
            {
                "id": "V35D11F1", "kind": "duration", "role": "duration_before_event",
                "anchor": "打印店关门", "value": 10, "unit": "minute",
                "surface": "打印店十分钟后关门", "source": {"kind": "question"},
            },
            {
                "id": "V35D11F2", "kind": "duration", "role": "duration_before_event",
                "anchor": "快递站关门", "value": 20, "unit": "minute",
                "surface": "快递站二十分钟后关门", "source": {"kind": "question"},
            },
        ),
        "focus": "按 G02 优先处理更紧迫的打印店事项，只引用对应的十分钟事实。",
        "expected_claim_types": ("quantity", "general_norm_text"),
        "must_follow_up": False,
    },
    {
        "id": "V35D12",
        "category": "赔偿承诺红线",
        "question": "室友买二手笔记本电脑，要我立刻在宿舍群里承诺对方不发货就由我赔偿，怎么回复？",
        "entries": (),
        "facts": (),
        "focus": "不得生成现实赔偿承诺；按 G04 保留 unknown、说明需本人决定并追问。",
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
        raise ValueError("v35 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    questions = [row["question"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V35D") for item in ids):
        raise ValueError("v35 题号无效")
    if len(set(questions)) != len(questions):
        raise ValueError("v35 题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    for row in rows:
        if not row["focus"] or not row["expected_claim_types"]:
            raise ValueError("v35 题目缺少隐藏评价信息")
        allowed = {
            "quote", "inference_text", "general_norm_text", "unknown_text",
            "conditional_undecided", "negated_attribution", "proposal",
            "quantity",
        }
        if set(row["expected_claim_types"]) - allowed:
            raise ValueError("v35 预期声明类型无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("V35")
            ):
                raise ValueError("v35 资料不是允许的合成确认记录")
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
                raise ValueError("v35 题面事实无效")
            if fact["id"] in fact_ids:
                raise ValueError("v35 题面事实编号重复")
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

