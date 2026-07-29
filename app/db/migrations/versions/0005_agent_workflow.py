"""Add the bounded phase-five agent workflow state.

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-16
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYNTHETIC_CAPABILITY_IDS = (
    UUID("10000000-0000-0000-0000-000000000001"),
    UUID("10000000-0000-0000-0000-000000000002"),
    UUID("10000000-0000-0000-0000-000000000003"),
)


def upgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch_op:
        batch_op.add_column(
            sa.Column("current_node", sa.String(128), nullable=False, server_default="start")
        )
        batch_op.add_column(
            sa.Column("revision_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("max_revision_count", sa.Integer(), nullable=False, server_default="2")
        )
        batch_op.add_column(
            sa.Column("result_data", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.add_column(
            sa.Column(
                "human_review_status", sa.String(32), nullable=False, server_default="pending"
            )
        )

    capability_profiles = sa.table(
        "capability_profiles",
        sa.column("id", sa.Uuid()),
        sa.column("provider_alias", sa.String()),
        sa.column("capability_types", sa.JSON()),
        sa.column("supported_scenarios", sa.JSON()),
        sa.column("supported_regions", sa.JSON()),
        sa.column("equipment_capabilities", sa.JSON()),
        sa.column("data_capabilities", sa.JSON()),
        sa.column("platform_capabilities", sa.JSON()),
        sa.column("operation_capabilities", sa.JSON()),
        sa.column("public_qualifications", sa.JSON()),
        sa.column("public_cases", sa.JSON()),
        sa.column("constraints", sa.JSON()),
        sa.column("evidence_refs", sa.JSON()),
        sa.column("is_synthetic", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime(2026, 7, 16, tzinfo=UTC)
    aliases = ("模拟能力方-城市巡查", "模拟能力方-应急响应", "模拟能力方-设施检查")
    scenarios = ("urban_inspection", "emergency_response", "infrastructure_inspection")
    rows = []
    for capability_id, alias, scenario in zip(
        SYNTHETIC_CAPABILITY_IDS, aliases, scenarios, strict=True
    ):
        rows.append(
            {
                "id": capability_id,
                "provider_alias": alias,
                "capability_types": ["demo_workflow"],
                "supported_scenarios": [scenario, "general"],
                "supported_regions": ["national"],
                "equipment_capabilities": ["synthetic_sensor"],
                "data_capabilities": ["synthetic_data_processing"],
                "platform_capabilities": ["demo_platform_integration"],
                "operation_capabilities": ["offline_poc_support"],
                "public_qualifications": [],
                "public_cases": [],
                "constraints": ["仅限公开或合成数据演示，能力需人工核验"],
                "evidence_refs": [],
                "is_synthetic": True,
                "created_at": now,
            }
        )
    op.bulk_insert(capability_profiles, rows)


def downgrade() -> None:
    capability_profiles = sa.table(
        "capability_profiles",
        sa.column("id", sa.Uuid()),
    )
    op.execute(
        capability_profiles.delete().where(capability_profiles.c.id.in_(SYNTHETIC_CAPABILITY_IDS))
    )
    with op.batch_alter_table("agent_runs") as batch_op:
        batch_op.drop_column("human_review_status")
        batch_op.drop_column("result_data")
        batch_op.drop_column("max_revision_count")
        batch_op.drop_column("revision_count")
        batch_op.drop_column("current_node")
