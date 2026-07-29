from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeVar

ChunkIdentity = tuple[str, int]
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class RankedRetrievalMetrics:
    document_recall_at_5: float | None
    document_precision_at_5: float | None
    hit_at_1: float | None
    hit_at_5: float | None
    mrr_at_10: float | None
    ndcg_at_10: float | None
    chunk_recall_at_5: float | None


def compute_ranked_retrieval_metrics(
    *,
    retrieved_chunks: Sequence[ChunkIdentity],
    document_relevance: Mapping[str, int],
    chunk_relevance: Mapping[ChunkIdentity, int],
) -> RankedRetrievalMetrics:
    """Calculate per-query ranked metrics after removing duplicate identities."""
    ranked_chunks = _unique(retrieved_chunks)
    ranked_documents = _unique(title for title, _ordinal in ranked_chunks)
    relevant_documents = {title for title, grade in document_relevance.items() if grade > 0}

    if relevant_documents:
        top_documents = ranked_documents[:5]
        relevant_in_top_five = sum(title in relevant_documents for title in top_documents)
        document_recall = relevant_in_top_five / len(relevant_documents)
        document_precision = relevant_in_top_five / len(top_documents) if top_documents else 0.0
        hit_at_1 = float(bool(ranked_documents[:1]) and ranked_documents[0] in relevant_documents)
        hit_at_5 = float(relevant_in_top_five > 0)
        reciprocal_rank = next(
            (
                1.0 / rank
                for rank, title in enumerate(ranked_documents[:10], start=1)
                if title in relevant_documents
            ),
            0.0,
        )
        ndcg = _ndcg_at_10(ranked_documents, document_relevance)
    else:
        document_recall = None
        document_precision = None
        hit_at_1 = None
        hit_at_5 = None
        reciprocal_rank = None
        ndcg = None

    relevant_chunks = {identity for identity, grade in chunk_relevance.items() if grade > 0}
    chunk_recall = (
        sum(identity in relevant_chunks for identity in ranked_chunks[:5]) / len(relevant_chunks)
        if relevant_chunks
        else None
    )
    return RankedRetrievalMetrics(
        document_recall_at_5=document_recall,
        document_precision_at_5=document_precision,
        hit_at_1=hit_at_1,
        hit_at_5=hit_at_5,
        mrr_at_10=reciprocal_rank,
        ndcg_at_10=ndcg,
        chunk_recall_at_5=chunk_recall,
    )


def _ndcg_at_10(ranked_documents: Sequence[str], relevance: Mapping[str, int]) -> float:
    gains = [relevance.get(title, 0) for title in ranked_documents[:10]]
    ideal_gains = sorted((grade for grade in relevance.values() if grade > 0), reverse=True)[:10]
    ideal_dcg = _discounted_cumulative_gain(ideal_gains)
    if ideal_dcg == 0:
        return 0.0
    return _discounted_cumulative_gain(gains) / ideal_dcg


def _discounted_cumulative_gain(grades: Sequence[int]) -> float:
    return float(
        sum(((2**grade) - 1) / math.log2(rank + 1) for rank, grade in enumerate(grades, start=1))
    )


def _unique(items: Iterable[T]) -> list[T]:
    seen: set[T] = set()
    unique: list[T] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique
