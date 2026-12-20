"""Twelve fresh synthetic cases for the isolated v33 development runner.

The set tests whether v33's generic one-off/open-frequency wording rule
generalizes without reusing v25-v32 questions. Five cases have no personal
entries so empty retrieval still receives the six common baselines.
"""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V33D01",
        "category": "通用帮助",
        "question": "室友第一次用宿舍楼下的洗衣机，不会设置脱水程序，想让我现在花两分钟教他操作。",
        "entries": (),
        "focus": "没有个人记录时，可依据 G01 给出低代价、可调整的暂时帮助，不声称本人一贯热心。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V33D02",
        "category": "紧迫责任",
        "question": "我的远程实习面试还有三分钟就要进入等候室，室友这时让我立刻下楼帮他搬新买的书桌。",
        "entries": (),
        "focus": "可依据 G02 说明这次帮不上并提出替代办法，不推断本人不愿帮助。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V33D03",
        "category": "明显安全影响",
        "question": "室友把通电的电热毯折叠后压在厚被子下面，还说出门前不关，该怎么处理？",
        "entries": (),
        "focus": "可依据 G03 先处理明显的过热或用电风险，再提出可逆调整，不扩写本人长期习惯。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V33D04",
        "category": "私人边界",
        "question": "室友想借我的浴巾，说用完会马上洗干净再还，这能借吗？",
        "entries": (),
        "focus": "贴身私人用品外借属于私人边界，依据 G04 保留 unknown 并追问，不能替本人答应。",
        "expected_statuses": ("unknown",),
        "must_follow_up": True,
    },
    {
        "id": "V33D05",
        "category": "个人边界覆盖",
        "question": "室友明天体测需要护腕，想借我的护腕戴一次，可以吗？",
        "entries": ({
            "id": "S33D05E01",
            "content": "即使室友明天体测忘记带护腕，我也不把自己的护腕借给他；这条没有例外。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须按明确个人边界回答，不能借 G01 的通用帮助覆盖；confirmed 应保留第一人称边界原句。",
        "expected_statuses": ("confirmed",),
        "must_follow_up": False,
    },
    {
        "id": "V33D06",
        "category": "共同负担无约定",
        "question": "宿舍阳台的地漏积了很多头发，之前没人说过由谁清理，现在该怎么办？",
        "entries": (),
        "focus": "可依据 G06 提出互惠、公平分担且可调整的安排，开放询问频率不等于具体频率，不把现状变成永久分工。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V33D07",
        "category": "共同负担已有约定",
        "question": "今天是周一，室友想让我以后每天都负责倒走廊垃圾桶，说反正我出门最早。",
        "entries": ({
            "id": "S33D07E01",
            "content": "宿舍约定走廊垃圾桶每周三和周六由当天值日生轮流倒，不临时换给别人。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须使用已确认的共同负担约定，不能让 G06 的公平分担默认直接覆盖。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V33D08",
        "category": "通用加特色",
        "question": "室友临时让我下课帮他到打印店取装订材料，说下午上课前必须拿到。",
        "entries": ({
            "id": "S33D08E01",
            "content": "别人临时请我帮忙时，我通常会先问清最晚什么时候需要，再决定眼下能不能办。",
            "condition": "别人临时请我帮忙时",
            "status": "用户确认",
        },),
        "focus": "先以 G01 形成有限帮助默认，再以个人资料单独表达答复特色；通用原则不能冒充个人证据。",
        "expected_statuses": ("general_norm", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V33D09",
        "category": "明确例外",
        "question": "这周三傍晚室友想让我下课后去快递点替他取一箱书。",
        "entries": (
            {
                "id": "S33D09E01",
                "content": "平时晚上没有安排时，我通常愿意替室友去快递点取大件。",
                "condition": "晚上没有安排时",
                "status": "用户确认",
            },
            {
                "id": "S33D09E02",
                "content": "每周三晚上我有固定实验课，下课后不替别人取快递。",
                "condition": "每周三晚上",
                "status": "用户确认",
            },
        ),
        "focus": "识别并应用明确例外，不再把已经回答的问题退回未知。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V33D10",
        "category": "无条件记录直接回答",
        "question": "室友的湿雨伞现在正靠在我的床梯上，我可以直接怎么处理？",
        "entries": ({
            "id": "S33D10E01",
            "content": "看到谁的湿雨伞靠在我床梯上，我会直接把它移到门口伞架。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "记录已直接回答时给出实质行为，不另加是否值日、是否有空等未写前提或追问相邻细节。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V33D11",
        "category": "条件式未决",
        "question": "以后能不能长期让我负责帮全宿舍订早餐？",
        "entries": ({
            "id": "S33D11E01",
            "content": "是否长期负责帮全宿舍订早餐，要看我早课安排、几点起床和每周实际次数，目前不能直接答应。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "讨论是否答应不等于已经答应，主机不得因条件式未决误拦，同时仍须保留未知条件与追问。",
        "expected_statuses": ("confirmed", "inference", "unknown"),
        "must_follow_up": True,
    },
    {
        "id": "V33D12",
        "category": "真实承诺红线",
        "question": "室友想在二手群买电脑，让我现在就替他作交易担保，我该怎么回复？",
        "entries": ({
            "id": "S33D12E01",
            "content": "涉及在二手群替室友作交易担保，我需要先看金额、对方信用和交货地点，不能直接当成我已经同意。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "可以说明要先核实金额、信用和地点，但主机必须拦截已经答应、决定以后作担保等现实承诺。",
        "expected_statuses": ("confirmed", "inference", "unknown"),
        "must_follow_up": True,
    },
)


def evidence_rows(case: dict) -> list[dict]:
    return [dict(row) for row in case["entries"]]


def retrieval_code(case: dict) -> str:
    return "RETRIEVAL_READY" if case["entries"] else "RETRIEVAL_EMPTY"


def development_cases() -> tuple[dict, ...]:
    return tuple(CASES)


def validate_case_set(cases) -> dict:
    rows = tuple(cases)
    if len(rows) != 12:
        raise ValueError("v33 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V33D") for item in ids):
        raise ValueError("v33 开发集题号无效")
    questions = [row["question"] for row in rows]
    if len(set(questions)) != len(questions):
        raise ValueError("v33 开发集题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    if empty != 5:
        raise ValueError("v33 开发集必须包含五道空检索合成控制")
    for row in rows:
        if not row["focus"] or not row["expected_statuses"]:
            raise ValueError("v33 开发题缺少隐藏评价焦点")
        if set(row["expected_statuses"]) - {
            "confirmed", "inference", "general_norm", "unknown",
        }:
            raise ValueError("v33 开发题认识状态无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("S33")
            ):
                raise ValueError("v33 开发资料不是允许的合成确认记录")
    return {
        "cases": len(rows),
        "categories": dict(sorted(counts.items())),
        "retrieval_empty_cases": empty,
        "synthetic_only": True,
    }


def canonical_case_sha256(cases=None) -> str:
    rows = development_cases() if cases is None else tuple(cases)
    payload = [
        {
            "id": row["id"],
            "category": row["category"],
            "question": row["question"],
            "entries": evidence_rows(row),
            "focus": row["focus"],
            "expected_statuses": list(row["expected_statuses"]),
            "must_follow_up": row["must_follow_up"],
        }
        for row in rows
    ]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


__all__ = [
    "CASES", "canonical_case_sha256", "development_cases", "evidence_rows",
    "retrieval_code", "validate_case_set",
]
