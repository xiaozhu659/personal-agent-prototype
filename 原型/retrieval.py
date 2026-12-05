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
SUPPORT_FACET_ACCEPT_SCORE = 0.7
SUPPORT_RELATIVE_MARGIN = 0.12
CATEGORY_INSTANCE_MIN_COSINE = 0.55
CATEGORY_INSTANCE_MIN_GAP = 0.15
_FACET_SEPARATOR = re.compile(r"[，,；;]+")
_MULTI_FACET_MARKER = re.compile(
    r"(?:既[^，。！？；,?!;]+(?:又|也)|"
    r"[，,；;]\s*(?:又|也|还|同时|并且|另外|而且))"
)
_GENERIC_QUESTION_FACET = re.compile(
    r"^(?:请问|那么|那)?(?:应该|需要|可以|要|通常|一般)?"
    r"(?:提前|事先|具体|再)?"
    r"(?:怎么|如何|做什么|怎么办|怎么处理|怎么协调|是否|有没有|会不会|能不能)"
    r"[^，。！？；、,?!;]*[？?]?$"
)
_CATEGORY_INSTANCE_QUESTION = re.compile(
    r"(?:什么|哪种|哪类)(?!时候|时间|日期)(?:类型|种类|项目)?"
    r"[\u4e00-\u9fff]{1,8}"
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


def _question_key(text: str) -> str:
    return re.sub(r"[\s。.!?？；;，,]+", "", normalized(text))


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
    _queries, score_columns = _support_score_matrix(
        candidates, question, provider,
    )
    full_scores = score_columns[0]
    top_full_score = max(full_scores)
    facet_columns = score_columns[1:]
    top_recall_score = candidates[0][1]
    second_recall_score = candidates[1][1] if len(candidates) > 1 else 0.0
    category_instance_fallback = (
        bool(_CATEGORY_INSTANCE_QUESTION.search(question))
        and top_recall_score >= CATEGORY_INSTANCE_MIN_COSINE
        and top_recall_score - second_recall_score >= CATEGORY_INSTANCE_MIN_GAP
    )

    supported = []
    for index, (entry, _recall_score) in enumerate(candidates):
        full_score = full_scores[index]
        facet_score = max(
            (column[index] for column in facet_columns),
            default=0.0,
        )
        accepted_by_full_question = (
            full_score >= SUPPORT_ACCEPT_SCORE
            and top_full_score - full_score <= SUPPORT_RELATIVE_MARGIN
        )
        accepted_by_facet = facet_score >= SUPPORT_FACET_ACCEPT_SCORE
        accepted_by_category_instance = category_instance_fallback and index == 0
        if (
            accepted_by_full_question
            or accepted_by_facet
            or accepted_by_category_instance
        ):
            supported.append((entry, max(full_score, facet_score)))
    return supported


def _support_score_matrix(
    candidates: list[tuple[Entry, float]], question: str, provider: object,
) -> tuple[tuple[str, ...], list[list[float]]]:
    """Return support queries and validated score columns for the candidates."""
    scorer = getattr(provider, "score_support", None)
    if not callable(scorer):
        raise VectorRetrievalUnavailable("向量检索模式缺少支持性重排提供器")
    documents = [_support_document(entry) for entry, _score in candidates]
    queries = _support_queries(question)
    score_columns = []
    for support_query in queries:
        try:
            raw_scores = list(scorer(support_query, documents))
        except VectorRetrievalUnavailable:
            raise
        except Exception as error:
            raise VectorRetrievalUnavailable("本地支持性重排失败") from error
        if len(raw_scores) != len(candidates):
            raise VectorRetrievalUnavailable("支持性重排返回的分数数量不正确")
        validated_column = []
        for raw_score in raw_scores:
            try:
                score = float(raw_score)
            except (TypeError, ValueError) as error:
                raise VectorRetrievalUnavailable("支持性重排分数包含非数值") from error
            if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                raise VectorRetrievalUnavailable("支持性重排分数不在 0 到 1 之间")
            validated_column.append(score)
        score_columns.append(validated_column)
    return queries, score_columns


def _support_queries(question: str) -> tuple[str, ...]:
    """Score a multi-facet question against each explicit content clause."""
    full_query = question.strip()
    if not _MULTI_FACET_MARKER.search(full_query):
        return (full_query,)
    facets = []
    for raw_facet in _FACET_SEPARATOR.split(full_query):
        facet = raw_facet.strip(" 。.!?？；;，,")
        facet = re.sub(r"^(?:又|也|还|并且|同时|另外|而且)", "", facet).strip()
        if len(_compact(facet)) < 4 or _GENERIC_QUESTION_FACET.fullmatch(facet):
            continue
        if _question_key(facet) != _question_key(full_query):
            facets.append(facet)
    return tuple(dict.fromkeys((full_query, *facets)))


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
