from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from pydantic import AnyHttpUrl, Field, model_validator

from app.schemas.domain import DataClassification, EvidenceReference, StrictModel


class KnowledgeDocumentCreate(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=500_000)
    document_type: str = Field(min_length=1, max_length=64)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_types: list[str] = Field(min_length=1, max_length=20)
    effective_from: date | None = None
    effective_to: date | None = None
    source_url: AnyHttpUrl | None = None
    source_level: str = Field(min_length=1, max_length=64)
    authority_level: str = Field(min_length=1, max_length=64)
    data_classification: DataClassification
    permission_tags: list[str] = Field(min_length=1, max_length=20)
    version: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_effective_dates(self) -> KnowledgeDocumentCreate:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not be earlier than effective_from")
        return self


class StoredKnowledgeDocument(StrictModel):
    document_id: UUID = Field(default_factory=uuid4)
    title: str
    document_type: str
    jurisdiction_id: str
    department_id: str | None
    scenario_types: list[str]
    effective_from: date | None
    effective_to: date | None
    source_url: AnyHttpUrl | None
    source_level: str
    authority_level: str
    data_classification: DataClassification
    permission_tags: list[str]
    version: str
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class KnowledgeChunk(StrictModel):
    chunk_id: str = Field(min_length=1, max_length=128)
    document_id: UUID
    ordinal: int = Field(ge=0)
    content: str = Field(min_length=1, max_length=2_000)
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    embedding: list[float] = Field(min_length=4, max_length=4_096)
    semantic_embedding: list[float] | None = Field(default=None, min_length=4, max_length=4_096)
    semantic_embedding_profile: str | None = Field(default=None, max_length=128)
    semantic_embedding_model: str | None = Field(default=None, max_length=128)
    permission_tags: list[str] = Field(min_length=1, max_length=20)


class KnowledgeIndexResponse(StrictModel):
    document_id: UUID
    chunk_count: int = Field(ge=1)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    embedding_model: str = Field(min_length=1, max_length=128)


class IndexedKnowledgeDocument(StrictModel):
    """Safe metadata for a document that already has persisted RAG chunks."""

    document_id: UUID
    title: str = Field(min_length=1, max_length=200)
    document_type: str = Field(min_length=1, max_length=64)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    source_url: AnyHttpUrl | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    indexed_chunk_count: int = Field(ge=1)
    indexed_at: datetime


class KnowledgeDocumentListResponse(StrictModel):
    total: int = Field(ge=0)
    items: list[IndexedKnowledgeDocument] = Field(default_factory=list)


class RetrievalQuery(StrictModel):
    query: str = Field(min_length=1, max_length=2_000)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    as_of: date
    allowed_classifications: list[DataClassification] = Field(min_length=1, max_length=3)
    permission_tags: list[str] = Field(min_length=1, max_length=20)
    limit: int = Field(default=5, ge=1, le=20)


class RetrievalCandidate(StrictModel):
    document: StoredKnowledgeDocument
    chunk: KnowledgeChunk
    keyword_score: float | None = Field(default=None, ge=0.0)
    vector_score: float | None = Field(default=None, ge=-1.0, le=1.0)
    ranking_embedding: list[float] = Field(min_length=4, max_length=4_096)


class RetrievalHit(StrictModel):
    evidence: EvidenceReference
    chunk: KnowledgeChunk
    keyword_score: float = Field(ge=0.0, le=1.0)
    vector_score: float = Field(ge=-1.0, le=1.0)
    hybrid_score: float = Field(ge=0.0, le=1.0)
    rerank_score: float | None = Field(default=None, ge=0.0, le=1.0)
    final_score: float = Field(default=0.0, ge=0.0, le=1.0)


class RetrievalResponse(StrictModel):
    filtered_candidate_count: int = Field(ge=0)
    results: list[RetrievalHit] = Field(default_factory=list)
    retrieval_mode: str = "hybrid"
    embedding_model: str = "fake-hash-embedding-v1"
    embedding_profile: str = "legacy_hash_v1"
    reranker_used: bool = False
    reranker_model: str | None = None
    fallback_reason: str | None = None
