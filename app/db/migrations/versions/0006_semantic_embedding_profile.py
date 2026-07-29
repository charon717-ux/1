"""Add the non-destructive phase-eight semantic embedding profile.

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEMANTIC_DIMENSIONS = 1024


def upgrade() -> None:
    bind = op.get_bind()
    is_postgresql = bind.dialect.name == "postgresql"
    embedding_type: sa.types.TypeEngine[object]
    embedding_type = VECTOR(SEMANTIC_DIMENSIONS) if is_postgresql else sa.JSON(none_as_null=True)
    with op.batch_alter_table("knowledge_chunks") as batch_op:
        batch_op.add_column(sa.Column("semantic_embedding", embedding_type, nullable=True))
        batch_op.add_column(sa.Column("semantic_embedding_profile", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("semantic_embedding_model", sa.String(128), nullable=True))
        batch_op.add_column(
            sa.Column("semantic_embedding_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index(
            "ix_knowledge_chunks_semantic_profile", ["semantic_embedding_profile"]
        )
    if is_postgresql:
        op.execute(
            "CREATE INDEX ix_knowledge_chunks_semantic_hnsw "
            "ON knowledge_chunks USING hnsw (semantic_embedding vector_cosine_ops) "
            "WHERE semantic_embedding IS NOT NULL"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_semantic_hnsw")
    with op.batch_alter_table("knowledge_chunks") as batch_op:
        batch_op.drop_index("ix_knowledge_chunks_semantic_profile")
        batch_op.drop_column("semantic_embedding_updated_at")
        batch_op.drop_column("semantic_embedding_model")
        batch_op.drop_column("semantic_embedding_profile")
        batch_op.drop_column("semantic_embedding")
