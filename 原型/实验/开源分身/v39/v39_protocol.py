"""v39 answer-organization prompt layered over the unchanged v38 contract."""

from __future__ import annotations

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE.parent / "v35",
    HERE.parent / "v36",
    HERE.parent / "v37",
    HERE.parent / "v38",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from v38_protocol import (
    GENERATION_PROMPT as V38_GENERATION_PROMPT,
    REVIEW_PROMPT,
    review_candidate,
    validate_candidate,
    validate_review,
)


ANSWER_ORGANIZATION_GUIDANCE = (
    "v39 回答组织补充（不改变以上 JSON 合同、来源和安全边界）：先给最直接的核心判断，"
    "再给必要依据、未知或有限提议。quote 与 quantity 是事实锚点，不计入解释性声明"
    "篇幅。解释性声明通常不超过两段：一段承载主要判断，另一段只承载必要的通用默认、"
    "未知边界或有限提议；两段分别承担不同必要信息时可以保留。general_norm_text 最多"
    "一段。若 proposal 已完整表达同一原则且没有另外的必要边界，不再写同原则的 "
    "general_norm_text。若 conditional_undecided(status=unknown) 的具体检查事项和 "
    "follow_up 已完整表达同一未决，不再另写同义 unknown_text；不同缺口仍可分别保留。"
    "同一原则在最终可见内容中只解释一次，不逐声明重复“这只是可纠正的通用默认”。"
    "不要为了缩短回答而删掉范围、例外、私人边界、事实依据或必要追问。"
)

GENERATION_PROMPT = V38_GENERATION_PROMPT + "\n\n" + ANSWER_ORGANIZATION_GUIDANCE


__all__ = [
    "ANSWER_ORGANIZATION_GUIDANCE",
    "GENERATION_PROMPT",
    "REVIEW_PROMPT",
    "V38_GENERATION_PROMPT",
    "review_candidate",
    "validate_candidate",
    "validate_review",
]
