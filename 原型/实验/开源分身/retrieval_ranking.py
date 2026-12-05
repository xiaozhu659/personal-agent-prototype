"""Pure-Python relevance and importance ranking inspired by GenAgents."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math
import re
import unicodedata
from typing import Callable, Sequence

from profile_fields import Entry
from retrieval import VectorRetrievalUnavailable


VectorProvider = Callable[[str], Sequence[float]]
DEFAULT_WEIGHTS = (0.0, 1.0, 0.5)
# Historical experiment-only constants; production retrieval no longer accepts
# candidates from cosine thresholds.
LEGACY_SEMANTIC_ACCEPT_SCORE = 0.58
LEGACY_SEMANTIC_RELATIVE_MARGIN = 0.06


@dataclass(frozen=True)
class RankedEntry:
    entry: Entry
    score: float
    relevance: float


def char_ngrams(text: str) -> set[str]:
    """Lexical features for relevance ranking only, never for conditions."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())
    terms: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", compact):
        if run.isascii():
            terms.add(run)
        else:
            terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def hashed_vector(text: str, size: int = 96) -> list[float]:
    """Deterministic local character vector; it is not a semantic model."""
    if size < 8:
        raise ValueError("vector size is too small")
    vector = [0.0] * size
    for term in char_ngrams(text):
        slot = sum((index + 1) * ord(char) for index, char in enumerate(term)) % size
        vector[slot] += 1.0
    return vector


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    try:
        left_vector = tuple(float(value) for value in left)
        right_vector = tuple(float(value) for value in right)
    except (TypeError, ValueError) as error:
        raise VectorRetrievalUnavailable("向量包含非数值") from error
    if not left_vector or not right_vector:
        raise VectorRetrievalUnavailable("查询或文档向量为空")
    if len(left_vector) != len(right_vector):
        raise VectorRetrievalUnavailable("查询与文档向量维度不一致")
    if not all(math.isfinite(value) for value in (*left_vector, *right_vector)):
        raise VectorRetrievalUnavailable("查询或文档向量包含非有限值")
    left_norm = math.sqrt(sum(value ** 2 for value in left_vector))
    right_norm = math.sqrt(sum(value ** 2 for value in right_vector))
    if not left_norm or not right_norm:
        raise VectorRetrievalUnavailable("查询或文档向量为零长度")
    return sum(a * b for a, b in zip(left_vector, right_vector)) / (
        left_norm * right_norm
    )


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    low, high = min(values), max(values)
    return [0.5] * len(values) if high == low else [
        (value - low) / (high - low) for value in values
    ]


def _importance(entry: Entry) -> float:
    return {"高":1.0,"中":0.66,"低":0.33,"未评估":0.5}.get(entry.confidence, 0.5)


def _recentness(entry: Entry, today: date) -> float:
    try:
        recorded = date.fromisoformat((entry.last_confirmed_at or entry.recorded_at)[:10])
    except (TypeError, ValueError):
        return 0.0
    return 0.99 ** max(0, (today - recorded).days)


def rank_eligible(entries: Sequence[Entry], question: str, *, limit: int,
                  vector_provider: VectorProvider | None, weights: tuple[float, float, float],
                  today: date) -> list[RankedEntry]:
    if vector_provider is not None:
        try:
            query_vector = list(vector_provider(question))
        except Exception as error:
            raise VectorRetrievalUnavailable("查询向量编码失败") from error
        vector_rows = []
        for entry in entries:
            try:
                document_vector = list(vector_provider(entry.content))
            except Exception as error:
                raise VectorRetrievalUnavailable("文档向量编码失败") from error
            relevance = max(0.0, cosine(document_vector, query_vector))
            vector_rows.append(RankedEntry(entry, relevance, relevance))
        top_score = max((row.relevance for row in vector_rows), default=0.0)
        accepted = [
            row for row in vector_rows
            if row.relevance >= LEGACY_SEMANTIC_ACCEPT_SCORE
            and top_score - row.relevance <= LEGACY_SEMANTIC_RELATIVE_MARGIN
        ]
        return sorted(accepted, key=lambda row: (-row.score, row.entry.id))[:limit]

    query_terms = char_ngrams(question)
    raw = []
    for entry in entries:
        terms = char_ngrams(entry.content)
        lexical = len(query_terms & terms) / max(1, len(query_terms | terms))
        raw.append(lexical)
    keep = [index for index, score in enumerate(raw) if score > 0]
    if not keep or limit == 0:
        return []
    recency = _minmax([_recentness(entries[i], today) for i in keep])
    relevance = _minmax([raw[i] for i in keep])
    importance = _minmax([_importance(entries[i]) for i in keep])
    ranked = [RankedEntry(entries[i], weights[0] * recency[pos]
                          + weights[1] * relevance[pos]
                          + weights[2] * importance[pos], raw[i])
              for pos, i in enumerate(keep)]
    return sorted(ranked, key=lambda row: (-row.score, row.entry.id))[:limit]
