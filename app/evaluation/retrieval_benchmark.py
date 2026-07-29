from __future__ import annotations

import argparse
import asyncio
import hashlib
from datetime import UTC, date, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import Field

from app.config import Settings
from app.evaluation.retrieval_metrics import compute_ranked_retrieval_metrics
from app.provider_factory import build_embedding_provider, build_reranker
from app.repositories.knowledge import InMemoryKnowledgeRepository
from app.retrieval.embedding import (
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
    EmbeddingProviderError,
)
from app.retrieval.reranking import DeterministicLexicalReranker, Reranker, RerankerError
from app.schemas.domain import DataClassification, StrictModel
from app.schemas.retrieval import KnowledgeDocumentCreate, RetrievalQuery
from app.services.knowledge import KnowledgeRetrievalService

DEFAULT_DATASET = Path("data/eval/retrieval_benchmark_v2.json")
DEFAULT_JSON_REPORT = Path("data/eval/results/retrieval-benchmark-v2.json")
DEFAULT_MARKDOWN_REPORT = Path("docs/retrieval-benchmark-v2.md")


class BenchmarkDocument(StrictModel):
    document_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5_000)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_types: list[str] = Field(min_length=1, max_length=10)
    data_classification: DataClassification
    source_url: str | None = None


class BenchmarkQuery(StrictModel):
    query_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=1_000)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    relevant_document_ids: dict[str, int] = Field(min_length=1, max_length=10)


class RetrievalBenchmarkDataset(StrictModel):
    version: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    documents: list[BenchmarkDocument] = Field(min_length=30, max_length=100)
    queries: list[BenchmarkQuery] = Field(min_length=100, max_length=500)


class BenchmarkMetricSet(StrictModel):
    recall_at_5: float
    precision_at_5: float
    hit_at_1: float
    hit_at_5: float
    mrr_at_10: float
    ndcg_at_10: float
    average_latency_ms: float


class BenchmarkStrategyReport(StrictModel):
    strategy: Literal["keyword", "vector", "hybrid", "hybrid_rerank"]
    provider: str
    embedding_model: str
    reranker_model: str | None = None
    query_count: int
    metrics: BenchmarkMetricSet


class RetrievalBenchmarkReport(StrictModel):
    dataset_version: str
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluator_version: str = "retrieval-ablation-v2"
    runtime_profile: Literal["offline_diagnostic", "real"]
    generated_at: datetime
    document_count: int
    query_count: int
    strategies: list[BenchmarkStrategyReport]
    limitations: list[str]


def load_benchmark(path: Path) -> tuple[RetrievalBenchmarkDataset, str]:
    raw = path.read_bytes()
    return (
        RetrievalBenchmarkDataset.model_validate_json(raw),
        hashlib.sha256(raw).hexdigest(),
    )


class RetrievalBenchmarkRunner:
    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider | None = None,
        reranker: Reranker | None = None,
        runtime_profile: Literal["offline_diagnostic", "real"] = "offline_diagnostic",
    ) -> None:
        self._embedding_provider = embedding_provider
        self._reranker = reranker
        self._runtime_profile = runtime_profile

    async def run(
        self,
        dataset: RetrievalBenchmarkDataset,
        dataset_sha256: str,
    ) -> RetrievalBenchmarkReport:
        reports = []
        for strategy in ("keyword", "vector", "hybrid", "hybrid_rerank"):
            reports.append(await self._run_strategy(dataset, strategy))
        return RetrievalBenchmarkReport(
            dataset_version=dataset.version,
            dataset_sha256=dataset_sha256,
            runtime_profile=self._runtime_profile,
            generated_at=datetime.now(UTC),
            document_count=len(dataset.documents),
            query_count=len(dataset.queries),
            strategies=reports,
            limitations=self._limitations(),
        )

    def _limitations(self) -> list[str]:
        common = [
            "Public entries use bounded official summaries; synthetic entries are clearly labeled."
        ]
        if self._runtime_profile == "real":
            return [
                *common,
                "Real results only apply to the configured provider, models and this benchmark.",
                "Provider cost is not estimated when the upstream response omits billing metadata.",
            ]
        return [
            "This is a deterministic offline ablation, not a real semantic-model result.",
            *common,
            "The lexical reranker only validates the rerank path and is not a production reranker.",
        ]

    async def _run_strategy(
        self,
        dataset: RetrievalBenchmarkDataset,
        strategy: Literal["keyword", "vector", "hybrid", "hybrid_rerank"],
    ) -> BenchmarkStrategyReport:
        repository = InMemoryKnowledgeRepository()
        embedding = (
            self._embedding_provider
            if strategy != "keyword" and self._embedding_provider is not None
            else DeterministicHashEmbeddingProvider(dimensions=256)
        )
        reranker = None
        if strategy == "hybrid_rerank":
            reranker = self._reranker or DeterministicLexicalReranker()
        service = KnowledgeRetrievalService(
            repository=repository,
            embedding_provider=embedding,
            retrieval_mode="hybrid" if strategy == "hybrid_rerank" else strategy,
            reranker=reranker,
            reranker_candidate_limit=20,
        )
        title_by_id: dict[str, str] = {}
        for document in dataset.documents:
            title_by_id[document.document_id] = document.title
            await service.ingest(
                KnowledgeDocumentCreate(
                    title=document.title,
                    content=document.content,
                    document_type="benchmark_reference",
                    jurisdiction_id=document.jurisdiction_id,
                    department_id=document.department_id,
                    scenario_types=document.scenario_types,
                    effective_from=date(2024, 1, 1),
                    effective_to=None,
                    source_url=document.source_url,
                    source_level=(
                        "official_public_summary"
                        if document.data_classification is DataClassification.PUBLIC
                        else "synthetic_benchmark"
                    ),
                    authority_level=(
                        "reference_only"
                        if document.data_classification is DataClassification.PUBLIC
                        else "non_authoritative"
                    ),
                    data_classification=document.data_classification,
                    permission_tags=["public"],
                    version="benchmark-v2",
                )
            )

        metric_rows = []
        latencies = []
        for query in dataset.queries:
            started = perf_counter()
            response = await service.search(
                RetrievalQuery(
                    query=query.text,
                    jurisdiction_id=query.jurisdiction_id,
                    department_id=query.department_id,
                    scenario_type=query.scenario_type,
                    as_of=date(2026, 7, 20),
                    allowed_classifications=[
                        DataClassification.PUBLIC,
                        DataClassification.SYNTHETIC,
                    ],
                    permission_tags=["public"],
                    limit=10,
                )
            )
            if (
                self._runtime_profile == "real"
                and strategy == "hybrid_rerank"
                and (response.fallback_reason is not None or not response.reranker_used)
            ):
                raise RerankerError("Real benchmark aborted because reranking did not complete")
            latencies.append((perf_counter() - started) * 1000)
            relevance = {
                title_by_id[document_id]: grade
                for document_id, grade in query.relevant_document_ids.items()
            }
            metric_rows.append(
                compute_ranked_retrieval_metrics(
                    retrieved_chunks=[
                        (hit.evidence.title, _chunk_ordinal(hit.evidence.chunk_id))
                        for hit in response.results
                    ],
                    document_relevance=relevance,
                    chunk_relevance={},
                )
            )

        count = len(metric_rows)
        metrics = BenchmarkMetricSet(
            recall_at_5=sum(row.document_recall_at_5 or 0 for row in metric_rows) / count,
            precision_at_5=sum(row.document_precision_at_5 or 0 for row in metric_rows) / count,
            hit_at_1=sum(row.hit_at_1 or 0 for row in metric_rows) / count,
            hit_at_5=sum(row.hit_at_5 or 0 for row in metric_rows) / count,
            mrr_at_10=sum(row.mrr_at_10 or 0 for row in metric_rows) / count,
            ndcg_at_10=sum(row.ndcg_at_10 or 0 for row in metric_rows) / count,
            average_latency_ms=sum(latencies) / len(latencies),
        )
        return BenchmarkStrategyReport(
            strategy=strategy,
            provider=(
                "openai_compatible"
                if self._runtime_profile == "real" and strategy != "keyword"
                else "deterministic_offline"
            ),
            embedding_model=embedding.model_name,
            reranker_model=(
                reranker.model_name if strategy == "hybrid_rerank" and reranker else None
            ),
            query_count=count,
            metrics=metrics,
        )


def _chunk_ordinal(chunk_id: str) -> int:
    return int(chunk_id.rsplit(":", maxsplit=1)[-1])


def render_markdown(report: RetrievalBenchmarkReport) -> str:
    lines = [
        "# 阶段 8 检索消融评测",
        "",
        f"- 数据集：`{report.dataset_version}`",
        f"- 数据集 SHA-256：`{report.dataset_sha256}`",
        f"- 运行档位：`{report.runtime_profile}`",
        f"- 文档：{report.document_count}",
        f"- 查询：{report.query_count}",
        "",
        "| 策略 | Recall@5 | Precision@5 | Hit@1 | MRR@10 | nDCG@10 | 平均延迟 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for strategy in report.strategies:
        metric = strategy.metrics
        lines.append(
            f"| {strategy.strategy} | {metric.recall_at_5:.2%} | "
            f"{metric.precision_at_5:.2%} | {metric.hit_at_1:.2%} | "
            f"{metric.mrr_at_10:.2%} | {metric.ndcg_at_10:.2%} | "
            f"{metric.average_latency_ms:.2f} ms |"
        )
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report.limitations)
    return "\n".join(lines) + "\n"


async def _run(args: argparse.Namespace) -> None:
    dataset, checksum = load_benchmark(args.dataset)
    if args.profile == "real":
        settings = Settings()
        if settings.embedding_provider != "openai_compatible":
            raise ValueError("real benchmark requires LARA_EMBEDDING_PROVIDER=openai_compatible")
        reranker = build_reranker(settings)
        if reranker is None:
            raise ValueError("real benchmark requires a configured reranker")
        runner = RetrievalBenchmarkRunner(
            embedding_provider=build_embedding_provider(settings),
            reranker=reranker,
            runtime_profile="real",
        )
    else:
        runner = RetrievalBenchmarkRunner()
    report = await runner.run(dataset, checksum)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(report.model_dump_json(indent=2), encoding="utf-8", newline="\n")
    args.markdown_output.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    print(
        f"dataset={report.dataset_version} documents={report.document_count} "
        f"queries={report.query_count} profile={report.runtime_profile}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the stage-eight retrieval ablation")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--json-output", type=Path, default=DEFAULT_JSON_REPORT)
    parser.add_argument("--markdown-output", type=Path, default=DEFAULT_MARKDOWN_REPORT)
    parser.add_argument("--profile", choices=("offline", "real"), default="offline")
    args = parser.parse_args()
    try:
        asyncio.run(_run(args))
    except (EmbeddingProviderError, RerankerError, ValueError) as exc:
        print(f"benchmark_error={exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
