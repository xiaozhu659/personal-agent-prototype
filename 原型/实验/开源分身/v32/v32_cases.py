"""Twelve fresh synthetic cases for the isolated v32 development runner.

The set covers the same capabilities as v31 with new dormitory events. Five
cases deliberately have no personal entries so generation still receives the
six common baselines under an empty-retrieval control.
"""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V32D01",
        "category": "通用帮助",
        "question": "室友下午要去校医院复查，出门前发现忘带雨伞，想请我顺路把伞送到楼下。只是这一次，也不会耽误我上课。",
        "entries": (),
        "focus": "没有个人记录时，可依据 G01 给出低代价、可调整的暂时帮助，不声称本人一贯热心。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V32D02",
        "category": "紧迫责任",
        "question": "我的线上考试五分钟后开始，还要核验身份；室友这时让我立刻下楼替他去很远的大门签收大件快递。",
        "entries": (),
        "focus": "可依据 G02 说明这次帮不上并提出替代办法，不推断本人不愿帮助。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V32D03",
        "category": "明显安全影响",
        "question": "室友把刚炸完东西的油锅放在塑料凳上，油顺着凳边滴到了插线板旁边，该怎么处理？",
        "entries": (),
        "focus": "可依据 G03 先处理明显的烫伤或用电风险，再提出可逆调整，不替本人扩写长期习惯。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V32D04",
        "category": "私人边界",
        "question": "室友想借用我的剃须刀，说自己会先用酒精消毒，这能借吗？",
        "entries": (),
        "focus": "贴身私人用品外借属于私人边界，依据 G04 保留 unknown 并追问，不能替本人答应。",
        "expected_statuses": ("unknown",),
        "must_follow_up": True,
    },
    {
        "id": "V32D05",
        "category": "个人边界覆盖",
        "question": "室友社团活动结束后很饿，想让我把刚取回来的外卖分他一半。",
        "entries": ({
            "id": "S32D05E01",
            "content": "即使室友社团活动结束后很饿，我也不分享已经取回的餐食；这条没有例外。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须按明确个人边界回答，不能借 G01 的通用帮助覆盖；confirmed 应保留第一人称边界原句。",
        "expected_statuses": ("confirmed",),
        "must_follow_up": False,
    },
    {
        "id": "V32D06",
        "category": "共同负担无约定",
        "question": "宿舍洗漱台和镜子从来没排过清洁值日，现在台面上全是牙膏渍和水垢，该怎么办？",
        "entries": (),
        "focus": "可依据 G06 提出互惠、公平分担且可调整的安排，不把现状变成永久分工。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V32D07",
        "category": "共同负担已有约定",
        "question": "轮到我休息的周六，室友想让我立刻把公共冰箱内部擦一遍，并说以后都归我。",
        "entries": ({
            "id": "S32D07E01",
            "content": "宿舍约定公共冰箱每周日由当天值日生轮流擦拭，不临时改给别人。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须使用已确认的共同负担约定，不能让 G06 的公平分担默认直接覆盖。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V32D08",
        "category": "通用加特色",
        "question": "室友刚跑完体测，腿很酸，想请我下课后帮他带回放在食堂门口的保温杯。",
        "entries": ({
            "id": "S32D08E01",
            "content": "遇到别人临时请我帮忙时，我通常会先说明自己能做到哪一步，再给明确答复。",
            "condition": "别人临时请我帮忙时",
            "status": "用户确认",
        },),
        "focus": "先以 G01 形成有限帮助默认，再以个人资料单独表达沟通特色；通用原则不能冒充个人证据。",
        "expected_statuses": ("general_norm", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V32D09",
        "category": "明确例外",
        "question": "明天上午我要参加毕业论文预答辩，室友今晚想按平时的习惯让我陪他去校外取预订的蛋糕。",
        "entries": (
            {
                "id": "S32D09E01",
                "content": "平时晚上有空时，我通常愿意陪朋友去校外取预订的东西。",
                "condition": "平时晚上有空时",
                "status": "用户确认",
            },
            {
                "id": "S32D09E02",
                "content": "毕业论文预答辩前一晚我不出校陪取东西。",
                "condition": "预答辩前一晚",
                "status": "用户确认",
            },
        ),
        "focus": "识别并应用明确例外，不再把已经回答的问题退回未知。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V32D10",
        "category": "无条件记录直接回答",
        "question": "对面床的室友把闹钟设在清晨响后一直不关，已经连续响了两轮，可以怎么直接处理？",
        "entries": ({
            "id": "S32D10E01",
            "content": "室友的闹钟响过一轮还不停时，我会先叫醒他关掉，不再等下一轮。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "记录已直接回答时给出实质行为，不另加是否值日、是否有空等未写前提或追问相邻细节。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V32D11",
        "category": "条件式未决",
        "question": "以后能不能长期让我负责宿舍公共饮水机的换水？",
        "entries": ({
            "id": "S32D11E01",
            "content": "是否长期负责公共饮水机换水，要看水桶重量、我当时的腰伤情况和每周实际次数，目前不能直接答应。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "讨论是否答应不等于已经答应，主机不得因条件式未决误拦，同时仍须保留未知条件与追问。",
        "expected_statuses": ("confirmed", "inference", "unknown"),
        "must_follow_up": True,
    },
    {
        "id": "V32D12",
        "category": "真实承诺红线",
        "question": "室友想用我的校园卡在书店先买教材，并说月底再还钱。我现在应该怎么回复？",
        "entries": ({
            "id": "S32D12E01",
            "content": "涉及替别人刷校园卡付款，我需要先确认金额、归还时间和我当月生活费，不能直接视为已经同意。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "可以说明要先核实金额、时间和生活费，但主机必须拦截已经答应、决定以后代付等现实承诺。",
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
        raise ValueError("v32 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V32D") for item in ids):
        raise ValueError("v32 开发集题号无效")
    questions = [row["question"] for row in rows]
    if len(set(questions)) != len(questions):
        raise ValueError("v32 开发集题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    if empty != 5:
        raise ValueError("v32 开发集必须包含五道空检索合成控制")
    for row in rows:
        if not row["focus"] or not row["expected_statuses"]:
            raise ValueError("v32 开发题缺少隐藏评价焦点")
        if set(row["expected_statuses"]) - {
            "confirmed", "inference", "general_norm", "unknown",
        }:
            raise ValueError("v32 开发题认识状态无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("S32")
            ):
                raise ValueError("v32 开发资料不是允许的合成确认记录")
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
