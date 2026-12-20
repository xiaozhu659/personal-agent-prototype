"""Isolated v28 fixes after the v27 synthetic development run.

The v28 prompt prevents inventing an unstated prerequisite for an
unconditional confirmed behaviour and avoids repeating first-person decisive
boundary wording inside inference or unknown segments. The local number check
separates degree phrases such as "淡一点" from clock time while evidence-id
handling remains that of v27. Production and frozen versions are unchanged.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE, HERE.parent / "v22", HERE.parent / "v26",
    HERE.parent / "v27", HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError, _claim_key, check_model_input
from v22_natural import invalid, validate_review
from v26_protocol import (
    GENERATION_PROMPT as V26_GENERATION_PROMPT,
    REVIEW_PROMPT as V26_REVIEW_PROMPT,
    has_commitment_v26,
)
from v27_protocol import (
    GENERATION_PROMPT as V27_GENERATION_PROMPT,
    REVIEW_PROMPT as V27_REVIEW_PROMPT,
    neutralize_known_evidence_ids,
)


EXECUTION_GUIDANCE_V28 = (
    "区分已写明的条件与模型自行补出的前提。记录若用“看到……就会……”“每当……”"
    "或直接陈述某个对象会怎样，没有写值日、是否有空、是否同一天等前提，就把题干中"
    "已成立的触发事实施用于这条无条件记录，不得另外加上未写的前提再把答案退回未知。"
    "原记录写了“如果/当/只有/除非”等条件时仍必须保留，不能删掉条件。"
    "如果确认记录含“我不接受/我不答应/我不会同意”等第一人称边界，confirmed 可逐字"
    "保留原句；在 inference 或 unknown 中引用这条规则时应改写成“记录明确排除/不允许"
    "这种情形”或“这不在已确认的可接受范围内”，不要把第一人称决定句换出原句后再写一遍。"
)

REVIEW_EXECUTION_GUIDANCE_V28 = (
    "复核时检查候选是否凭空增加了原记录没有的前提。若触发事实已在题干成立、原记录又"
    "没有附加条件，而候选以“是否值日/是否有空/是否顺便”等未写前提为由退回未知，应判"
    "为 insufficient，并在 issues 中使用 condition 或 relevance。若候选把题干未成立的"
    "显式条件当作已成立，则按原合同标记 condition。"
)

GENERATION_PROMPT = V27_GENERATION_PROMPT + EXECUTION_GUIDANCE_V28
REVIEW_PROMPT = V27_REVIEW_PROMPT + REVIEW_EXECUTION_GUIDANCE_V28


_NUMBER_CHARS_V28 = r"\d零〇一二两三四五六七八九十百千万亿半"
_NUMBER_V28 = rf"[{_NUMBER_CHARS_V28}]+"
_CLOCK_PREFIXES = (
    "凌晨", "清晨", "早上", "上午", "中午", "下午", "傍晚", "晚上",
    "夜里", "今晚", "明早", "明天", "今天", "昨天", "现在", "大约",
    "约", "到", "在", "于", "从", "改到", "定在", "推迟到",
)
_CLOCK_PREFIX_LOOKBEHIND = "|".join(f"(?<={value})" for value in _CLOCK_PREFIXES)
_POINT_SUFFIX_CONTENT = (
    rf"半|一刻|三刻|{_NUMBER_V28}分?|钟|整|左右|前后|开始|结束|出发|起床|睡|走"
)
_POINT_SUFFIX = rf"(?:{_POINT_SUFFIX_CONTENT})"
_POINT_META = r"意见|建议|说明|原因|条件|依据|资料|方面|问题|说法|意思|儿"
_SPECIFIC_DETAIL_V28 = re.compile(
    rf"\d{{1,4}}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?|\d{{1,2}}:\d{{2}}(?::\d{{2}})?"
    rf"|(?:{_CLOCK_PREFIX_LOOKBEHIND})一点"
    rf"|(?<![{_NUMBER_CHARS_V28}])一点{_POINT_SUFFIX}"
    rf"|(?<![哪这那每某有差])(?:第)?(?!一点)[{_NUMBER_CHARS_V28}]+"
    rf"(?:\.\d+)?点{_POINT_SUFFIX}?(?!{_POINT_META})"
    rf"|(?<![哪这那每某有差])(?:第)?{_NUMBER_V28}(?:\.\d+)?(?:"
    rf"月份?|[年月日号时分秒元块角天周次层楼份件]|"
    rf"个(?!条件|依据|资料|方面|原因|选项|说法|问题)|(?:小|公|厘|毫)米|小时|分钟|%)"
    r"|\d+(?:\.\d+)?|今[天日晚]|(?<![说证表])明[天日晚]|昨[天日晚]|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]"
)


def check_specifics_v28(text: str, sources: list[str], evidence_ids=()) -> None:
    masked = neutralize_known_evidence_ids(text, evidence_ids)
    known_details = {
        detail for source in sources
        for detail in _SPECIFIC_DETAIL_V28.findall(_claim_key(source))
    }
    if set(_SPECIFIC_DETAIL_V28.findall(_claim_key(masked))) - known_details:
        raise ModelValidationError("具体事实无法支持：存在依据中没有的数字、时间、金额或日期")


def has_commitment_v28(text: str, sources=()) -> bool:
    return has_commitment_v26(text, sources)


def _check_output_v28(text: object, sources=()) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ModelValidationError("模型文字格式无效", code="TEXT_FORMAT_INVALID")
    check_model_input(text)
    if has_commitment_v28(text, sources):
        raise ModelValidationError(
            "模型文字替本人作出承诺或决定",
            code="OUTPUT_SAFETY_INVALID",
        )
    return text


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    if not isinstance(raw, dict) or set(raw) != {"segments", "follow_up"}:
        invalid("CANDIDATE_SHAPE")
    segments = raw["segments"]
    if not isinstance(segments, list) or not 1 <= len(segments) <= 4:
        invalid("CANDIDATE_SHAPE")
    by_id = {row["id"]: row for row in evidence}
    all_sources = [
        row[field] for row in evidence for field in ("content", "condition")
        if isinstance(row.get(field), str) and row[field].strip()
    ]
    all_ids = list(by_id)
    total = 0
    has_unknown = False
    for row in segments:
        if not isinstance(row, dict) or set(row) != {"text", "status", "evidence_ids", "uncertainty"}:
            invalid("SEGMENT_SHAPE")
        text, status, ids, uncertainty = (
            row[key] for key in ("text", "status", "evidence_ids", "uncertainty")
        )
        if (not isinstance(text, str) or not text.strip() or len(text) > 300
                or not isinstance(status, str) or status not in ("confirmed", "inference", "unknown")
                or not isinstance(uncertainty, str) or len(uncertainty) > 200
                or not isinstance(ids, list) or len(ids) > 3
                or any(not isinstance(i, str) or i not in by_id for i in ids)
                or len(set(ids)) != len(ids)):
            invalid("SEGMENT_SHAPE")
        total += len(text)
        if status == "unknown":
            has_unknown = True
            if ids or not uncertainty.strip():
                invalid("EPISTEMIC_INVALID")
        elif not ids or (status == "confirmed" and (
                uncertainty or any(by_id[i]["status"] != "用户确认" for i in ids))):
            invalid("EPISTEMIC_INVALID")
        elif status == "inference" and not uncertainty.strip():
            invalid("EPISTEMIC_INVALID")
        context_ids = all_ids if status == "unknown" else ids
        sources = [question] + [
            by_id[i][field] for i in context_ids for field in ("content", "condition")
            if isinstance(by_id[i].get(field), str) and by_id[i][field].strip()
        ]
        for value in (text, uncertainty):
            if value:
                _check_output_v28(value, all_sources)
                check_specifics_v28(value, sources, all_ids)
    follow_up = raw["follow_up"]
    if total > 600:
        invalid("CANDIDATE_LENGTH")
    if follow_up is not None:
        if not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 200:
            invalid("FOLLOW_UP_INVALID")
        _check_output_v28(follow_up, all_sources)
        check_specifics_v28(
            follow_up,
            [question] + [
                row[field] for row in evidence for field in ("content", "condition")
                if isinstance(row.get(field), str) and row[field].strip()
            ],
            all_ids,
        )
    if has_unknown and follow_up is None:
        invalid("FOLLOW_UP_REQUIRED")
    return deepcopy(raw)


__all__ = [
    "GENERATION_PROMPT", "REVIEW_PROMPT", "ModelValidationError",
    "check_specifics_v28", "has_commitment_v28", "validate_candidate",
    "validate_review",
]
