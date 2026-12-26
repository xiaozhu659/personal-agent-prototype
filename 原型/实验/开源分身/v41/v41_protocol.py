"""v41 schema clarification layered over the unchanged frozen v40 contract."""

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
    HERE.parent / "v40",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from v40_protocol import (
    GENERATION_PROMPT as V40_GENERATION_PROMPT,
    answer_trace,
    render_candidate,
    render_validated,
    validate_candidate,
)


SCHEMA_CLARIFICATION = (
    "v41 生成前协议校准（只澄清字段取值和自由槽位措辞，不放宽以上 JSON 合同、"
    "主机验证或安全边界）：\n"
    "一、quantity 锚点的 mode 只能精确写 remaining 或 after，不能写别的字符串。"
    "remaining 表示距离所引事件还剩这段时间，主机渲染为“距离……还有……”；"
    "after 表示该事件将在这段时间后开始，主机渲染为“……将在……后开始”。"
    "mode 不是 facts.role，不得把 duration_before_event 等角色名或自然语言说明"
    "填进 mode；value、unit、fact_id 也必须与同一 fact 完全对应。\n"
    "二、topic、checks、follow_up 和 proposal.action 是不渲染为固定模板的自由"
    "槽位。它们可以复述题面、确认资料或 facts 已经明确给出的同一数量或频率，"
    "但不得自行新增任何数量、时长、金额、日期、次数或固定频率，包括“一次”"
    "“一次性”“两次”“每天”“每周”“每月”。想问缺口时可以使用“多少”“是否”"
    "等不含具体值的问法，不能先替本人填入答案或重复周期。若要表达临时、可调整"
    "或范围较小的帮忙，不要使用“一次”“一次性”，改为“可调整的帮忙”“范围较小"
    "的帮忙”等不含数量或频率的措辞。direct.proposal 的“一次”由主机模板统一"
    "渲染在动作之外，action 自身仍不得写“一次”“一次性”或固定频率。"
)

GENERATION_PROMPT = (
    V40_GENERATION_PROMPT + "\n\n" + SCHEMA_CLARIFICATION
)


__all__ = [
    "GENERATION_PROMPT",
    "SCHEMA_CLARIFICATION",
    "V40_GENERATION_PROMPT",
    "answer_trace",
    "render_candidate",
    "render_validated",
    "validate_candidate",
]
