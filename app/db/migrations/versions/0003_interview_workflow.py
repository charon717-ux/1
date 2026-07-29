"""Add requirement interview sessions, messages, and default templates.

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-16
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEMPLATE_IDS = (
    UUID("00000000-0000-0000-0000-000000000301"),
    UUID("00000000-0000-0000-0000-000000000302"),
    UUID("00000000-0000-0000-0000-000000000303"),
)


def upgrade() -> None:
    op.create_table(
        "interview_sessions",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("source_ref", sa.String(256), nullable=True),
        sa.Column("question_round", sa.Integer(), nullable=False),
        sa.Column("max_question_rounds", sa.Integer(), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirement_drafts.id"],
            name="fk_interview_sessions_requirement_id_requirement_drafts",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", name="pk_interview_sessions"),
        sa.UniqueConstraint("requirement_id", name="uq_interview_sessions_requirement_id"),
    )
    op.create_index(
        "ix_interview_sessions_requirement_id", "interview_sessions", ["requirement_id"]
    )
    op.create_index("ix_interview_sessions_status", "interview_sessions", ["status"])

    op.create_table(
        "interview_messages",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["interview_sessions.session_id"],
            name="fk_interview_messages_session_id_interview_sessions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("message_id", name="pk_interview_messages"),
    )
    op.create_index("ix_interview_messages_session_id", "interview_messages", ["session_id"])
    op.create_index(
        "ix_interview_messages_sequence",
        "interview_messages",
        ["session_id", "sequence_number"],
        unique=True,
    )
    op.create_index("ix_interview_messages_role", "interview_messages", ["role"])

    templates = sa.table(
        "scenario_templates",
        sa.column("id", sa.Uuid()),
        sa.column("scenario_type", sa.String()),
        sa.column("version", sa.String()),
        sa.column("required_fields", sa.JSON()),
        sa.column("optional_fields", sa.JSON()),
        sa.column("recommended_questions", sa.JSON()),
        sa.column("typical_stakeholders", sa.JSON()),
        sa.column("typical_outputs", sa.JSON()),
        sa.column("required_evidence_types", sa.JSON()),
        sa.column("forbidden_assumptions", sa.JSON()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    common = {
        "version": "1.0.0",
        "forbidden_assumptions": [
            "不得假设真实空域可用或飞行审批已经完成",
            "不得假设设备、人员或数据接口已经具备",
            "不得把未确认目标描述为安全保证或正式决策",
        ],
        "created_at": datetime(2026, 7, 16, tzinfo=UTC),
    }
    rows = [
        {
            **common,
            "id": TEMPLATE_IDS[0],
            "scenario_type": "urban_governance_inspection",
            "required_fields": [
                "jurisdiction_id",
                "area_description",
                "frequency",
                "timeliness_requirement",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
                "task_objects",
            ],
            "optional_fields": [
                "objectives",
                "existing_resources",
                "required_integrations",
                "constraints",
                "expected_benefits",
            ],
            "recommended_questions": [
                "任务所在地区或管辖区域是什么？",
                "具体作业区域和范围如何描述？",
                "计划以什么频率执行任务？",
                "发现异常后要求多长时间内响应或交付？",
                "期望交付哪些成果或数据产品？",
                "由哪些部门接收结果并负责后续处置？",
            ],
            "typical_stakeholders": ["需求提出部门", "属地处置部门", "数据平台管理方"],
            "typical_outputs": ["巡查报告", "问题清单", "标注影像"],
            "required_evidence_types": ["需求访谈记录", "公开业务流程说明"],
        },
        {
            **common,
            "id": TEMPLATE_IDS[1],
            "scenario_type": "emergency_flood_control",
            "required_fields": [
                "jurisdiction_id",
                "area_description",
                "task_objects",
                "timeliness_requirement",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
                "constraints",
            ],
            "optional_fields": ["frequency", "existing_resources", "required_integrations"],
            "recommended_questions": [
                "任务所在地区或管辖区域是什么？",
                "具体作业区域和范围如何描述？",
                "需要巡查或处置的具体对象是什么？",
                "发现异常后要求多长时间内响应或交付？",
                "由哪些部门接收结果并负责后续处置？",
            ],
            "typical_stakeholders": ["应急部门", "防汛部门", "属地处置单位"],
            "typical_outputs": ["灾情快报", "风险点清单", "现场影像"],
            "required_evidence_types": ["公开应急预案", "需求访谈记录"],
        },
        {
            **common,
            "id": TEMPLATE_IDS[2],
            "scenario_type": "infrastructure_inspection",
            "required_fields": [
                "jurisdiction_id",
                "area_description",
                "task_objects",
                "frequency",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
            ],
            "optional_fields": [
                "timeliness_requirement",
                "constraints",
                "required_integrations",
            ],
            "recommended_questions": [
                "任务所在地区或管辖区域是什么？",
                "具体作业区域和范围如何描述？",
                "需要巡查或处置的具体对象是什么？",
                "计划以什么频率执行任务？",
                "期望交付哪些成果或数据产品？",
            ],
            "typical_stakeholders": ["设施权属单位", "运维单位", "属地管理部门"],
            "typical_outputs": ["缺陷清单", "巡检报告", "定位影像"],
            "required_evidence_types": ["公开运维规范", "需求访谈记录"],
        },
    ]
    existing = set(op.get_bind().execute(sa.select(templates.c.scenario_type)).scalars().all())
    new_rows = [row for row in rows if row["scenario_type"] not in existing]
    if new_rows:
        op.bulk_insert(templates, new_rows)


def downgrade() -> None:
    templates = sa.table("scenario_templates", sa.column("id", sa.Uuid()))
    op.get_bind().execute(sa.delete(templates).where(templates.c.id.in_(TEMPLATE_IDS)))
    op.drop_table("interview_messages")
    op.drop_table("interview_sessions")
