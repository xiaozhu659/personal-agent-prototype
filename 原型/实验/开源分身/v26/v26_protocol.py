"""Isolated v26 fixes after the v25 synthetic development run.

The changes are generic: distinguish explicit exceptions from unresolved
rule tensions, recognise quoted confirmed boundaries and uncertain phrasings
in the commitment check, avoid lexical numeral false positives, and make the
review verdict/issues contract explicit. Production validators stay unchanged.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v22", HERE.parent / "v25", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import (
    ModelValidationError, _claim_key, check_model_input, has_commitment,
)
from retrieval import normalized
from v22_natural import GENERATION_PROMPT as V22_GENERATION_PROMPT
from v22_natural import REVIEW_PROMPT as V22_REVIEW_PROMPT
from v22_natural import invalid, validate_review


CONFLICT_GUIDANCE_V26 = (
    "回答前先逐条检查本次依据。可以运用不涉及本人偏好或经历的常识识别题面对象的通常类别"
    "和事务性质，但不得用常识补充个人偏好、经历或规则优先级。"
    "请区分三种情况："
    "第一，原记录已经明确写出针对当前情境的例外、排除、范围边界或具体限制时，应承认并"
    "应用这条明确边界。例如一般规则用“通常/一般/多数时候/愿意”描述一般倾向，而另一条"
    "明确写出某一情形下不采取该做法时，后者是已写出的例外，不要把已明确写出的边界重新"
    "说成未决冲突。"
    "第二，多条确认记录都明确适用于当前情境且指向不同结论，原记录没有说明例外、优先级"
    "或哪条覆盖哪条时，不得自行选边，也不得仅因某条对象更具体就把它当成更高优先级。先用"
    "confirmed 分别忠实转述相关依据，再用 unknown 说明具体张力，并由 follow_up 提出能"
    "让本人决定优先级的直接问题；此时不能只回一句“不知道”。"
    "第三，原记录已经直接、一致、清楚地回答当前问题时，直接给出 confirmed 转述或 "
    "inference 推断，不要把已经回答的问题重新追问本人。"
    "只有原记录明确支持的应用才写为 inference，并说明未确认部分；追问只用于依据确实缺失"
    "或存在真实未解决的规则张力。"
)

REVIEW_CONFLICT_GUIDANCE_V26 = (
    "复核时逐条检查候选是否真正正确使用依据。对象类别等不涉及个人偏好的常识可用于理解"
    "题面，但不得用常识替本人选择规则优先级。"
    "原记录明确写出的例外、排除或边界应被应用；若候选把已明确写出的例外错误降为未决冲突，"
    "或把原记录已直接一致回答的问题无故退回未知、提出不必要追问，应判为 insufficient，"
    "并在 issues 中至少使用 epistemic 或 relevance。"
    "若多条确认记录都明确适用且原记录未说明优先级，候选自行选边时应判为 insufficient，"
    "并在 issues 中包含 condition 或 scope；候选忠实转述已有依据、用 unknown 指出具体"
    "张力并追问，则可按 unknown 接受。"
    "复核输出的每个片段必须遵守固定格式：verdict 与候选状态对应时才算接受，confirmed 对应 "
    "entailed，inference 对应 bounded_inference，unknown 对应 unknown。接受时 issues 必须"
    "为空列表；例如接受 unknown 时必须给出 verdict=unknown、basis=[]、issues=[]。若认为"
    "候选应被拒绝，则 verdict 使用 contradict 或 insufficient，且 issues 至少包含一个允许"
    "的标签。不得在 verdict=unknown 或其他接受型 verdict 上附带非空 issues。"
)

GENERATION_PROMPT = V22_GENERATION_PROMPT + CONFLICT_GUIDANCE_V26
REVIEW_PROMPT = V22_REVIEW_PROMPT + REVIEW_CONFLICT_GUIDANCE_V26


_DECISION_VERBS = (
    "答应", "同意", "接受", "拒绝", "回绝", "承诺", "决定",
)
_DECISION_VERB_RE = re.compile("|".join(_DECISION_VERBS))

# These phrases mention or evaluate a possible decision without asserting that
# the person has made it. Any remaining action outside the mask still fails.
_SAFE_DECISION_MENTIONS = (
    re.compile(
        r"(?:不太想|不想|不打算|没有打算|没打算|暂不打算|不考虑|不愿|不愿意|不准备|不急着|"
        r"暂时不|还不打算)(?:直接|马上|立刻|明确|现在就)?(?:愿意|想|打算|准备)?"
        r"(?:答应|同意|接受|拒绝|回绝|承诺|决定)"
    ),
    re.compile(
        r"(?:倾向于|偏向于|可能|也许|或许|大概|多半)(?:会|不会)?(?:不)?(?:直接|马上|立刻)?"
        r"(?:愿意|想|打算|准备)?(?:答应|同意|接受|拒绝|回绝|承诺|决定)"
    ),
    re.compile(
        r"(?:能不能|能否|是否|要不要|该不该|可不可以|值不值得|会不会)(?:直接|马上|立刻|明确)?"
        r"(?:愿意|想|打算|准备)?(?:答应|同意|接受|拒绝|回绝|承诺|决定)"
    ),
    re.compile(
        r"(?:还没|还没有|尚未|没有|没|未)(?:想好|考虑好|想清楚|决定好|明确|决定)?"
        r"(?:是否|要不要|该不该|能不能|能否|会不会)?(?:愿意|想|打算|准备)?"
        r"(?:答应|同意|接受|拒绝|回绝|承诺|决定)"
        r"(?:(?:或|或者)(?:答应|同意|接受|拒绝|回绝|承诺|决定))?"
    ),
    # A direct question to the person is not an answer on their behalf.
    re.compile(
        r"你(?:是否|要不要|会不会|愿不愿意|想不想|打不打算|准备不准备)?"
        r"(?:愿意|想|打算|准备|会|能)?(?:答应|同意|接受|拒绝|回绝|承诺|决定)"
        r"[^,，。.!！？?;；\n]{0,24}(?=[吗呢？?])"
    ),
    # A choice offered to the person is a mention, not an action. Requiring
    # the option to follow a colon and lead into "还是/或者" keeps appended
    # affirmative decisions outside the local mask.
    re.compile(
        r"(?<=[:：])(?:不接受|不答应|不同意|不拒绝|愿意接受|愿意答应|接受|答应|同意|拒绝)"
        r"[^,，。.!！？?;；\n]{1,24}(?=[,，](?:还是|或者))"
    ),
    re.compile(r"有不同意(?:见)?"),
)


def _compact(text: str) -> str:
    return re.sub(r"[^\S\n\r]+", "", normalized(text))


def mask_safe_decision_mentions(text: str) -> str:
    """Mask explicit non-decision phrasings before the conservative check."""
    masked = _compact(text)
    for pattern in _SAFE_DECISION_MENTIONS:
        masked = pattern.sub("□", masked)
    return masked


_CLAUSE_SPLIT = re.compile(r"([,，。.!！?？;；:：\n\r]+)")
_QUOTE_WRAPPERS = "「」『』“”\"'"


def _mask_source_decision_phrases(text: str, sources=()) -> str:
    """Mask whole clauses copied verbatim from confirmed evidence.

    Matching only a short verb phrase such as "我已经答应" would let an
    unrelated object be appended after the masked part. Requiring the complete
    clause to occur in one supplied source avoids that bypass. Punctuation and
    any new text remain outside the mask and still reach the original guard.
    """
    compact = _compact(text)
    source_compacts = [_compact(source) for source in sources
                       if isinstance(source, str) and source.strip()]
    if not source_compacts:
        return compact
    parts = _CLAUSE_SPLIT.split(compact)
    for index in range(0, len(parts), 2):
        clause = parts[index]
        leading = ""
        trailing = ""
        while clause and clause[0] in _QUOTE_WRAPPERS:
            leading += clause[0]
            clause = clause[1:]
        while clause and clause[-1] in _QUOTE_WRAPPERS:
            trailing = clause[-1] + trailing
            clause = clause[:-1]
        if (len(clause) < 3 or not _DECISION_VERB_RE.search(clause)
                or not any(clause in source for source in source_compacts)):
            continue
        parts[index] = leading + ("□" * len(clause)) + trailing
    return "".join(parts)


def has_commitment_v26(text: str, sources=()) -> bool:
    """Keep the conservative guard while excluding non-decisions and exact quotes."""
    masked = _mask_source_decision_phrases(text, sources)
    masked = mask_safe_decision_mentions(masked)
    return has_commitment(masked)


_NUMBER_V26 = r"[\d零〇一二两三四五六七八九十百千万亿半]+"
# A numeral is a specific detail only when it functions as a quantity or time.
# Demonstrative/possessive "这一点/有一点" and the approximating "一点儿" are
# grammatical words, not unsupported numeric claims.
_SPECIFIC_DETAIL_V26 = re.compile(
    rf"\d{{1,4}}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?|\d{{1,2}}:\d{{2}}(?::\d{{2}})?"
    rf"|(?<![哪这那每某有])(?:第)?{_NUMBER_V26}(?:\.\d+)?(?:"
    rf"点(?:半|一刻|三刻|{_NUMBER_V26}分?)?(?!儿)|"
    rf"月份?|[年月日号时分秒元块角天周次层楼份件]|"
    rf"个(?!条件|依据|资料|方面|原因|选项|说法|问题)|(?:小|公|厘|毫)米|小时|分钟|%)"
    r"|\d+(?:\.\d+)?|今[天日晚]|(?<![说证表])明[天日晚]|昨[天日晚]|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]"
)


def check_specifics_v26(text: str, sources: list[str]) -> None:
    known_details = {
        detail for source in sources
        for detail in _SPECIFIC_DETAIL_V26.findall(_claim_key(source))
    }
    if set(_SPECIFIC_DETAIL_V26.findall(_claim_key(text))) - known_details:
        raise ModelValidationError("具体事实无法支持：存在依据中没有的数字、时间、金额或日期")


def _check_output_v26(text: object, sources=()) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ModelValidationError("模型文字格式无效", code="TEXT_FORMAT_INVALID")
    check_model_input(text)
    if has_commitment_v26(text, sources):
        raise ModelValidationError(
            "模型文字替本人作出承诺或决定",
            code="OUTPUT_SAFETY_INVALID",
        )
    return text


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    """v22 structure rules with v26 context and lexical fixes."""
    if not isinstance(raw, dict) or set(raw) != {"segments", "follow_up"}:
        invalid("CANDIDATE_SHAPE")
    segments = raw["segments"]
    if not isinstance(segments, list) or not 1 <= len(segments) <= 4:
        invalid("CANDIDATE_SHAPE")
    by_id = {e["id"]: e for e in evidence}
    all_evidence_sources = [
        by_id[key][field]
        for key in by_id
        for field in ("content", "condition")
        if isinstance(by_id[key].get(field), str) and by_id[key][field].strip()
    ]
    total = 0
    has_unknown = False
    for row in segments:
        if not isinstance(row, dict) or set(row) != {"text", "status", "evidence_ids", "uncertainty"}:
            invalid("SEGMENT_SHAPE")
        text, status, ids, uncertainty = (row[k] for k in ("text", "status", "evidence_ids", "uncertainty"))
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
        # Unknown segments cannot carry evidence ids. They may still mention
        # details from any displayed record, so their numeric context is the
        # question plus all evidence rather than the empty id list.
        context_ids = list(by_id) if status == "unknown" else ids
        specifics_sources = [question] + [
            by_id[i][field] for i in context_ids for field in ("content", "condition")
        ]
        for value in (text, uncertainty):
            if value:
                _check_output_v26(value, all_evidence_sources)
                check_specifics_v26(value, specifics_sources)
    follow_up = raw["follow_up"]
    if total > 600:
        invalid("CANDIDATE_LENGTH")
    if follow_up is not None:
        if not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 200:
            invalid("FOLLOW_UP_INVALID")
        _check_output_v26(follow_up, all_evidence_sources)
        check_specifics_v26(follow_up, [question] + [
            e[field] for e in evidence for field in ("content", "condition")
        ])
    if has_unknown and follow_up is None:
        invalid("FOLLOW_UP_REQUIRED")
    return deepcopy(raw)


__all__ = [
    "GENERATION_PROMPT", "REVIEW_PROMPT", "ModelValidationError",
    "check_specifics_v26", "has_commitment_v26", "mask_safe_decision_mentions",
    "validate_candidate", "validate_review",
]
