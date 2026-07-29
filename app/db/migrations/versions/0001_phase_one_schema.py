"""Create phase-one domain tables.

Revision ID: 0001
Revises: None
Create Date: 2026-07-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "requirement_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.JSON(), nullable=False),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("department_alias", sa.JSON(), nullable=False),
        sa.Column("jurisdiction_id", sa.String(128), nullable=False),
        sa.Column("jurisdiction_value", sa.JSON(), nullable=False),
        sa.Column("scenario_type", sa.String(128), nullable=False),
        sa.Column("scenario_value", sa.JSON(), nullable=False),
        sa.Column("business_problem", sa.JSON(), nullable=False),
        sa.Column("requirement_data", sa.JSON(), nullable=False),
        sa.Column("data_classification", sa.String(32), nullable=False),
        sa.Column("processing_status", sa.String(32), nullable=False),
        sa.Column("human_review_status", sa.String(32), nullable=False),
        sa.Column("workflow_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_drafts"),
    )
    op.create_index("ix_requirement_drafts_source_type", "requirement_drafts", ["source_type"])
    op.create_index(
        "ix_requirement_drafts_jurisdiction_id", "requirement_drafts", ["jurisdiction_id"]
    )
    op.create_index("ix_requirement_drafts_scenario_type", "requirement_drafts", ["scenario_type"])
    op.create_index(
        "ix_requirement_drafts_data_classification",
        "requirement_drafts",
        ["data_classification"],
    )
    op.create_index(
        "ix_requirement_drafts_processing_status", "requirement_drafts", ["processing_status"]
    )
    op.create_index(
        "ix_requirement_drafts_human_review_status",
        "requirement_drafts",
        ["human_review_status"],
    )
    op.create_index(
        "ix_requirement_scope", "requirement_drafts", ["jurisdiction_id", "scenario_type"]
    )

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("document_type", sa.String(64), nullable=False),
        sa.Column("jurisdiction_id", sa.String(128), nullable=False),
        sa.Column("department_id", sa.String(128), nullable=True),
        sa.Column("scenario_types", sa.JSON(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("source_level", sa.String(64), nullable=False),
        sa.Column("authority_level", sa.String(64), nullable=False),
        sa.Column("data_classification", sa.String(32), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_documents"),
        sa.UniqueConstraint("checksum", name="uq_knowledge_documents_checksum"),
    )
    for column in (
        "document_type",
        "jurisdiction_id",
        "department_id",
        "data_classification",
        "checksum",
    ):
        op.create_index(f"ix_knowledge_documents_{column}", "knowledge_documents", [column])
    op.create_index(
        "ix_knowledge_scope",
        "knowledge_documents",
        ["jurisdiction_id", "department_id", "effective_from", "effective_to"],
    )

    op.create_table(
        "capability_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider_alias", sa.String(200), nullable=False),
        sa.Column("capability_types", sa.JSON(), nullable=False),
        sa.Column("supported_scenarios", sa.JSON(), nullable=False),
        sa.Column("supported_regions", sa.JSON(), nullable=False),
        sa.Column("equipment_capabilities", sa.JSON(), nullable=False),
        sa.Column("data_capabilities", sa.JSON(), nullable=False),
        sa.Column("platform_capabilities", sa.JSON(), nullable=False),
        sa.Column("operation_capabilities", sa.JSON(), nullable=False),
        sa.Column("public_qualifications", sa.JSON(), nullable=False),
        sa.Column("public_cases", sa.JSON(), nullable=False),
        sa.Column("constraints", sa.JSON(), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_capability_profiles"),
    )
    op.create_index(
        "ix_capability_profiles_provider_alias", "capability_profiles", ["provider_alias"]
    )

    op.create_table(
        "scenario_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scenario_type", sa.String(128), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("required_fields", sa.JSON(), nullable=False),
        sa.Column("optional_fields", sa.JSON(), nullable=False),
        sa.Column("recommended_questions", sa.JSON(), nullable=False),
        sa.Column("typical_stakeholders", sa.JSON(), nullable=False),
        sa.Column("typical_outputs", sa.JSON(), nullable=False),
        sa.Column("required_evidence_types", sa.JSON(), nullable=False),
        sa.Column("forbidden_assumptions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_scenario_templates"),
        sa.UniqueConstraint("scenario_type", name="uq_scenario_templates_scenario_type"),
    )
    op.create_index("ix_scenario_templates_scenario_type", "scenario_templates", ["scenario_type"])

    op.create_table(
        "evidence_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("quoted_summary", sa.String(500), nullable=False),
        sa.Column("supports_claim", sa.String(500), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("jurisdiction_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_documents.id"],
            name="fk_evidence_references_document_id_knowledge_documents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_evidence_references"),
    )
    for column in ("document_id", "chunk_id", "jurisdiction_id"):
        op.create_index(f"ix_evidence_references_{column}", "evidence_references", [column])

    op.create_table(
        "agent_runs",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_version", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirement_drafts.id"],
            name="fk_agent_runs_requirement_id_requirement_drafts",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", name="pk_agent_runs"),
    )
    op.create_index("ix_agent_runs_requirement_id", "agent_runs", ["requirement_id"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    op.create_table(
        "agent_steps",
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=True),
        sa.Column("step_name", sa.String(128), nullable=False),
        sa.Column("agent_name", sa.String(128), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("tool_calls", sa.JSON(), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=True),
        sa.Column("output_summary", sa.Text(), nullable=True),
        sa.Column("model_name", sa.String(128), nullable=True),
        sa.Column("prompt_version", sa.String(64), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.run_id"],
            name="fk_agent_steps_run_id_agent_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("step_id", name="pk_agent_steps"),
    )
    for column in ("run_id", "requirement_id", "step_name", "status"):
        op.create_index(f"ix_agent_steps_{column}", "agent_steps", [column])


def downgrade() -> None:
    op.drop_table("agent_steps")
    op.drop_table("agent_runs")
    op.drop_table("evidence_references")
    op.drop_table("scenario_templates")
    op.drop_table("capability_profiles")
    op.drop_table("knowledge_documents")
    op.drop_table("requirement_drafts")
