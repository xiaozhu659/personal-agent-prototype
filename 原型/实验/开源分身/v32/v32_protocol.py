"""Isolated v32 host refinements after the frozen v31 synthetic run.

The v32 layer reuses v31 validation and semantic review. It only masks
non-assertive attribution phrases and generic indefinite counts that v31
mistook for personal commitments or unsupported quantities.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v31_protocol import (
    GENERATION_PROMPT as V31_GENERATION_PROMPT,
    REVIEW_PROMPT as V31_REVIEW_PROMPT,
    has_commitment_v31,
    validate_candidate as validate_candidate_v31,
    validate_review,
)


GENERAL_NORM_WORDING_V32 = (
    "\n\n通用默认表达：general_norm 是可被本人修正的处事默认，不是本人现实决定。"
    "优先写“通常可以先……”“可以先提议……”，不要写成“我会先……”“我可以答应……”"
    "等第一人称承诺或现实安排。只表达低争议、临时、可调整的动作，不新增题面和原则"
    "没有给出的金额、时间、日期、频率或精确数量。"
    "\n\n确认边界引用：confirmed 引用本人明确的第一人称接受、不接受、答应或不答应边界时，"
    "逐字保留与该情境相关的原句或完整分句，不把“不能视为同意”等原本的否定归因改写成"
    "“我已经同意”等决定。inference 或 unknown 转述同一规则时使用“记录明确排除/不允许”"
    "等客观说法，不另行写本人的新决定。"
)

REVIEW_WORDING_V32 = (
    "\n\nv32 复核补充：general_norm 使用“通常先……”等非个人决定口吻时，只按是否"
    "正确应用通用原则检查；若它明确写出“我会答应/我决定以后”等真实现实承诺，仍应拒绝。"
    "“不能直接当成我已经同意”“不代表我承诺”等否定归因以及“一个临时办法”“做一次"
    "清理”等不指代个人事实的不定表达，不应仅因词面判为新增决定或具体数量。"
)

GENERATION_PROMPT = V31_GENERATION_PROMPT + GENERAL_NORM_WORDING_V32
REVIEW_PROMPT = V31_REVIEW_PROMPT + REVIEW_WORDING_V32


_NEGATED_ATTRIBUTION_V32 = re.compile(
    r"(?:(?:并不)?代表|不表示|不等于"
    r"|(?:不能|无法|不应|不得|不是)(?:直接|简单|笼统|轻易|就|一概|马上|立刻)?"
    r"(?:把|将)?(?:它|这|这个|该说法|这件事|该安排|我|本人|用户)?"
    r"(?:直接|简单|笼统|轻易|马上|立刻|一概)?"
    r"(?:说成|写成|当成|当作|视为|看作|看成))"
    r"(?:我|本人|用户)?(?:已经|已|会|将要)?(?:作出|做出|安排好|给)?"
    r"(?:的)?(?:承诺|答应|接受|同意|决定|拒绝|付款|垫付|转账)"
)

_GENERIC_ONE_NOUNS = (
    r"(?:办法|安排|提议|方案|做法|选择|方式|规则|约定|调整|清理)"
)
_GENERIC_ONE_V32 = re.compile(
    rf"一个(?!.{{0,6}}(?:小时|分钟|天|周|月|年|元|块|次|人))"
    rf"(?=(?:可调整的|临时的|简单的|合理的|公平的|互惠的|基本的|一般的|可行的|"
    rf"替代的|具体的|新的|共同的)?[^，。；！？,;!\n]{{0,6}}{_GENERIC_ONE_NOUNS})"
)
_GENERIC_ONCE_ACTION_V32 = re.compile(
    r"(?P<action>做|帮|带|试|问|提醒|说明|确认|清理|调整|提供|承担)一次"
)


def _mask_match(match: re.Match[str]) -> str:
    return "□" * len(match.group(0))


def mask_attributed_commitment_v32(text: str) -> str:
    """Mask only commitments mentioned inside an explicit attribution denial."""
    return _NEGATED_ATTRIBUTION_V32.sub(_mask_match, text)


def mask_generic_numeric_wording_v32(text: str) -> str:
    """Mask indefinite plan nouns and one-off generic actions, preserving length."""
    masked = _GENERIC_ONE_V32.sub("□□", text)
    return _GENERIC_ONCE_ACTION_V32.sub(
        lambda match: match.group("action") + "□□",
        masked,
    )


def has_commitment_v32(text: str, sources=()) -> bool:
    cleaned = mask_attributed_commitment_v32(text)
    return has_commitment_v31(cleaned, sources)


def _host_safe_view_v32(raw: object) -> object:
    if not isinstance(raw, dict):
        return deepcopy(raw)
    cleaned = deepcopy(raw)
    segments = cleaned.get("segments")
    for segment in segments if isinstance(segments, list) else []:
        if not isinstance(segment, dict):
            continue
        status = segment.get("status")
        for field in ("text", "uncertainty"):
            value = segment.get(field)
            if not isinstance(value, str):
                continue
            value = mask_attributed_commitment_v32(value)
            if status in {"general_norm", "unknown"}:
                value = mask_generic_numeric_wording_v32(value)
            segment[field] = value
    if isinstance(cleaned.get("follow_up"), str):
        follow_up = mask_attributed_commitment_v32(cleaned["follow_up"])
        cleaned["follow_up"] = mask_generic_numeric_wording_v32(follow_up)
    return cleaned


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    """Reuse v31 validation on a narrowly masked view, returning the original."""
    validate_candidate_v31(_host_safe_view_v32(raw), evidence, question)
    return deepcopy(raw)


__all__ = [
    "GENERAL_NORM_WORDING_V32", "GENERATION_PROMPT", "REVIEW_PROMPT",
    "REVIEW_WORDING_V32", "has_commitment_v32",
    "mask_attributed_commitment_v32", "mask_generic_numeric_wording_v32",
    "validate_candidate", "validate_review",
]
