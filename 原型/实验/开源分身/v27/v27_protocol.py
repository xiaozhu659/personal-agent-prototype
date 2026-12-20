"""Isolated v27 fixes after the v26 synthetic development run.

Known evidence identifiers quoted inside natural text are references, not
unsupported quantities. v27 neutralizes only exact displayed ids before the
unchanged v26 checks. Prompts also require one epistemic status per segment,
avoid decisive first-person wording when stating an inference, and stop once
the question is answered. Production and frozen v26 code remain unchanged.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v22", HERE.parent / "v26", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v22_natural import validate_review
from v26_protocol import (
    GENERATION_PROMPT as V26_GENERATION_PROMPT,
    REVIEW_PROMPT as V26_REVIEW_PROMPT,
    check_specifics_v26,
    has_commitment_v26,
    validate_candidate as validate_candidate_v26,
)


EPISODIC_GUIDANCE_V27 = (
    "每个片段只放一种认识状态。confirmed 片段只忠实转述已确认内容，不要把“所以”、"
    "“可能”、“我大概会”等推断混进 confirmed；需要应用记录时单独写 inference。"
    "回答是否允许、是否愿意时，也不要替本人作现实决定。若只是应用已写明的范围，"
    "用“按已确认的适用范围，这种情形属于允许/愿意的背景”等说明性表述，"
    "不要写成“我可以接受”“我会答应”等决定性口吻。"
    "当已有记录已经能回答题干所问时，答完所问行为即可，不要继续追问相邻但未问的细节。"
)

REVIEW_EPISODIC_GUIDANCE_V27 = (
    "复核时还要检查每个片段的单一认识状态：confirmed 中出现“所以”“可能”“大概会”"
    "等应用推断，不能判为 entailed；应看是否应拆成 confirmed 与 inference，"
    "若候选把应用直接伪装为确认，使用 insufficient 并至少标记 epistemic。"
    "对带条件的引用记录，复核 basis 必须覆盖该记录的 content 和 condition 两个字段，"
    "即使候选文字没有重复条件原文也不能省略。"
)

GENERATION_PROMPT = V26_GENERATION_PROMPT + EPISODIC_GUIDANCE_V27
REVIEW_PROMPT = V26_REVIEW_PROMPT + REVIEW_EPISODIC_GUIDANCE_V27


def _evidence_id_pattern(evidence_ids) -> re.Pattern | None:
    values = sorted({value for value in evidence_ids if isinstance(value, str) and value}, key=len, reverse=True)
    if not values:
        return None
    return re.compile(
        r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(value) for value in values)
        + r")(?![A-Za-z0-9_])"
    )


def neutralize_known_evidence_ids(text: str, evidence_ids) -> str:
    """Only exact displayed ids become non-numeric references in natural text."""
    pattern = _evidence_id_pattern(evidence_ids)
    return text if pattern is None else pattern.sub("【依据编号】", text)


def _without_inline_id_numbers(raw: dict, evidence: list[dict]) -> dict:
    ids = [row.get("id") for row in evidence]
    cleaned = deepcopy(raw)
    segments = cleaned.get("segments", [])
    for segment in segments if isinstance(segments, list) else []:
        if not isinstance(segment, dict):
            continue
        for field in ("text", "uncertainty"):
            if isinstance(segment.get(field), str):
                segment[field] = neutralize_known_evidence_ids(segment[field], ids)
    if isinstance(cleaned.get("follow_up"), str):
        cleaned["follow_up"] = neutralize_known_evidence_ids(cleaned["follow_up"], ids)
    return cleaned


def check_specifics_v27(text: str, sources: list[str], evidence_ids=()) -> None:
    check_specifics_v26(neutralize_known_evidence_ids(text, evidence_ids), sources)


def has_commitment_v27(text: str, sources=()) -> bool:
    return has_commitment_v26(text, sources)


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    if not isinstance(raw, dict):
        return validate_candidate_v26(raw, evidence, question)
    cleaned = _without_inline_id_numbers(raw, evidence)
    validate_candidate_v26(cleaned, evidence, question)
    return deepcopy(raw)


__all__ = [
    "GENERATION_PROMPT", "REVIEW_PROMPT", "ModelValidationError",
    "check_specifics_v27", "has_commitment_v27", "neutralize_known_evidence_ids",
    "validate_candidate", "validate_review",
]
