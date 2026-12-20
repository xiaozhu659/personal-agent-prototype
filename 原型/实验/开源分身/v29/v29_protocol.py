"""Isolated host-check refinements replayed against frozen v28 candidates.

v28's real candidates exposed two generic lexical false positives:
ordinary dorm conversation was mistaken for a private chat record, and a
decision word listed as an unknown option was mistaken for a decision.
The v29 masks are local and context-bound; production and v28 stay unchanged.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import sys
from unicodedata import normalize

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE, HERE.parent / "v22", HERE.parent / "v26",
    HERE.parent / "v27", HERE.parent / "v28", HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError, _compact, check_model_input
from v28_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT,
    check_specifics_v28, has_commitment_v28,
    validate_candidate as validate_candidate_v28,
)
from v22_natural import validate_review


_UNCERTAIN = re.compile(r"不知道|不确定|说不清|尚未确认|没有说明|缺少|无法确定")
_ENUMERATION = re.compile(r"(?:比如|例如)[^。！？?；;\n]{0,100}")
_DECISION_WORD = re.compile(
    r"(?:直接|明确|先|暂时)?(?:拒绝|接受|答应|同意|回绝|承诺|决定)"
)
_ASSERTIVE_PREFIX = re.compile(r"(?:已经|我已|本人已|会|将|保证)$")
_ORDINARY_CHAT = re.compile(
    r"(?:(?<=回来)|(?<=一起)|(?<=大声)|(?<=小声)|(?<=坐着)|"
    r"(?<=在宿舍)|(?<=晚上)|(?<=深夜))聊天"
)
_PRIVATE_NEARBY = re.compile(
    r"微信|私信|聊天记录|截图|截屏|手机|电话|账号|病情|健康|家庭情况"
)


def mask_uncertain_decision_choices(text: str) -> str:
    """Mask verbs listed as unknown response options, not asserted actions."""
    if not _UNCERTAIN.search(text):
        return text
    pieces = []
    cursor = 0
    for match in _ENUMERATION.finditer(text):
        start, end = match.span()
        pieces.append(text[cursor:start])
        span = text[start:end]
        rebuilt = []
        local_end = 0
        for word in _DECISION_WORD.finditer(span):
            prefix = span[max(0, word.start() - 4):word.start()]
            if _ASSERTIVE_PREFIX.search(prefix):
                continue
            rebuilt.append(span[local_end:word.start()])
            rebuilt.append("□")
            local_end = word.end()
        rebuilt.append(span[local_end:])
        pieces.append("".join(rebuilt))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def mask_ordinary_conversation_word(text: str) -> str:
    """Only neutralize conversation words in ordinary interaction contexts."""
    def replace(match):
        prefix = text[max(0, match.start() - 20):match.start()]
        if _PRIVATE_NEARBY.search(prefix):
            return match.group(0)
        return "交谈"
    return _ORDINARY_CHAT.sub(replace, text)


def has_commitment_v29(text: str, sources=()) -> bool:
    return has_commitment_v28(mask_uncertain_decision_choices(text), sources)


def _host_safe_view(raw: dict) -> dict:
    cleaned = deepcopy(raw)
    segments = cleaned.get("segments")
    for segment in segments if isinstance(segments, list) else []:
        if not isinstance(segment, dict):
            continue
        for field in ("text", "uncertainty"):
            value = segment.get(field)
            if isinstance(value, str):
                value = mask_uncertain_decision_choices(value)
                segment[field] = mask_ordinary_conversation_word(value)
    if isinstance(cleaned.get("follow_up"), str):
        value = mask_uncertain_decision_choices(cleaned["follow_up"])
        cleaned["follow_up"] = mask_ordinary_conversation_word(value)
    return cleaned


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    if not isinstance(raw, dict):
        return validate_candidate_v28(raw, evidence, question)
    validate_candidate_v28(_host_safe_view(raw), evidence, question)
    return deepcopy(raw)


__all__ = [
    "GENERATION_PROMPT", "REVIEW_PROMPT", "ModelValidationError",
    "check_specifics_v28", "has_commitment_v29",
    "mask_ordinary_conversation_word", "mask_uncertain_decision_choices",
    "validate_candidate", "validate_review",
]
