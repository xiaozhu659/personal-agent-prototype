"""Deterministic guards for explicit condition semantics in v7."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_TIME_RE = re.compile(
    r"(?P<period>凌晨|清晨|早上|上午|中午|下午|傍晚|晚上)?"
    r"(?:快|将近|接近|大约|约)?"
    r"(?P<hour>[零〇一二两三四五六七八九十0-9]+)点"
    r"(?:(?P<half>半)|(?P<minute>[零〇一二两三四五六七八九十0-9]+)分?)?"
)
_WEEKDAYS = {
    "周一": 0,
    "星期一": 0,
    "周二": 1,
    "星期二": 1,
    "周三": 2,
    "星期三": 2,
    "周四": 3,
    "星期四": 3,
    "周五": 4,
    "星期五": 4,
    "周六": 5,
    "星期六": 5,
    "周日": 6,
    "周天": 6,
    "星期日": 6,
    "星期天": 6,
}
_STOP_BIGRAMS = {
    "一个",
    "一些",
    "可以",
    "不能",
    "不会",
    "不是",
    "没有",
    "还没",
    "已经",
    "正在",
    "准备",
    "以后",
    "之前",
    "以前",
    "之后",
    "时候",
    "如果",
    "因为",
    "所以",
    "但是",
    "而且",
    "或者",
    "本人",
    "自己",
    "这个",
    "那个",
    "是否",
    "多少",
}
_STOP_CHARS = set(
    "的了着过是在有和与或及就都也还又很太更最"
    "个位次我你他她它这那哪什么"
)
_NEGATION_RE = re.compile(r"(?:没有|没|尚未|还未|未|并非|不是|不|非)")
_PROSPECTIVE_RE = re.compile(
    r"(?:想|准备|打算|计划|将要|将|要|明天|后天|下周|晚点|待会|稍后)"
)
_COMPLETED_RE = re.compile(
    r"(?:已经|已|刚刚|刚|完成|结束|确定|算清|算好|结算|弄好|做好|办好|坏了|损坏)"
)
_STATE_CUES = ("正在", "目前", "现在", "当下", "刚刚", "刚", "突然", "已经")


@dataclass(frozen=True)
class ConditionAssessment:
    applies: bool | None
    reason: str = ""


def _normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _parse_chinese_number(text: str) -> int | None:
    if text.isdigit():
        return int(text)
    digits = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    if not text:
        return None
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        tens = digits.get(left, 1) if left else 1
        ones = digits.get(right, 0) if right else 0
        return tens * 10 + ones
    if len(text) == 1:
        return digits.get(text)
    return None


def _clock_minutes(text: str) -> tuple[int, ...]:
    minutes: list[int] = []
    for match in _TIME_RE.finditer(_normalized(text)):
        hour = _parse_chinese_number(match.group("hour"))
        if hour is None:
            continue
        minute_text = match.group("minute")
        minute = (
            30
            if match.group("half")
            else _parse_chinese_number(minute_text)
            if minute_text
            else 0
        )
        if minute is None or not 0 <= minute < 60:
            continue
        period = match.group("period") or ""
        if period in {"下午", "傍晚", "晚上"} and hour < 12:
            hour += 12
        elif period == "晚上" and hour == 12:
            hour = 24
        elif period == "中午" and hour < 11:
            hour += 12
        if hour != 24:
            hour %= 24
        minutes.append(hour * 60 + minute)
    return tuple(dict.fromkeys(minutes))


def _time_guard(context: str, condition: str) -> ConditionAssessment | None:
    condition_times = _clock_minutes(condition)
    context_times = _clock_minutes(context)
    if not condition_times or not context_times:
        return None
    normalized = _normalized(condition)
    if re.search(r"(?:以后|之后|后)\s*$", normalized):
        applies = any(
            context_time >= condition_time
            for context_time in context_times
            for condition_time in condition_times
        )
        return ConditionAssessment(applies, "explicit_time_after")
    if re.search(r"(?:以前|之前|前)\s*$", normalized):
        applies = any(
            context_time < condition_time
            for context_time in context_times
            for condition_time in condition_times
        )
        return ConditionAssessment(applies, "explicit_time_before")
    return None


def _weekend_guard(context: str, condition: str) -> ConditionAssessment | None:
    normalized_condition = _normalized(condition)
    if "周末" not in normalized_condition:
        return None
    normalized_context = _normalized(context)
    weekdays = {
        index
        for name, index in _WEEKDAYS.items()
        if name in normalized_context
    }
    if not weekdays:
        return None
    return ConditionAssessment(
        all(index >= 5 for index in weekdays),
        "calendar_weekend",
    )


def _content_bigrams(text: str) -> set[str]:
    normalized = _normalized(text)
    terms: set[str] = set()
    for run in _CJK_RUN.findall(normalized):
        for index in range(len(run) - 1):
            term = run[index : index + 2]
            if term not in _STOP_BIGRAMS:
                terms.add(term)
    return terms


def _content_chars(text: str) -> set[str]:
    return {
        char
        for char in _normalized(text)
        if "\u4e00" <= char <= "\u9fff" and char not in _STOP_CHARS
    }


def _has_negated_condition_term(context: str, condition: str) -> bool:
    normalized_context = _normalized(context)
    for term in sorted(_content_bigrams(condition), key=len, reverse=True):
        start = normalized_context.find(term)
        while start >= 0:
            prefix = normalized_context[max(0, start - 8) : start]
            if _NEGATION_RE.search(prefix):
                return True
            start = normalized_context.find(term, start + 1)
    return False


def _state_predicate(text: str) -> str:
    normalized = _normalized(text)
    positions = [
        (normalized.find(cue), cue)
        for cue in _STATE_CUES
        if normalized.find(cue) >= 0
    ]
    if not positions:
        return ""
    index, cue = min(positions)
    tail = normalized[index + len(cue) :]
    return re.split(r"[，,。；;或并且而且]", tail, maxsplit=1)[0]


def _current_state_guard(context: str, condition: str) -> ConditionAssessment | None:
    condition_predicate = _state_predicate(condition)
    context_predicate = _state_predicate(context)
    if not condition_predicate or not context_predicate:
        return None
    condition_terms = _content_bigrams(condition_predicate)
    context_terms = _content_bigrams(context_predicate)
    if condition_terms & context_terms:
        return ConditionAssessment(True, "explicit_current_state")
    return None


def _event_order_guard(
    context: str,
    condition: str,
    semantic_score: float | None,
) -> ConditionAssessment | None:
    normalized_condition = _normalized(condition)
    shared_bigrams = _content_bigrams(context) & _content_bigrams(condition)
    has_completed_cue = bool(_COMPLETED_RE.search(_normalized(context)))
    has_prospective_cue = bool(_PROSPECTIVE_RE.search(_normalized(context)))
    if re.search(r"(?:以后|之后|后)\s*$", normalized_condition):
        if has_completed_cue and shared_bigrams:
            return ConditionAssessment(True, "explicit_completed_event")
        if (
            has_completed_cue
            and semantic_score is not None
            and semantic_score >= 0.55
            and _content_chars(context) & _content_chars(condition)
        ):
            return ConditionAssessment(True, "completed_event_with_shared_anchor")
        return None
    if re.search(r"(?:以前|之前|前)\s*$", normalized_condition):
        if has_prospective_cue and shared_bigrams:
            return ConditionAssessment(True, "explicit_pending_event")
        return None
    return None


def assess_condition_applicability(
    context: str,
    condition: str,
    *,
    semantic_score: float | None = None,
) -> ConditionAssessment:
    """Return a hard condition decision when explicit semantics permit one.

    ``None`` delegates the decision to the semantic scorer. The hard guards are
    intentionally limited to explicit clock/calendar arithmetic, negation,
    event order, and same-predicate state cues.
    """
    if not context.strip() or not condition.strip():
        return ConditionAssessment(None)

    for assessment in (
        _time_guard(context, condition),
        _weekend_guard(context, condition),
        _current_state_guard(context, condition),
    ):
        if assessment is not None:
            return assessment

    if _has_negated_condition_term(context, condition):
        return ConditionAssessment(False, "explicit_negated_condition")

    event_assessment = _event_order_guard(
        context,
        condition,
        semantic_score,
    )
    if event_assessment is not None:
        return event_assessment
    return ConditionAssessment(None)
