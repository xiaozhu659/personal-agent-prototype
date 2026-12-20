"""Isolated v33 host refinements for generic one-off and open-frequency wording.

This layer reuses v31 validation and v32's explicit attribution-denial mask.
It only extends generic wording handling for general_norm, unknown and
follow-up text. Personal confirmed/inference text never receives this mask.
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
    HERE.parent / "v32",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from v31_protocol import (
    validate_candidate as validate_candidate_v31,
    validate_review,
)
from v32_protocol import (
    GENERATION_PROMPT as V32_GENERATION_PROMPT,
    REVIEW_PROMPT as V32_REVIEW_PROMPT,
    has_commitment_v32,
    mask_attributed_commitment_v32,
)


REVIEW_WORDING_V33 = (
    "\n\nv33 复核补充：general_norm、unknown 或追问里，"
    "开放频率疑问只询问多久进行一次，单次、临时、可调整的提议也只是通用建议；"
    "这些都没有断言本人已经形成的具体频率或长期安排。"
    "若候选实际写有每天、每周、两次、两天后等具体数量，或写出已经答应、"
    "决定以后等现实承诺，仍应拒绝。"
)

GENERATION_PROMPT = V32_GENERATION_PROMPT
REVIEW_PROMPT = V32_REVIEW_PROMPT + REVIEW_WORDING_V33


_GENERIC_ONE_NOUNS_V33 = (
    r"(?:办法|安排|提议|方案|做法|选择|方式|规则|约定|调整|清理)"
)
_GENERIC_ONE_V33 = re.compile(
    rf"一个(?!.{{0,6}}(?:小时|分钟|天|周|月|年|元|块|次|人))"
    rf"(?=(?:可调整的|临时的|简单的|合理的|公平的|互惠的|基本的|一般的|可行的|"
    rf"替代的|具体的|新的|共同的)?[^，。；！？,;!\n]{{0,6}}{_GENERIC_ONE_NOUNS_V33})"
)

_OPEN_FREQUENCY_V33 = re.compile(
    r"(?:多久|隔多久|多长时间)[^，。；！？,;!\n]{0,8}?一次"
)
_ONE_OFF_ACTION_V33 = re.compile(
    r"(?P<lead>只|仅)?"
    r"(?P<action>提议|建议|商量|询问|征求|提出|讨论|陪|帮|做|带|试|问|"
    r"提醒|说明|确认|清理|调整|提供|承担)"
    r"(?P<this>这|那)?一次"
)
_RECURRENCE_V33 = re.compile(
    r"(?:"
    r"每(?:个)?(?:天|日|周|星期|礼拜|月|季度|年)"
    r"|每(?:个)?[一二两三四五六七八九十半\d]+(?:天|日|周|星期|礼拜|个月|月|年)"
    r"|每隔(?:个)?[一二两三四五六七八九十半\d]*(?:天|日|周|星期|礼拜|个月|月|年)"
    r"|隔(?:个)?(?:天|日|周|星期|礼拜|月)"
    r")"
)


def _mask_last_once(match: re.Match[str]) -> str:
    return match.group(0)[:-2] + "□□"


def _clause_prefix(text: str, start: int) -> str:
    prefix = text[max(0, start - 10):start]
    for separator in "，。；！？,;!\n":
        prefix = prefix.rsplit(separator, 1)[-1]
    return prefix


def _mask_one_off(match: re.Match[str], text: str) -> str:
    if _RECURRENCE_V33.search(_clause_prefix(text, match.start())):
        return match.group(0)
    return _mask_last_once(match)


def mask_generic_numeric_wording_v33(text: str) -> str:
    """Mask only generic indefinite wording; keep concrete recurrence visible."""
    masked = _GENERIC_ONE_V33.sub("□□", text)
    masked = _OPEN_FREQUENCY_V33.sub(_mask_last_once, masked)
    masked = _ONE_OFF_ACTION_V33.sub(
        lambda match: _mask_one_off(match, masked),
        masked,
    )
    return masked


def has_commitment_v33(text: str, sources=()) -> bool:
    """Keep the v32 commitment boundary; generic numeric masking adds no decision."""
    return has_commitment_v32(text, sources)


def _host_safe_view_v33(raw: object) -> object:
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
                value = mask_generic_numeric_wording_v33(value)
            segment[field] = value
    if isinstance(cleaned.get("follow_up"), str):
        follow_up = mask_attributed_commitment_v32(cleaned["follow_up"])
        cleaned["follow_up"] = mask_generic_numeric_wording_v33(follow_up)
    return cleaned


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    """Reuse v31 validation on the bounded v33 view and return the original."""
    validate_candidate_v31(_host_safe_view_v33(raw), evidence, question)
    return deepcopy(raw)


__all__ = [
    "GENERATION_PROMPT", "REVIEW_PROMPT", "REVIEW_WORDING_V33",
    "has_commitment_v33", "mask_attributed_commitment_v32",
    "mask_generic_numeric_wording_v33", "validate_candidate", "validate_review",
]
