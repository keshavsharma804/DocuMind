"""Create Phase 3 document planning and revision tables only.

Revision ID: 0003_document_planning
Revises: 0002_source_ingestion
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_document_planning"
down_revision = "0002_source_ingestion"
branch_labels = None
depends_on = None

_PLAN_STATUS_CHECK = "status IN ('draft', 'needs_clarification', 'approved')"
_REVISION_ACTION_CHECK = "action IN ('created', 'config_updated', 'sections_updated', 'approved')"


def upgrade() -> None:
    op.create_table(
        "document_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_type", sa.String(length=50), nullable=False),
        sa.Column("document_type", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default="draft",
            nullable=False,
        ),
        sa.Column(
            "current_revision",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "content",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_PLAN_STATUS_CHECK, name="status"),
        sa.CheckConstraint(
            "current_revision >= 1",
            name="current_revision_positive",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_plans"),
    )
    op.create_index(
        "ix_document_plans_project_id",
        "document_plans",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_document_plans_project_updated",
        "document_plans",
        ["project_id", "updated_at"],
        unique=False,
    )

    op.create_table(
        "document_plan_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_REVISION_ACTION_CHECK, name="action"),
        sa.CheckConstraint("revision_number >= 1", name="revision_number_positive"),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["document_plans.id"],
            name="fk_document_plan_revisions_plan_id_document_plans",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_plan_revisions"),
        sa.UniqueConstraint(
            "plan_id",
            "revision_number",
            name="uq_document_plan_revisions_plan_revision",
        ),
    )
    op.create_index(
        "ix_document_plan_revisions_plan_id",
        "document_plan_revisions",
        ["plan_id"],
        unique=False,
    )
    op.create_index(
        "ix_document_plan_revisions_project_id",
        "document_plan_revisions",
        ["project_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("document_plan_revisions")
    op.drop_table("document_plans")
