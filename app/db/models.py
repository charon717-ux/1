from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class RequirementDraftRecord(Base):
    __tablename__ = "requirement_drafts"
    __table_args__ = (Index("ix_requirement_scope", "jurisdiction_id", "scenario_type"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[dict[str, Any]] = mapped_column(JSON)
    source_type: Mapped[str] = mapped_column(String(16), index=True)
    department_alias: Mapped[dict[str, Any]] = mapped_column(JSON)
    jurisdiction_id: Mapped[str] = mapped_column(String(128), index=True)
    jurisdiction_value: Mapped[dict[str, Any]] = mapped_column(JSON)
    scenario_type: Mapped[str] = mapped_column(String(128), index=True)
    scenario_value: Mapped[dict[str, Any]] = mapped_column(JSON)
    business_problem: Mapped[dict[str, Any]] = mapped_column(JSON)
    requirement_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    data_classification: Mapped[str] = mapped_column(String(32), index=True)
    processing_status: Mapped[str] = mapped_column(String(32), index=True)
    human_review_status: Mapped[str] = mapped_column(String(32), index=True)
    workflow_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class KnowledgeDocumentRecord(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index(
            "ix_knowledge_scope",
            "jurisdiction_id",
            "department_id",
            "effective_from",
            "effective_to",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(200))
    document_type: Mapped[str] = mapped_column(String(64), index=True)
    jurisdiction_id: Mapped[str] = mapped_column(String(128), index=True)
    department_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    scenario_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_level: Mapped[str] = mapped_column(String(64))
    authority_level: Mapped[str] = mapped_column(String(64))
    data_classification: Mapped[str] = mapped_column(String(32), index=True)
    permission_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    version: Mapped[str] = mapped_column(String(64))
    checksum: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class KnowledgeChunkRecord(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        Index("ix_knowledge_chunks_document_ordinal", "document_id", "ordinal", unique=True),
        Index("ix_knowledge_chunks_semantic_profile", "semantic_embedding_profile"),
    )

    chunk_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        index=True,
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    start_char: Mapped[int] = mapped_column(Integer)
    end_char: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(16).with_variant(JSON(), "sqlite"))
    semantic_embedding: Mapped[list[float] | None] = mapped_column(
        VECTOR(1024).with_variant(JSON(none_as_null=True), "sqlite"), nullable=True
    )
    semantic_embedding_profile: Mapped[str | None] = mapped_column(String(128), nullable=True)
    semantic_embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    semantic_embedding_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    permission_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EvidenceReferenceRecord(Base):
    __tablename__ = "evidence_references"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        index=True,
    )
    chunk_id: Mapped[str] = mapped_column(String(128), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    quoted_summary: Mapped[str] = mapped_column(String(500))
    supports_claim: Mapped[str] = mapped_column(String(500))
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    jurisdiction_id: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CapabilityProfileRecord(Base):
    __tablename__ = "capability_profiles"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    provider_alias: Mapped[str] = mapped_column(String(200), index=True)
    capability_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    supported_scenarios: Mapped[list[str]] = mapped_column(JSON, default=list)
    supported_regions: Mapped[list[str]] = mapped_column(JSON, default=list)
    equipment_capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    data_capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    platform_capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    operation_capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    public_qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    public_cases: Mapped[list[str]] = mapped_column(JSON, default=list)
    constraints: Mapped[list[str]] = mapped_column(JSON, default=list)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_synthetic: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ScenarioTemplateRecord(Base):
    __tablename__ = "scenario_templates"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    scenario_type: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    version: Mapped[str] = mapped_column(String(32))
    required_fields: Mapped[list[str]] = mapped_column(JSON, default=list)
    optional_fields: Mapped[list[str]] = mapped_column(JSON, default=list)
    recommended_questions: Mapped[list[str]] = mapped_column(JSON, default=list)
    typical_stakeholders: Mapped[list[str]] = mapped_column(JSON, default=list)
    typical_outputs: Mapped[list[str]] = mapped_column(JSON, default=list)
    required_evidence_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    forbidden_assumptions: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AgentRunRecord(Base):
    __tablename__ = "agent_runs"

    run_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    requirement_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("requirement_drafts.id", ondelete="CASCADE"),
        index=True,
    )
    workflow_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), index=True)
    current_node: Mapped[str] = mapped_column(String(128), default="start")
    revision_count: Mapped[int] = mapped_column(Integer, default=0)
    max_revision_count: Mapped[int] = mapped_column(Integer, default=2)
    result_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    human_review_status: Mapped[str] = mapped_column(String(32), default="pending")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class AgentStepRecord(Base):
    __tablename__ = "agent_steps"

    step_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("agent_runs.run_id", ondelete="CASCADE"),
        index=True,
    )
    requirement_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    step_name: Mapped[str] = mapped_column(String(128), index=True)
    agent_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    tool_calls: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    input_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class UploadedDocumentRecord(Base):
    __tablename__ = "uploaded_documents"

    document_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    filename: Mapped[str] = mapped_column(String(120))
    extension: Mapped[str] = mapped_column(String(16), index=True)
    declared_mime: Mapped[str] = mapped_column(String(160))
    detected_mime: Mapped[str] = mapped_column(String(160))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    data_classification: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    security_report: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    retention_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DocumentAuditEventRecord(Base):
    __tablename__ = "document_audit_events"

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("uploaded_documents.document_id", ondelete="CASCADE"),
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    outcome: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class InterviewSessionRecord(Base):
    __tablename__ = "interview_sessions"

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    requirement_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("requirement_drafts.id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), index=True)
    source_ref: Mapped[str | None] = mapped_column(String(256), nullable=True)
    question_round: Mapped[int] = mapped_column(Integer, default=0)
    max_question_rounds: Mapped[int] = mapped_column(Integer)
    prompt_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class InterviewMessageRecord(Base):
    __tablename__ = "interview_messages"

    message_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("interview_sessions.session_id", ondelete="CASCADE"),
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(16), index=True)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# ---------------------------------------------------------------------------
# Phase 4A -- policy-evidence trust chain
# ---------------------------------------------------------------------------
class PolicyDocumentRecord(Base):
    __tablename__ = "policy_documents"
    __table_args__ = (
        Index("ix_policy_documents_family", "policy_family_id"),
        Index("ix_policy_documents_number", "document_number"),
    )

    policy_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    policy_family_id: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(512))
    normalized_title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    document_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Link to the knowledge-base document (UUID) this policy describes. Lets the
    # production PolicyVersionProvider resolve a retrieval document_id to a
    # policy version. Nullable so synthetic/backfilled data is not forced.
    knowledge_document_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    issuing_authorities: Mapped[list[str]] = mapped_column(JSON, default=list)
    policy_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    jurisdiction_scope: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    original_file_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    media_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class PolicyVersionRecord(Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        Index("ix_policy_versions_policy", "policy_id"),
        Index("ix_policy_versions_status", "status"),
        Index("ix_policy_versions_effective", "effective_from", "effective_to"),
        UniqueConstraint("version_id", name="uq_policy_version_id"),
    )

    version_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(128))
    version_label: Mapped[str] = mapped_column(String(128))
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="unknown")
    status_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    issuing_authorities: Mapped[list[str]] = mapped_column(JSON, default=list)
    jurisdiction_scope: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source_document_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    parser_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(32), default="deterministic")
    metadata_confidence: Mapped[float] = mapped_column(default=0.0)
    requires_human_review: Mapped[bool] = mapped_column(default=False)
    review_status: Mapped[str] = mapped_column(String(32), default="auto_extracted")
    supersedes_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    superseded_by_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    amends_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    amended_by_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    repeals_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    repealed_by_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    references_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class JurisdictionScopeRecord(Base):
    __tablename__ = "policy_jurisdiction_scopes"
    __table_args__ = (Index("ix_jurisdiction_country", "country_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    province_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    city_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    district_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    named_regions: Mapped[list[str]] = mapped_column(JSON, default=list)
    organization_scope: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scope_description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extraction_source: Mapped[str] = mapped_column(String(32), default="unknown")
    confidence: Mapped[float] = mapped_column(default=0.0)
    requires_human_review: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PolicyVersionRelationRecord(Base):
    __tablename__ = "policy_version_relations"
    __table_args__ = (
        Index("ix_pvr_source", "source_version_id"),
        Index("ix_pvr_target", "target_version_id"),
    )

    relation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    source_version_id: Mapped[str] = mapped_column(String(128), index=True)
    target_version_id: Mapped[str] = mapped_column(String(128), index=True)
    relation_type: Mapped[str] = mapped_column(String(32), default="unknown")
    evidence_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(32), default="deterministic")
    confidence: Mapped[float] = mapped_column(default=0.0)
    confirmed_by_human: Mapped[bool] = mapped_column(default=False)
    is_candidate: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EvidenceReferenceV2Record(Base):
    __tablename__ = "evidence_references_v2"
    __table_args__ = (
        Index("ix_evidence_v2_document", "document_id"),
        Index("ix_evidence_v2_version", "version_id"),
    )

    evidence_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(Uuid)
    policy_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    version_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(String(512))
    document_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    issuing_authorities: Mapped[list[str]] = mapped_column(JSON, default=list)
    locator: Mapped[dict[str, Any]] = mapped_column(JSON)
    excerpt: Mapped[str] = mapped_column(Text)
    jurisdiction_scope: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    policy_status: Mapped[str] = mapped_column(String(32), default="unknown")
    applicability: Mapped[dict[str, Any]] = mapped_column(JSON)
    retrieval_score: Mapped[float | None] = mapped_column(nullable=True)
    rerank_score: Mapped[float | None] = mapped_column(nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_document_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_support_status: Mapped[str] = mapped_column(String(32), default="unverifiable")
    requires_human_review: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# ---------------------------------------------------------------------------
# F2.7 Agent Conversation State — server-side session memory
# ---------------------------------------------------------------------------
class ConversationStateRecord(Base):
    __tablename__ = "conversation_states"

    conversation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    turn_index: Mapped[int] = mapped_column(Integer, default=0)
    last_action: Mapped[str] = mapped_column(String(32))
    original_message: Mapped[str] = mapped_column(Text)
    # Structured payload — the full ConversationState serialised as JSON.
    state_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
