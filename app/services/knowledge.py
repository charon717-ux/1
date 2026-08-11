from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime, time
from typing import Literal

from app.repositories.knowledge import KnowledgeRepository
from app.retrieval.chunking import DeterministicTextChunker
from app.retrieval.embedding import (
    TOKEN_PATTERN,
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
)
from app.retrieval.reranking import Reranker, RerankerError
from app.schemas.documents import ParsedPage, SecurityDecision
from app.schemas.domain import DataClassification, EvidenceReference
from app.schemas.retrieval import (
    KnowledgeChunk,
    KnowledgeDocumentCreate,
    KnowledgeDocumentListResponse,
    KnowledgeIndexResponse,
    RetrievalCandidate,
    RetrievalHit,
    RetrievalQuery,
    RetrievalResponse,
    StoredKnowledgeDocument,
)
from app.security.content import ContentSecurityGateway


class KnowledgeRetrievalError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class KnowledgeRetrievalService:
    def __init__(
        self,
        *,
        repository: KnowledgeRepository,
        chunker: DeterministicTextChunker | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        reranker: Reranker | None = None,
        reranker_candidate_limit: int = 20,
        retrieval_mode: Literal["keyword", "vector", "hybrid"] = "hybrid",
        keyword_weight: float = 0.45,
        vector_weight: float = 0.55,
        security_gateway: ContentSecurityGateway | None = None,
    ) -> None:
        self._repository = repository
        self._chunker = chunker or DeterministicTextChunker()
        self._embedding_provider = embedding_provider or DeterministicHashEmbeddingProvider()
        self._reranker = reranker
        self._reranker_candidate_limit = reranker_candidate_limit
        self._retrieval_mode = retrieval_mode
        if keyword_weight < 0 or vector_weight < 0 or keyword_weight + vector_weight <= 0:
            raise ValueError("retrieval weights must be non-negative with a positive sum")
        weight_total = keyword_weight + vector_weight
        self._keyword_weight = keyword_weight / weight_total
        self._vector_weight = vector_weight / weight_total
        self._security_gateway = security_gateway or ContentSecurityGateway()

    async def ingest(
        self,
        request: KnowledgeDocumentCreate,
        pages: list[ParsedPage] | None = None,
    ) -> KnowledgeIndexResponse:
        if request.data_classification not in {
            DataClassification.PUBLIC,
            DataClassification.SYNTHETIC,
        }:
            raise KnowledgeRetrievalError(
                code="KNOWLEDGE_CLASSIFICATION_NOT_ALLOWED",
                message="Only public or synthetic knowledge is allowed",
                status_code=422,
            )
        security_report = self._security_gateway.evaluate(
            text=request.content,
            data_classification=request.data_classification,
            malware_status="not_configured",
        )
        if security_report.decision is not SecurityDecision.ACCEPT:
            raise KnowledgeRetrievalError(
                code="KNOWLEDGE_CONTENT_QUARANTINED",
                message="Knowledge content failed the security precheck",
                status_code=422,
            )

        checksum = hashlib.sha256(request.content.encode("utf-8")).hexdigest()
        document = StoredKnowledgeDocument(
            title=request.title,
            document_type=request.document_type,
            jurisdiction_id=request.jurisdiction_id,
            department_id=request.department_id,
            scenario_types=request.scenario_types,
            effective_from=request.effective_from,
            effective_to=request.effective_to,
            source_url=request.source_url,
            source_level=request.source_level,
            authority_level=request.authority_level,
            data_classification=request.data_classification,
            permission_tags=request.permission_tags,
            version=request.version,
            checksum=checksum,
        )
        split_chunks = self._chunker.split(request.content, pages=pages)
        if not split_chunks:
            raise KnowledgeRetrievalError(
                code="KNOWLEDGE_CONTENT_EMPTY",
                message="Knowledge content has no indexable text",
                status_code=422,
            )
        active_embeddings = await self._embedding_provider.embed_documents(
            [chunk.content for chunk in split_chunks]
        )
        if self._embedding_provider.profile_name == "semantic_v2":
            baseline_embeddings = await DeterministicHashEmbeddingProvider().embed_documents(
                [chunk.content for chunk in split_chunks]
            )
            semantic_embeddings: list[list[float] | None] = list(active_embeddings)
        else:
            baseline_embeddings = active_embeddings
            semantic_embeddings = [None] * len(split_chunks)
        chunks = [
            KnowledgeChunk(
                chunk_id=f"{document.document_id.hex}:{chunk.ordinal:04d}",
                document_id=document.document_id,
                ordinal=chunk.ordinal,
                content=chunk.content,
                start_char=chunk.start_char,
                end_char=chunk.end_char,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                embedding=baseline_embedding,
                semantic_embedding=semantic_embedding,
                semantic_embedding_profile=(
                    self._embedding_provider.profile_name
                    if semantic_embedding is not None
                    else None
                ),
                semantic_embedding_model=(
                    self._embedding_provider.model_name if semantic_embedding is not None else None
                ),
                permission_tags=document.permission_tags,
            )
            for chunk, baseline_embedding, semantic_embedding in zip(
                split_chunks,
                baseline_embeddings,
                semantic_embeddings,
                strict=True,
            )
        ]
        await self._repository.save(document, chunks)
        return KnowledgeIndexResponse(
            document_id=document.document_id,
            chunk_count=len(chunks),
            checksum=checksum,
            embedding_model=self._embedding_provider.model_name,
        )

    async def search(self, query: RetrievalQuery) -> RetrievalResponse:
        security_report = self._security_gateway.evaluate(
            text=query.query,
            data_classification=DataClassification.SYNTHETIC,
            malware_status="not_configured",
        )
        if security_report.decision is not SecurityDecision.ACCEPT:
            raise KnowledgeRetrievalError(
                code="RETRIEVAL_QUERY_REJECTED",
                message="Retrieval query failed the security precheck",
                status_code=422,
            )
        query_embedding = await self._embedding_provider.embed_query(query.query)
        candidates = await self._repository.list_candidates(
            query,
            query_embedding,
            embedding_profile=self._embedding_provider.profile_name,
            embedding_model=self._embedding_provider.model_name,
        )
        ranked_pairs = [
            (self._rank(candidate, query, query_embedding), candidate.chunk.content)
            for candidate in candidates
        ]
        ranked_pairs.sort(key=lambda item: (-item[0].hybrid_score, item[0].evidence.chunk_id))
        reranker_used = False
        fallback_reason = None
        if self._reranker is not None and ranked_pairs:
            pool = ranked_pairs[: self._reranker_candidate_limit]
            try:
                reranked = await self._reranker.rerank(
                    query.query,
                    [content for _, content in pool],
                    top_n=len(pool),
                )
                score_by_index = {item.index: item.score for item in reranked}
                updated_pool = []
                for index, (hit, content) in enumerate(pool):
                    score = score_by_index.get(index)
                    final_score = (
                        hit.hybrid_score
                        if score is None
                        else (0.35 * hit.hybrid_score) + (0.65 * score)
                    )
                    updated_pool.append(
                        (
                            hit.model_copy(
                                update={"rerank_score": score, "final_score": final_score}
                            ),
                            content,
                        )
                    )
                updated_pool.sort(
                    key=lambda item: (-item[0].final_score, item[0].evidence.chunk_id)
                )
                ranked_pairs = [*updated_pool, *ranked_pairs[len(pool) :]]
                reranker_used = True
            except RerankerError:
                fallback_reason = "RERANKER_FAILED"
        reranker_model = self._reranker.model_name if reranker_used and self._reranker else None
        return RetrievalResponse(
            filtered_candidate_count=len(candidates),
            results=[hit for hit, _ in ranked_pairs[: query.limit]],
            retrieval_mode=self._retrieval_mode,
            embedding_model=self._embedding_provider.model_name,
            embedding_profile=self._embedding_provider.profile_name,
            reranker_used=reranker_used,
            reranker_model=reranker_model,
            fallback_reason=fallback_reason,
        )

    async def list_indexed_documents(
        self, *, limit: int, offset: int
    ) -> KnowledgeDocumentListResponse:
        """Return safe metadata for persisted, indexable public knowledge only.

        This read path intentionally bypasses retrieval ranking and never exposes
        source content, checksums, embeddings, permission tags, or scores.
        """

        total, items = await self._repository.list_indexed_documents(limit=limit, offset=offset)
        return KnowledgeDocumentListResponse(total=total, items=items)

    def _rank(
        self,
        candidate: RetrievalCandidate,
        query: RetrievalQuery,
        query_embedding: list[float],
    ) -> RetrievalHit:
        keyword_score = candidate.keyword_score
        if keyword_score is None:
            keyword_score = _keyword_score(query.query, candidate.chunk.content)
        vector_score = candidate.vector_score
        if vector_score is None:
            vector_score = _cosine_similarity(query_embedding, candidate.ranking_embedding)
        keyword_score = max(0.0, min(float(keyword_score), 1.0))
        vector_score = max(-1.0, min(float(vector_score), 1.0))
        semantic_score = (vector_score + 1.0) / 2.0
        if self._retrieval_mode == "keyword":
            hybrid_score = keyword_score
        elif self._retrieval_mode == "vector":
            hybrid_score = semantic_score
        else:
            hybrid_score = max(
                0.0,
                min(
                    (self._keyword_weight * keyword_score) + (self._vector_weight * semantic_score),
                    1.0,
                ),
            )
        effective_at = None
        if candidate.document.effective_from is not None:
            effective_at = datetime.combine(
                candidate.document.effective_from,
                time.min,
                tzinfo=UTC,
            )
        return RetrievalHit(
            evidence=EvidenceReference(
                document_id=candidate.document.document_id,
                chunk_id=candidate.chunk.chunk_id,
                title=candidate.document.title,
                source_url=candidate.document.source_url,
                quoted_summary=candidate.chunk.content[:500],
                supports_claim="Provides scoped supporting evidence for the requested scenario",
                effective_at=effective_at,
                jurisdiction_id=candidate.document.jurisdiction_id,
            ),
            chunk=candidate.chunk,
            keyword_score=keyword_score,
            vector_score=vector_score,
            hybrid_score=hybrid_score,
            final_score=hybrid_score,
        )


def _keyword_score(query: str, content: str) -> float:
    query_tokens = set(TOKEN_PATTERN.findall(query.casefold()))
    if not query_tokens:
        return 0.0
    content_tokens = set(TOKEN_PATTERN.findall(content.casefold()))
    return len(query_tokens & content_tokens) / len(query_tokens)


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return numerator / (left_norm * right_norm)
