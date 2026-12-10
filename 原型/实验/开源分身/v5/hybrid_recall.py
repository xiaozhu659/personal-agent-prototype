"""Generic dense plus BM25 recall for the isolated v5 experiment."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
import re
import unicodedata

from profile_fields import Entry
from retrieval import _eligible_entries


DEFAULT_RECALL_LIMIT = 8
DEFAULT_RRF_K = 60


def lexical_terms(text: str) -> tuple[str, ...]:
    """Tokenize Chinese with character bigrams and keep ASCII alphanumeric runs."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    terms: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", normalized):
        if run.isascii():
            terms.append(run)
        elif len(run) == 1:
            terms.append(run)
        else:
            terms.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tuple(terms)


class BM25Index:
    """Small deterministic BM25 index without a third-party dependency."""

    def __init__(
        self,
        document_ids: Sequence[str],
        documents: Sequence[str],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ):
        if len(document_ids) != len(documents) or not documents:
            raise ValueError("BM25 requires one document per ID")
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("BM25 parameters are invalid")
        self.document_ids = tuple(document_ids)
        self._term_counts = [lexical_terms(document) for document in documents]
        self._lengths = [len(terms) for terms in self._term_counts]
        self._average_length = sum(self._lengths) / len(self._lengths)
        self._document_frequency: dict[str, int] = {}
        for terms in self._term_counts:
            for term in set(terms):
                self._document_frequency[term] = (
                    self._document_frequency.get(term, 0) + 1
                )
        self.k1 = k1
        self.b = b

    def scores(
        self,
        query: str,
        *,
        allowed_ids: set[str] | None = None,
    ) -> dict[str, float]:
        query_terms = lexical_terms(query)
        if not query_terms or not self._average_length:
            return {
                document_id: 0.0
                for document_id in self.document_ids
                if allowed_ids is None or document_id in allowed_ids
            }
        query_counts: dict[str, int] = {}
        for term in query_terms:
            query_counts[term] = query_counts.get(term, 0) + 1
        total_documents = len(self.document_ids)
        results: dict[str, float] = {}
        for document_id, terms, length in zip(
            self.document_ids,
            self._term_counts,
            self._lengths,
        ):
            if allowed_ids is not None and document_id not in allowed_ids:
                continue
            term_counts: dict[str, int] = {}
            for term in terms:
                term_counts[term] = term_counts.get(term, 0) + 1
            score = 0.0
            normalization = self.k1 * (
                1 - self.b + self.b * length / self._average_length
            )
            for term, query_count in query_counts.items():
                frequency = term_counts.get(term, 0)
                if not frequency:
                    continue
                document_frequency = self._document_frequency.get(term, 0)
                inverse_frequency = math.log(
                    1 + (
                        total_documents - document_frequency + 0.5
                    ) / (document_frequency + 0.5)
                )
                score += (
                    query_count
                    * inverse_frequency
                    * frequency
                    * (self.k1 + 1)
                    / (frequency + normalization)
                )
            results[document_id] = score
        return results


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]],
    *,
    limit: int,
    k: int = DEFAULT_RRF_K,
) -> list[tuple[str, float]]:
    if limit <= 0 or k <= 0:
        raise ValueError("RRF limit and k must be positive")
    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    order = 0
    for ranking in rankings:
        seen: set[str] = set()
        for rank, document_id in enumerate(ranking, start=1):
            if document_id in seen:
                continue
            seen.add(document_id)
            scores[document_id] = scores.get(document_id, 0.0) + 1.0 / (k + rank)
            if document_id not in first_seen:
                first_seen[document_id] = order
                order += 1
    ordered = sorted(
        scores,
        key=lambda document_id: (
            -scores[document_id],
            first_seen[document_id],
            document_id,
        ),
    )
    return [(document_id, scores[document_id]) for document_id in ordered[:limit]]


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("vector dimensions are invalid")
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if not left_norm or not right_norm:
        raise ValueError("vector norm is zero")
    return sum(float(a) * float(b) for a, b in zip(left, right)) / (
        left_norm * right_norm
    )


class HybridRetriever:
    """Combine Qwen dense ranks and generic BM25 ranks with RRF."""

    def __init__(
        self,
        entries: Sequence[Entry],
        provider,
        *,
        recall_limit: int = DEFAULT_RECALL_LIMIT,
        rrf_k: int = DEFAULT_RRF_K,
    ):
        if not entries:
            raise ValueError("hybrid retrieval requires entries")
        if recall_limit <= 0:
            raise ValueError("hybrid recall limit must be positive")
        self.entries = tuple(entries)
        self.provider = provider
        self.recall_limit = recall_limit
        self.rrf_k = rrf_k
        self.by_id = {entry.id: entry for entry in self.entries}
        self._vectors = {
            entry.id: vector
            for entry, vector in zip(
                self.entries,
                provider.embed_documents(
                    [entry.content for entry in self.entries]
                ),
            )
        }
        self._bm25 = BM25Index(
            [entry.id for entry in self.entries],
            [entry.content for entry in self.entries],
        )

    def recall(
        self,
        entries: Sequence[Entry],
        question: str,
        provider,
        *,
        scene: str,
        category: str,
        status: str,
        active_condition: str,
        condition_context: str | None = None,
    ) -> tuple[list[Entry], list[dict]]:
        eligible = _eligible_entries(
            list(entries),
            condition_context or question,
            scene,
            category,
            status,
            active_condition,
            condition_gate=True,
            condition_provider=provider,
        )
        eligible_ids = {entry.id for entry in eligible}
        trace = {
            entry.id: {
                "id": entry.id,
                "stage": (
                    "hybrid_recall"
                    if entry.id in eligible_ids
                    else "applicability_gate"
                ),
                "status": entry.status,
                "cosine": None,
                "bm25": None,
                "rrf": None,
                "support_score": None,
                "selected_claim_indexes": [],
            }
            for entry in entries
            if entry.scene in ("通用", scene)
        }
        if not eligible:
            return [], list(trace.values())

        query_vector = provider.embed_query(question)
        dense_scores = {
            entry.id: max(0.0, _cosine(query_vector, self._vectors[entry.id]))
            for entry in eligible
        }
        dense_ranking = sorted(
            eligible_ids,
            key=lambda entry_id: (-dense_scores[entry_id], entry_id),
        )
        bm25_scores = self._bm25.scores(question, allowed_ids=eligible_ids)
        bm25_ranking = sorted(
            eligible_ids,
            key=lambda entry_id: (-bm25_scores[entry_id], entry_id),
        )
        fused = reciprocal_rank_fusion(
            (dense_ranking, bm25_ranking),
            limit=self.recall_limit,
            k=self.rrf_k,
        )
        recalled_ids = [entry_id for entry_id, _score in fused]
        fused_by_id = dict(fused)
        for entry in eligible:
            trace[entry.id]["cosine"] = round(dense_scores[entry.id], 6)
            trace[entry.id]["bm25"] = round(bm25_scores[entry.id], 6)
            trace[entry.id]["rrf"] = (
                round(fused_by_id[entry.id], 8)
                if entry.id in fused_by_id
                else None
            )
        return [self.by_id[entry_id] for entry_id in recalled_ids], list(trace.values())
