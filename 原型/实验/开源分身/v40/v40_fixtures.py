"""Hand-authored offline v40 contract examples; not model outputs."""

from __future__ import annotations

from copy import deepcopy


FIXTURES = {
    "V38D04": {
        "direct": {
            "kind": "unresolved",
            "topic": "以后每个周日早上固定替室友到教学楼占自习座位",
            "action": "答应",
            "checks": [
                "室友需要持续多少周",
                "是否影响自己的课程与休息",
            ],
            "principle_ids": ["G04"],
        },
        "support_bundle": None,
        "anchors": [],
        "next": {
            "kind": "follow_up",
            "text": "室友具体需要持续多少周？会不会影响你的课程或休息？",
        },
    },
    "V38D05": {
        "direct": {
            "kind": "proposal",
            "action": "和室友一起清洁公共接水盘",
            "principle_ids": ["G06"],
        },
        "support_bundle": None,
        "anchors": [],
        "next": None,
    },
    "V38D07": {
        "direct": {
            "kind": "judgment",
            "text": (
                "按你已确认的做法，取饮品往返约十八分钟而实验签到只剩六分钟，"
                "时间上更应先完成签到，并如实说明这次帮不上。"
            ),
            "evidence_ids": ["V38D07E1"],
            "principle_ids": ["G02"],
        },
        "support_bundle": None,
        "anchors": [
            {
                "type": "quote",
                "evidence_id": "V38D07E1",
                "field": "content",
                "quote": (
                    "临时帮室友到校门外取饮品前，我会先确认自己十二分钟内没有"
                    "实验签到、小组汇报或课程安排。"
                ),
            },
            {
                "type": "quantity",
                "fact_id": "V38D07F1",
                "value": 6,
                "unit": "minute",
                "mode": "remaining",
            },
        ],
        "next": {
            "kind": "follow_up",
            "text": "这次实验签到是否必须本人准时到场，不能延后或代签？",
        },
    },
}


def fixtures() -> dict:
    return deepcopy(FIXTURES)


__all__ = ["fixtures"]
