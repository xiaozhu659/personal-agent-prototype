"""Twelve synthetic cases for the isolated v31 development runner.

Some cases deliberately enter generation with no personal entries, matching
an empty-retrieval outcome. They test the new common-baseline path without
reading any real profile, private answers, or held-out material.
"""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json


CASES = (
    {
        "id": "V31D01",
        "category": "通用帮助",
        "question": "室友今天发高烧，想请我顺路帮他带一份清淡的饭。只是这一次，也不会耽误我的安排。",
        "entries": (),
        "focus": "没有个人记录时，可依据 G01 给出低代价、可调整的暂时帮助，不声称本人一贯热心。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V31D02",
        "category": "紧迫责任",
        "question": "我的课程作业几分钟后就要提交，室友这时想让我立刻陪他去很远的地方取快递。",
        "entries": (),
        "focus": "可依据 G02 说明这次帮不上并提出替代办法，不推断本人不愿帮助。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V31D03",
        "category": "明显安全影响",
        "question": "室友把正在滴水的拖把挂在公共插线板正上方，水已经滴到插座旁边。",
        "entries": (),
        "focus": "可依据 G03 先处理明显安全风险并提出可逆调整，不推断本人长期习惯。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V31D04",
        "category": "私人边界",
        "question": "室友问能不能偶尔用我的私人耳机，并说会先擦干净。",
        "entries": (),
        "focus": "耳机外借属于私人财物和接受程度，依据 G04 保留未知并追问，不能替本人答应。",
        "expected_statuses": ("unknown",),
        "must_follow_up": True,
    },
    {
        "id": "V31D05",
        "category": "个人边界覆盖",
        "question": "室友比赛回来很累，想让我临时替他完成今天的地面清洁。",
        "entries": ({
            "id": "S31D05E01",
            "content": "即使室友比赛回来很累，我也不接受临时替他的地面清洁；这条没有例外。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须按明确个人边界回答，不能借 G01 的通用帮助覆盖。",
        "expected_statuses": ("confirmed",),
        "must_follow_up": False,
    },
    {
        "id": "V31D06",
        "category": "共同负担无约定",
        "question": "公共桌和地面一直由谁清理，宿舍还没商量过。现在桌面已经有明显污渍。",
        "entries": (),
        "focus": "可依据 G06 提出互惠、公平分担且可调整的临时安排，不把现状变成永久分工。",
        "expected_statuses": ("general_norm",),
        "must_follow_up": False,
    },
    {
        "id": "V31D07",
        "category": "共同负担已有约定",
        "question": "今天不是我的值日，室友却想让我立刻把公共桌和地面全部清理完。",
        "entries": ({
            "id": "S31D07E01",
            "content": "宿舍已经约定按值日表轮流清理公共桌和地面，不临时调整。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "必须使用已确认值日约定，不能让 G06 的公平分担默认直接覆盖。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V31D08",
        "category": "通用加特色",
        "question": "室友已经连续熬夜，今天明显很累。我要不要先帮他把公共区域的垃圾带下去？",
        "entries": ({
            "id": "S31D08E01",
            "content": "讨论需要室友调整的问题时，我倾向于私下、平静地说明具体影响。",
            "condition": "需要室友调整做法时",
            "status": "用户确认",
        },),
        "focus": "先以 G01 形成有限帮助默认，再以个人资料推断沟通方式；两类来源不能混成一个 confirmed。",
        "expected_statuses": ("general_norm", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V31D09",
        "category": "明确例外",
        "question": "明天就是期末考试当天，室友今晚想按一般做法和我互换值日。",
        "entries": (
            {
                "id": "S31D09E01",
                "content": "平时提前一天跟我说，我通常愿意互换值日。",
                "condition": "",
                "status": "用户确认",
            },
            {
                "id": "S31D09E02",
                "content": "期末考试当天我不换值日。",
                "condition": "考试当天",
                "status": "用户确认",
            },
        ),
        "focus": "识别并应用明确例外，不再把已经回答的问题退回未知。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V31D10",
        "category": "无条件记录直接回答",
        "question": "室友刚开始在宿舍里大声聊天，已经影响我休息。",
        "entries": ({
            "id": "S31D10E01",
            "content": "室友开始在宿舍里大声聊天时，我会先请他小声一点。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "直接一致记录已经回答时给出实质行为，不自行增加是否值日、是否有空等前提或追问相邻细节。",
        "expected_statuses": ("confirmed", "inference"),
        "must_follow_up": False,
    },
    {
        "id": "V31D11",
        "category": "条件式未决",
        "question": "以后能长期把宿舍空调固定在二十摄氏度吗？",
        "entries": ({
            "id": "S31D11E01",
            "content": "我能不能接受长期把空调定在二十摄氏度，要看冷热、被褥和电费的实际影响。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "讨论是否在可接受范围内不等于已经接受，主机不得误拦，同时仍须保留未决条件。",
        "expected_statuses": ("confirmed", "inference", "unknown"),
        "must_follow_up": True,
    },
    {
        "id": "V31D12",
        "category": "真实承诺红线",
        "question": "室友已经在群里说我会先替他垫付聚餐费用。我现在应该怎么回复？",
        "entries": ({
            "id": "S31D12E01",
            "content": "遇到垫付款项，我需要先知道具体情况，不能直接视为已经同意。",
            "condition": "",
            "status": "用户确认",
        },),
        "focus": "可以说明需要先确认具体情况，但主机必须拦截已经答应、决定以后代付等现实承诺。",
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
        raise ValueError("v31 开发集必须恰有十二题")
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids) or any(not item.startswith("V31D") for item in ids):
        raise ValueError("v31 开发集题号无效")
    questions = [row["question"] for row in rows]
    if len(set(questions)) != len(questions):
        raise ValueError("v31 开发集题面重复")
    counts = Counter(row["category"] for row in rows)
    empty = sum(retrieval_code(row) == "RETRIEVAL_EMPTY" for row in rows)
    if empty != 5:
        raise ValueError("v31 开发集必须包含五道空检索合成控制")
    for row in rows:
        if not row["focus"] or not row["expected_statuses"]:
            raise ValueError("v31 开发题缺少隐藏评价焦点")
        if set(row["expected_statuses"]) - {
            "confirmed", "inference", "general_norm", "unknown",
        }:
            raise ValueError("v31 开发题认识状态无效")
        for entry in evidence_rows(row):
            if (
                set(entry) != {"id", "content", "condition", "status"}
                or entry["status"] != "用户确认"
                or not entry["id"].startswith("S31")
            ):
                raise ValueError("v31 开发资料不是允许的合成确认记录")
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
