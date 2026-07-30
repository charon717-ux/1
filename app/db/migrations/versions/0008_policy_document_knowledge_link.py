"""Link policy documents to knowledge-base documents (Phase 4A API).

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-30

Adds a nullable ``knowledge_document_id`` (UUID, indexed) to ``policy_documents``
so the production ``PolicyVersionProvider`` can resolve a retrieval document_id
to its policy version. Non-destructive; fully revertible.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "policy_documents",
        sa.Column("knowledge_document_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_policy_documents_knowledge",
        "policy_documents",
        ["knowledge_document_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_policy_documents_knowledge", table_name="policy_documents")
    op.drop_column("policy_documents", "knowledge_document_id")
