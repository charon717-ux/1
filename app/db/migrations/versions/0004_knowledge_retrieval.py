"""Add filtered hybrid knowledge retrieval with pgvector.

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSIONS = 16


def upgrade() -> None:
    bind = op.get_bind()
    is_postgresql = bind.dialect.name == "postgresql"
    if is_postgresql:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    permission_type: sa.types.TypeEngine[object]
    permission_type = JSONB() if is_postgresql else sa.JSON()
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.add_column(
            sa.Column(
                "permission_tags",
                permission_type,
                nullable=False,
                server_default=sa.text("'[]'"),
            )
        )

    embedding_type: sa.types.TypeEngine[object]
    embedding_type = VECTOR(EMBEDDING_DIMENSIONS) if is_postgresql else sa.JSON()
    op.create_table(
        "knowledge_chunks",
        sa.Column("chunk_id", sa.String(128), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
        sa.Column("embedding", embedding_type, nullable=False),
        sa.Column("permission_tags", permission_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_documents.id"],
            name="fk_knowledge_chunks_document_id_knowledge_documents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("chunk_id", name="pk_knowledge_chunks"),
    )
    op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])
    op.create_index(
        "ix_knowledge_chunks_document_ordinal",
        "knowledge_chunks",
        ["document_id", "ordinal"],
        unique=True,
    )
    op.create_index(
        "ix_knowledge_retrieval_scope",
        "knowledge_documents",
        [
            "jurisdiction_id",
            "department_id",
            "data_classification",
            "effective_from",
            "effective_to",
        ],
    )
    if is_postgresql:
        op.execute(
            "CREATE INDEX ix_knowledge_chunks_embedding_hnsw "
            "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)"
        )
        op.execute(
            "CREATE INDEX ix_knowledge_chunks_content_fts "
            "ON knowledge_chunks USING gin (to_tsvector('simple', content))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_content_fts")
        op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_embedding_hnsw")
    op.drop_index("ix_knowledge_retrieval_scope", table_name="knowledge_documents")
    op.drop_table("knowledge_chunks")
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.drop_column("permission_tags")
