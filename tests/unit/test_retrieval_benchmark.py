from __future__ import annotations

import pytest

from app.evaluation.build_retrieval_benchmark import build_dataset
from app.evaluation.retrieval_benchmark import RetrievalBenchmarkRunner
from app.retrieval.reranking import RerankerError


def test_stage_eight_benchmark_has_shared_corpus_and_more_than_one_hundred_queries() -> None:
    dataset = build_dataset()

    assert len(dataset.documents) == 30
    assert len(dataset.queries) == 120
    assert sum(document.data_classification == "public" for document in dataset.documents) == 4
    assert all(query.relevant_document_ids for query in dataset.queries)


async def test_stage_eight_ablation_runs_four_explicit_strategies() -> None:
    dataset = build_dataset()

    report = await RetrievalBenchmarkRunner().run(dataset, "a" * 64)

    assert report.runtime_profile == "offline_diagnostic"
    assert report.query_count == 120
    assert {strategy.strategy for strategy in report.strategies} == {
        "keyword",
        "vector",
        "hybrid",
        "hybrid_rerank",
    }
    reranked = next(
        strategy for strategy in report.strategies if strategy.strategy == "hybrid_rerank"
    )
    assert reranked.reranker_model == "deterministic-lexical-reranker-v1"


async def test_real_benchmark_aborts_instead_of_reporting_reranker_fallback() -> None:
    class FailingReranker:
        model_name = "failing-reranker"

        async def rerank(self, query: str, documents: list[str], *, top_n: int):  # type: ignore[no-untyped-def]
            del query, documents, top_n
            raise RerankerError()

    dataset = build_dataset()
    runner = RetrievalBenchmarkRunner(
        reranker=FailingReranker(),
        runtime_profile="real",
    )

    with pytest.raises(RerankerError, match="aborted"):
        await runner.run(dataset, "a" * 64)
