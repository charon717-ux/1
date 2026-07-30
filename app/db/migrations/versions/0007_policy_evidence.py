"""Phase 4A policy-evidence trust chain tables.

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-30

Adds page-level locators to ``knowledge_chunks`` and creates the policy
documents / versions / jurisdiction scopes / version relations / evidence
references V2 tables. No destructive operations; fully revertible.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Page-level locators on the existing chunk table (non-destructive).
    with op.batch_alter_table("knowledge_chunks") as batch_op:
        batch_op.add_column(sa.Column("page_start", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("page_end", sa.Integer(), nullable=True))

    # 2. Policy documents (logical identity).
    op.create_table(
        "policy_documents",
        sa.Column("policy_id", sa.String(128), primary_key=True),
        sa.Column("policy_family_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("normalized_title", sa.String(512), nullable=True),
        sa.Column("document_number", sa.String(128), nullable=True),
        sa.Column("issuing_authorities", sa.JSON(), nullable=False),
        sa.Column("policy_level", sa.String(64), nullable=True),
        sa.Column("jurisdiction_scope", sa.JSON(), nullable=True),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("source_type", sa.String(64), nullable=True),
        sa.Column("original_file_name", sa.String(256), nullable=True),
        sa.Column("media_type", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_policy_documents_family", "policy_documents", ["policy_family_id"])
    op.create_index("ix_policy_documents_number", "policy_documents", ["document_number"])

    # 3. Policy versions (concrete published versions).
    op.create_table(
        "policy_versions",
        sa.Column("version_id", sa.String(128), primary_key=True),
        sa.Column("policy_id", sa.String(128), nullable=False),
        sa.Column("version_label", sa.String(128), nullable=False),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("status_as_of", sa.Date(), nullable=True),
        sa.Column("issuing_authorities", sa.JSON(), nullable=False),
        sa.Column("jurisdiction_scope", sa.JSON(), nullable=True),
        sa.Column("source_document_hash", sa.String(64), nullable=True),
        sa.Column("parser_version", sa.String(64), nullable=True),
        sa.Column(
            "extraction_method", sa.String(32), nullable=False, server_default="deterministic"
        ),
        sa.Column("metadata_confidence", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="auto_extracted"),
        sa.Column("supersedes_version_ids", sa.JSON(), nullable=False),
        sa.Column("superseded_by_version_ids", sa.JSON(), nullable=False),
        sa.Column("amends_version_ids", sa.JSON(), nullable=False),
        sa.Column("amended_by_version_ids", sa.JSON(), nullable=False),
        sa.Column("repeals_version_ids", sa.JSON(), nullable=False),
        sa.Column("repealed_by_version_ids", sa.JSON(), nullable=False),
        sa.Column("references_version_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_policy_versions_policy", "policy_versions", ["policy_id"])
    op.create_index("ix_policy_versions_status", "policy_versions", ["status"])
    op.create_index(
        "ix_policy_versions_effective", "policy_versions", ["effective_from", "effective_to"]
    )
    # Unique constraint on version_id (matches the ORM UniqueConstraint). Created
    # on both SQLite and PostgreSQL; SQLite does not support ADD CONSTRAINT after
    # table creation, but it does support CREATE UNIQUE INDEX.
    op.create_index("uq_policy_version_id", "policy_versions", ["version_id"], unique=True)

    # 4. Jurisdiction scopes.
    op.create_table(
        "policy_jurisdiction_scopes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("scope_key", sa.String(128), nullable=False),
        sa.Column("country_code", sa.String(8), nullable=True),
        sa.Column("province_codes", sa.JSON(), nullable=False),
        sa.Column("city_codes", sa.JSON(), nullable=False),
        sa.Column("district_codes", sa.JSON(), nullable=False),
        sa.Column("named_regions", sa.JSON(), nullable=False),
        sa.Column("organization_scope", sa.String(128), nullable=True),
        sa.Column("scope_description", sa.String(512), nullable=True),
        sa.Column("extraction_source", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_jurisdiction_country", "policy_jurisdiction_scopes", ["country_code"])
    # Unique constraint on scope_key (matches the ORM unique=True). Created on
    # both SQLite and PostgreSQL for the same reason as uq_policy_version_id.
    op.create_index(
        "uq_jurisdiction_scope_key", "policy_jurisdiction_scopes", ["scope_key"], unique=True
    )

    # 5. Policy version relations.
    op.create_table(
        "policy_version_relations",
        sa.Column("relation_id", sa.String(128), primary_key=True),
        sa.Column("source_version_id", sa.String(128), nullable=False),
        sa.Column("target_version_id", sa.String(128), nullable=False),
        sa.Column("relation_type", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("evidence_reference", sa.String(512), nullable=True),
        sa.Column(
            "extraction_method", sa.String(32), nullable=False, server_default="deterministic"
        ),
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("confirmed_by_human", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_candidate", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pvr_source", "policy_version_relations", ["source_version_id"])
    op.create_index("ix_pvr_target", "policy_version_relations", ["target_version_id"])

    # 6. Evidence references V2.
    op.create_table(
        "evidence_references_v2",
        sa.Column("evidence_id", sa.String(128), primary_key=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.String(128), nullable=True),
        sa.Column("version_id", sa.String(128), nullable=True),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("document_number", sa.String(128), nullable=True),
        sa.Column("issuing_authorities", sa.JSON(), nullable=False),
        sa.Column("locator", sa.JSON(), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("jurisdiction_scope", sa.JSON(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("policy_status", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("applicability", sa.JSON(), nullable=False),
        sa.Column("retrieval_score", sa.Float(), nullable=True),
        sa.Column("rerank_score", sa.Float(), nullable=True),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("source_document_hash", sa.String(64), nullable=True),
        sa.Column(
            "evidence_support_status", sa.String(32), nullable=False, server_default="unverifiable"
        ),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_v2_document", "evidence_references_v2", ["document_id"])
    op.create_index("ix_evidence_v2_version", "evidence_references_v2", ["version_id"])


def downgrade() -> None:
    op.drop_table("evidence_references_v2")
    op.drop_table("policy_version_relations")
    op.drop_table("policy_jurisdiction_scopes")
    op.drop_table("policy_versions")
    op.drop_table("policy_documents")
    with op.batch_alter_table("knowledge_chunks") as batch_op:
        batch_op.drop_column("page_end")
        batch_op.drop_column("page_start")
