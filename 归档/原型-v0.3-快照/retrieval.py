"""Local keyword retrieval. A matched word alone is not an applicable condition."""

from datetime import date
import re
import unicodedata

from profile_fields import Entry, SCENE


_COMMON = frozenset("宿舍 室友 如何 怎么 想要 希望 是否 可以 什么 需要 平时 一起 时间 被测 测用 用户".split())
_KEYWORDS = frozenset(
    "床位 换床 作息 起床 早起 晚睡 关灯 灯光 外放 噪音 音量 清洁 轮值 借用 耳机 门禁 "
    "储物 返校 电费 分摊 访客 留宿".split()
)


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def tokens(text: str) -> set[str]:
    terms: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", normalized(text)):
        if run.isascii():
            terms.add(run)
        else:
            terms.update(run[i : i + 2] for i in range(len(run) - 1))
    return terms - _COMMON


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", normalized(text))


def _condition_matches(entry: Entry, question: str, active_condition: str) -> bool:
    trigger = _compact(entry.condition)
    if trigger in ("", "无特定条件", "通用", "不限"):
        return True
    if active_condition:
        return trigger == _compact(active_condition)
    question = _compact(question)
    if trigger not in question:
        return False
    negated = re.search(r"(?:不|没|并非|不是|无需)[^，。！？；、,?!;]{0,12}" + re.escape(trigger), question)
    return not negated


def search_entries(
    entries: list[Entry], question: str, scene: str = SCENE,
    category: str = "全部", status: str = "全部", active_condition: str = "",
) -> list[tuple[Entry, int]]:
    query_terms = tokens(question)
    candidates = []
    for entry in entries:
        if entry.scene not in ("通用", scene):
            continue
        if category != "全部" and entry.category != category:
            continue
        if status != "全部" and entry.status != status:
            continue
        if not _condition_matches(entry, question, active_condition):
            continue
        overlap = query_terms & tokens(entry.content)
        if len(overlap) >= 2 or overlap & _KEYWORDS:
            score = len(overlap) + 2 * len(overlap & _KEYWORDS)
            candidates.append((entry, score))
    return sorted(candidates, key=lambda match: (-match[1], match[0].id))


def expired(entry: Entry) -> bool:
    return bool(entry.valid_until and date.fromisoformat(entry.valid_until) < date.today())


def conflicts(entries: list[Entry]) -> bool:
    def negative(text: str) -> bool:
        return any(word in text for word in ("不希望", "不需要", "不同意", "没有偏好", "不要"))

    for i, left in enumerate(entries):
        for right in entries[i + 1 :]:
            if left.category != right.category or len(tokens(left.content) & tokens(right.content)) < 2:
                continue
            numbers_left = set(re.findall(r"\d+", left.content))
            numbers_right = set(re.findall(r"\d+", right.content))
            if negative(left.content) != negative(right.content) or (
                numbers_left and numbers_right and numbers_left.isdisjoint(numbers_right)
            ):
                return True
    return False
