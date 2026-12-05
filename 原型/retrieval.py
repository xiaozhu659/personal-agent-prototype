"""Local profile retrieval with evidence support reranking."""

from datetime import date
import math
import re
import unicodedata
from collections.abc import Sequence
from typing import Protocol

from profile_fields import Entry, SCENE


class VectorProvider(Protocol):
    def embed_query(self, text: str) -> Sequence[float]: ...

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


class EvidenceProvider(VectorProvider, Protocol):
    def score_support(
        self, question: str, documents: Sequence[str],
    ) -> Sequence[float]: ...


class VectorRetrievalUnavailable(RuntimeError):
    """The explicitly selected vector retrieval path could not complete."""


_COMMON = frozenset("宿舍 室友 如何 怎么 想要 希望 是否 可以 什么 需要 平时 一起 时间 被测 测用 用户".split())
_KEYWORDS = frozenset(
    "床位 换床 作息 起床 早起 晚睡 关灯 灯光 外放 噪音 音量 清洁 轮值 借用 耳机 门禁 "
    "储物 返校 电费 分摊 访客 留宿".split()
)
SEMANTIC_RECALL_LIMIT = 8
SUPPORT_ACCEPT_SCORE = 0.8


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


def _eligible_entries(
    entries: list[Entry], question: str, scene: str, category: str,
    status: str, active_condition: str,
) -> list[Entry]:
    eligible = []
    for entry in entries:
        if entry.scene not in ("通用", scene):
            continue
        if category != "全部" and entry.category != category:
            continue
        if status != "全部" and entry.status != status:
            continue
        if not _condition_matches(entry, question, active_condition):
            continue
        eligible.append(entry)
    return eligible


def _keyword_candidates(
    entries: list[Entry], query_terms: set[str],
) -> list[tuple[Entry, int]]:
    candidates = []
    for entry in entries:
        overlap = query_terms & tokens(entry.content)
        if len(overlap) >= 2 or overlap & _KEYWORDS:
            score = len(overlap) + 2 * len(overlap & _KEYWORDS)
            candidates.append((entry, score))
    return candidates


def _validated_vector(values: Sequence[float], *, label: str) -> tuple[float, ...]:
    try:
        vector = tuple(float(value) for value in values)
    except (TypeError, ValueError) as error:
        raise VectorRetrievalUnavailable(f"{label}向量包含非数值") from error
    if not vector or not all(math.isfinite(value) for value in vector):
        raise VectorRetrievalUnavailable(f"{label}向量为空或包含非有限值")
    return vector


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    left_vector = _validated_vector(left, label="查询")
    right_vector = _validated_vector(right, label="文档")
    if len(left_vector) != len(right_vector):
        raise VectorRetrievalUnavailable("查询与文档向量维度不一致")
    left_norm = math.sqrt(sum(value ** 2 for value in left_vector))
    right_norm = math.sqrt(sum(value ** 2 for value in right_vector))
    if not left_norm or not right_norm:
        raise VectorRetrievalUnavailable("查询或文档向量为零长度")
    return sum(a * b for a, b in zip(left_vector, right_vector)) / (
        left_norm * right_norm
    )


def _semantic_recall(
    entries: list[Entry], question: str, provider: VectorProvider,
) -> list[tuple[Entry, float]]:
    if not entries:
        return []
    try:
        query_vector = provider.embed_query(question)
        document_vectors = provider.embed_documents([entry.content for entry in entries])
    except VectorRetrievalUnavailable:
        raise
    except Exception as error:
        raise VectorRetrievalUnavailable("本地向量编码失败") from error
    if len(document_vectors) != len(entries):
        raise VectorRetrievalUnavailable("嵌入提供器返回的文档向量数量不正确")

    scored = []
    for entry, document_vector in zip(entries, document_vectors):
        scored.append((entry, max(0.0, _cosine(query_vector, document_vector))))

    if not scored:
        return []
    scored.sort(key=lambda match: (-match[1], match[0].id))
    return scored[:SEMANTIC_RECALL_LIMIT]


def _supported_candidates(
    candidates: list[tuple[Entry, float]], question: str, provider: object,
) -> list[tuple[Entry, float]]:
    if not candidates:
        return []
    scores = _support_scores(candidates, question, provider)
    return [
        (entry, score)
        for (entry, _recall_score), score in zip(candidates, scores)
        if score >= SUPPORT_ACCEPT_SCORE
    ]


def _support_scores(
    candidates: list[tuple[Entry, float]], question: str, provider: object,
) -> list[float]:
    """Score every recalled document against the complete question once."""
    scorer = getattr(provider, "score_support", None)
    if not callable(scorer):
        raise VectorRetrievalUnavailable("向量检索模式缺少支持性重排提供器")
    documents = [_support_document(entry) for entry, _score in candidates]
    try:
        raw_scores = list(scorer(question.strip(), documents))
    except VectorRetrievalUnavailable:
        raise
    except Exception as error:
        raise VectorRetrievalUnavailable("本地支持性重排失败") from error
    if len(raw_scores) != len(candidates):
        raise VectorRetrievalUnavailable("支持性重排返回的分数数量不正确")
    scores = []
    for raw_score in raw_scores:
        try:
            score = float(raw_score)
        except (TypeError, ValueError) as error:
            raise VectorRetrievalUnavailable("支持性重排分数包含非数值") from error
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise VectorRetrievalUnavailable("支持性重排分数不在 0 到 1 之间")
        scores.append(score)
    return scores


def _support_document(entry: Entry) -> str:
    return (
        f"类别：{entry.category}\n"
        f"适用条件：{entry.condition or '无'}\n"
        f"记录：{entry.content}"
    )


def search_entries(
    entries: list[Entry], question: str, scene: str = SCENE,
    category: str = "全部", status: str = "全部", active_condition: str = "",
    vector_provider: EvidenceProvider | None = None, *,
    retrieval_mode: str | None = None,
) -> list[tuple[Entry, float]]:
    eligible = _eligible_entries(
        entries, question, scene, category, status, active_condition,
    )
    mode = retrieval_mode or ("vector" if vector_provider is not None else "keyword")
    if mode == "vector":
        if vector_provider is None:
            raise VectorRetrievalUnavailable("向量检索模式缺少嵌入提供器")
        recalled = _semantic_recall(eligible, question, vector_provider)
        candidates = _supported_candidates(recalled, question, vector_provider)
    elif mode == "keyword":
        candidates = _keyword_candidates(eligible, tokens(question))
    else:
        raise ValueError("检索模式必须是 vector 或 keyword")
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
