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
CONDITION_ACCEPT_SCORE = 0.8
GENERIC_CONDITIONS = frozenset(("", "无特定条件", "通用", "不限"))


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
    """Return only deterministically established condition matches."""
    return _condition_decision(entry, question, active_condition) is True


def _condition_decision(
    entry: Entry, question: str, active_condition: str,
) -> bool | None:
    """Resolve explicit conditions before asking a semantic provider."""
    trigger = _compact(entry.condition)
    if trigger in GENERIC_CONDITIONS:
        return True
    if active_condition:
        return trigger == _compact(active_condition)
    compact_question = _compact(question)
    if trigger not in compact_question:
        return None
    negated = re.search(
        r"(?:不|没|并非|不是|无需)[^，。！？；、,?!;]{0,12}"
        + re.escape(trigger),
        compact_question,
    )
    return not negated


def _semantic_condition_decisions(
    entries: list[Entry],
    question: str,
    provider: object | None,
) -> dict[str, bool]:
    if not entries or provider is None:
        return {}
    scorer = getattr(provider, "score_condition_applicability", None)
    if not callable(scorer):
        return {}
    conditions = [entry.condition for entry in entries]
    try:
        raw_scores = list(scorer(question.strip(), conditions))
    except VectorRetrievalUnavailable:
        raise
    except Exception as error:
        raise VectorRetrievalUnavailable("条件适用性语义判定失败") from error
    if len(raw_scores) != len(entries):
        raise VectorRetrievalUnavailable("条件适用性返回的分数数量不正确")
    decisions: dict[str, bool] = {}
    for entry, raw_score in zip(entries, raw_scores):
        try:
            score = float(raw_score)
        except (TypeError, ValueError) as error:
            raise VectorRetrievalUnavailable("条件适用性分数包含非数值") from error
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise VectorRetrievalUnavailable("条件适用性分数不在 0 到 1 之间")
        decisions[entry.id] = score >= CONDITION_ACCEPT_SCORE
    return decisions


def _eligible_entries(
    entries: list[Entry], question: str, scene: str, category: str,
    status: str, active_condition: str,
    *, condition_gate: bool = True, condition_provider: object | None = None,
) -> list[Entry]:
    candidates = []
    for entry in entries:
        if entry.scene not in ("通用", scene):
            continue
        if category != "全部" and entry.category != category:
            continue
        if status != "全部" and entry.status != status:
            continue
        candidates.append(entry)
    if not condition_gate:
        return candidates

    decisions = {
        entry.id: _condition_decision(entry, question, active_condition)
        for entry in candidates
    }
    unresolved = [
        entry for entry in candidates if decisions[entry.id] is None
    ]
    decisions.update(_semantic_condition_decisions(
        unresolved,
        question,
        condition_provider,
    ))
    return [
        entry
        for entry in candidates
        if decisions.get(entry.id) is True
    ]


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
    return entry.content


def _initial_trace(
    entries: list[Entry], eligible: list[Entry], scene: str,
) -> dict[str, dict]:
    eligible_ids = {entry.id for entry in eligible}
    trace: dict[str, dict] = {}
    for entry in entries:
        if entry.scene not in ("通用", scene):
            continue
        trace[entry.id] = {
            "id": entry.id,
            "stage": (
                "embedding_recall" if entry.id in eligible_ids
                else "applicability_gate"
            ),
            "category": entry.category,
            "status": entry.status,
            "has_condition": _compact(entry.condition) not in (
                "", "无特定条件", "通用", "不限",
            ),
            "cosine": None,
            "support_score": None,
        }
    return trace


def recall_semantic_candidates(
    entries: list[Entry], question: str, provider: VectorProvider, *,
    scene: str = SCENE, category: str = "全部", status: str = "全部",
    active_condition: str = "", condition_gate: bool = True,
) -> tuple[list[Entry], list[tuple[Entry, float]], list[dict]]:
    """Recall top semantic candidates without deciding support."""
    eligible = _eligible_entries(
        entries, question, scene, category, status, active_condition,
        condition_gate=condition_gate,
        condition_provider=provider if condition_gate else None,
    )
    trace = _initial_trace(entries, eligible, scene)
    recalled = _semantic_recall(eligible, question, provider)
    for entry, cosine in recalled:
        trace[entry.id]["cosine"] = round(cosine, 6)
    return eligible, recalled, list(trace.values())


def search_entries_traced(
    entries: list[Entry], question: str, scene: str = SCENE,
    category: str = "全部", status: str = "全部", active_condition: str = "",
    vector_provider: EvidenceProvider | None = None, *,
    retrieval_mode: str | None = None,
) -> tuple[list[tuple[Entry, float]], list[dict]]:
    """Same decisions as search_entries, plus a per-entry stage trace.

    Stages: applicability_gate (dropped before recall), embedding_recall (not in
    top-N), support_rerank (recalled but below the accept score), accepted.
    The trace carries ids, stages and scores only, never profile text.
    """
    mode = retrieval_mode or ("vector" if vector_provider is not None else "keyword")
    eligible = _eligible_entries(
        entries, question, scene, category, status, active_condition,
        condition_provider=vector_provider if mode == "vector" else None,
    )
    trace = _initial_trace(entries, eligible, scene)
    if mode == "vector":
        if vector_provider is None:
            raise VectorRetrievalUnavailable("向量检索模式缺少嵌入提供器")
        recalled = _semantic_recall(eligible, question, vector_provider)
        scores = _support_scores(recalled, question, vector_provider) if recalled else []
        candidates = []
        for (entry, cosine), score in zip(recalled, scores):
            row = trace[entry.id]
            row["cosine"] = round(cosine, 6)
            row["support_score"] = round(score, 6)
            if score >= SUPPORT_ACCEPT_SCORE:
                row["stage"] = "accepted"
                candidates.append((entry, score))
            else:
                row["stage"] = "support_rerank"
    elif mode == "keyword":
        candidates = _keyword_candidates(eligible, tokens(question))
        for entry, _score in candidates:
            trace[entry.id]["stage"] = "accepted"
    else:
        raise ValueError("检索模式必须是 vector 或 keyword")
    ordered = sorted(candidates, key=lambda match: (-match[1], match[0].id))
    return ordered, list(trace.values())


def search_entries(
    entries: list[Entry], question: str, scene: str = SCENE,
    category: str = "全部", status: str = "全部", active_condition: str = "",
    vector_provider: EvidenceProvider | None = None, *,
    retrieval_mode: str | None = None,
) -> list[tuple[Entry, float]]:
    ordered, _trace = search_entries_traced(
        entries, question, scene, category, status, active_condition,
        vector_provider, retrieval_mode=retrieval_mode,
    )
    return ordered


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
