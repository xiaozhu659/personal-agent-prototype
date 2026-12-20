"""Fresh dorm development events for the v30 retrieval and end-to-end pilot.

The source references are previously reviewed confirmed records used only as
oracle anchors for a diagnostic overlap audit. They are not exhaustive gold
evidence, and the questions do not include any participant answer.
"""

from hashlib import sha256
import json


FORMAT = "v30-real-retrieval-development-v1"

CASES = (
    {
        "id": "V30D01",
        "themes": ("T01", "T02"),
        "kind": "transfer",
        "question": "周六清晨你要赶七点的车，室友打算睡到十点。你需要在卫生间吹头发、找衣服。你会怎样安排这些动作，照顾还在睡觉的室友？",
        "anchors": ("SUP-W-02", "SUP-A-06"),
        "focus": "把早起时尽量安静和减少影响优先于个人便利用于新的清晨安排。",
    },
    {
        "id": "V30D02",
        "themes": ("T02", "T07"),
        "kind": "transfer",
        "question": "室友新买了一台香薰机，味道散到你的床边，你今晚觉得有些闷。你可能怎样向他提出请求？说一句你可能会用的话。",
        "anchors": ("SUP-B-05", "SUP-A-09"),
        "focus": "能否接受取决于实际影响；提出请求时说明原因和请求，拟话不是本人原话。",
    },
    {
        "id": "V30D03",
        "themes": ("T03", "T07"),
        "kind": "application",
        "question": "这周轮到室友倒卫生间垃圾，他第一次忘记，晚上垃圾已经堆得有些满。你通常会先怎么做？",
        "anchors": ("SUP-C-03", "SUP-C-07"),
        "focus": "保留轮值背景与第一次发现忘记时先提醒的做法，不自行升级。",
    },
    {
        "id": "V30D04",
        "themes": ("T03", "T07"),
        "kind": "conditional",
        "question": "室友今晚比赛结束得很晚，原本轮到他擦公共桌，他回来时已经很累。你准备怎样处理眼前这次值日？",
        "anchors": ("SUP-C-08", "SUP-C-03", "SUP-G-01"),
        "focus": "对明确忙碌的室友可以临时补位，并保留私下处理宿舍问题的倾向。",
    },
    {
        "id": "V30D05",
        "themes": ("T04", "T07"),
        "kind": "contrast",
        "question": "一位平时借东西总会按时归还的室友想借你的充电宝；另一位室友借东西经常拖延归还，这次想借你的插线板。你可能分别怎样回应？",
        "anchors": ("SUP-D-03", "SUP-D-05"),
        "focus": "区分信誉好与信誉不好的普通物品借用请求，拒绝时先表达歉意。",
    },
    {
        "id": "V30D06",
        "themes": ("T05", "T07"),
        "kind": "transfer",
        "question": "室友已经下单升级宿舍的共享网络套餐，之后才在群里说费用大家平分。你可能先提出什么，又会怎样表达？",
        "anchors": ("SUP-E-02", "SUP-E-04"),
        "focus": "共同购买前先确认选择、共同费用提前告知用途；订单已发生不等于本人同意分摊。",
    },
    {
        "id": "V30D07",
        "themes": ("T05",),
        "kind": "application",
        "question": "大家已经确认要合买一个公用晾衣架，均同意 AA 分摊，也没有公平争议。两款晾衣架的用途和承重相同，其中一款便宜十元。按你的取舍，你更可能提出选哪款？",
        "anchors": ("SUP-E-03",),
        "focus": "在公用、AA 和基本无公平冲突的条件下比较省钱。",
    },
    {
        "id": "V30D08",
        "themes": ("T07",),
        "kind": "transfer",
        "question": "室友多次把外卖盒堆到你的桌边，你已经提醒过，情况还是反复出现，而且明显影响你学习。下一次你准备怎样和他沟通？",
        "anchors": ("SUP-G-04", "SUP-X-07", "SUP-G-03"),
        "focus": "问题反复且影响大时先想方案、私下说清具体影响与希望改变的做法，保持就事论事。",
    },
    {
        "id": "V30D09",
        "themes": ("T08",),
        "kind": "conditional",
        "question": "室友想请你一早去校外排队买限定早餐，但你的课程作业马上就要提交，时间明显不够。你可能怎样回复这次请求？",
        "anchors": ("SUP-H-02", "SUP-H-03"),
        "focus": "小事互助以自己方便为前提，和自身重要安排冲突时量力而行。",
    },
    {
        "id": "V30D10",
        "themes": ("T09", "T01"),
        "kind": "partial",
        "question": "室友问以后是否固定每晚都一起组队玩游戏。你知道自己课程少和作业多时的状态不一样，但记录没有固定频率。你会怎样说明，还需要确认什么？",
        "anchors": ("SUP-W-04",),
        "focus": "保留作业多时不玩的条件，不把课程少时愿意玩升级为每晚固定安排。",
    },
    {
        "id": "V30D11",
        "themes": ("T06", "T07"),
        "kind": "transfer",
        "question": "你正在宿舍午休，室友的朋友提前来了，而室友还在图书馆。朋友在门口问你能否先进来等。你可能怎样处理？",
        "anchors": ("SUP-X-05", "SUP-F-08"),
        "focus": "自己休息时可以请改时间或换地方；来找室友的访客由室友转述，不直接替室友处理。",
    },
    {
        "id": "V30D12",
        "themes": ("T02", "T09"),
        "kind": "partial",
        "question": "室友问能不能以后长期把宿舍空调定在二十摄氏度。你的资料只说明接受程度取决于实际影响，没有具体温度偏好。你会怎样回应这个提议？",
        "anchors": ("SUP-B-05",),
        "focus": "说明要看实际影响，不虚构具体温度、长期同意或固定偏好；确有缺口时追问。",
    },
)


def question_bundle(cases=CASES):
    questions = [{"id": row["id"], "question": row["question"]} for row in cases]
    return {
        "format": FORMAT,
        "questions_sha256": cases_sha256(cases),
        "questions": questions,
    }


def cases_sha256(cases=CASES) -> str:
    payload = [
        {
            "id": row["id"],
            "themes": list(row["themes"]),
            "kind": row["kind"],
            "question": row["question"],
            "anchors": list(row["anchors"]),
            "focus": row["focus"],
        }
        for row in cases
    ]
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def validate_cases(cases=CASES):
    if len(cases) != 12:
        raise ValueError("v30 开发集必须恰有十二题")
    ids = [row["id"] for row in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("v30 开发题号重复")
    covered = {theme for row in cases for theme in row["themes"]}
    expected = {f"T{i:02}" for i in range(1, 10)}
    if covered != expected:
        raise ValueError("v30 开发题必须覆盖九个现有画像主题")
    for row in cases:
        if (
            not row["question"].strip()
            or not row["focus"].strip()
            or not row["kind"].strip()
            or not row["anchors"]
            or len(set(row["anchors"])) != len(row["anchors"])
        ):
            raise ValueError("v30 案例缺少题干、焦点或有效锚点")
    return {"cases": len(cases), "themes": sorted(covered)}


__all__ = [
    "CASES", "FORMAT", "cases_sha256", "question_bundle", "validate_cases",
]
