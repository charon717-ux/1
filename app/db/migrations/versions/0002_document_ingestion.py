"""Add uploaded document metadata and audit tables.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uploaded_documents",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(120), nullable=False),
        sa.Column("extension", sa.String(16), nullable=False),
        sa.Column("declared_mime", sa.String(160), nullable=False),
        sa.Column("detected_mime", sa.String(160), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("data_classification", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("parser_metadata", sa.JSON(), nullable=False),
        sa.Column("security_report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("document_id", name="pk_uploaded_documents"),
    )
    for column in ("extension", "content_hash", "data_classification", "status"):
        op.create_index(f"ix_uploaded_documents_{column}", "uploaded_documents", [column])

    op.create_table(
        "document_audit_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("summary", sa.String(256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["uploaded_documents.document_id"],
            name="fk_document_audit_events_document_id_uploaded_documents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name="pk_document_audit_events"),
    )
    op.create_index(
        "ix_document_audit_events_document_id", "document_audit_events", ["document_id"]
    )
    op.create_index("ix_document_audit_events_event_type", "document_audit_events", ["event_type"])


def downgrade() -> None:
    op.drop_table("document_audit_events")
    op.drop_table("uploaded_documents")
