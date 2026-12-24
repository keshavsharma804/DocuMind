"""Create Phase 4 knowledge extraction and document generation tables only.

Revision ID: 0004_document_generation
Revises: 0003_document_planning
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_document_generation"
down_revision = "0003_document_planning"
branch_labels = None
depends_on = None

_GENERATION_STATUS_CHECK = (
    "status IN ('pending', 'running', 'completed', 'partial', 'failed', 'cancelled')"
)
_GENERATION_STAGE_CHECK = (
    "stage IN ('validating_plan', 'loading_sources', 'extracting_knowledge', "
    "'indexing_evidence', 'generating_sections', 'validating', 'assembling', "
    "'completed', 'cancelled', 'failed')"
)


def upgrade() -> None:
    op.create_table(
        "document_generations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "stage",
            sa.String(length=30),
            server_default="validating_plan",
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "progress",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "usage",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "report",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "errors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("document_version", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_GENERATION_STATUS_CHECK, name="status"),
        sa.CheckConstraint(_GENERATION_STAGE_CHECK, name="stage"),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["document_plans.id"],
            name="fk_document_generations_plan_id_document_plans",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_generations"),
    )
    op.create_index(
        "ix_document_generations_project_id",
        "document_generations",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_document_generations_plan_id",
        "document_generations",
        ["plan_id"],
        unique=False,
    )
    op.create_index(
        "ix_document_generations_project_created",
        "document_generations",
        ["project_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "knowledge_extractions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("generation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="completed",
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "items",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "conflicts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "batches",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "errors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "usage",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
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
        sa.CheckConstraint(
            "status IN ('completed', 'partial', 'failed')",
            name="status",
        ),
        sa.CheckConstraint(
            "duration_ms >= 0",
            name="duration_ms_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["generation_id"],
            ["document_generations.id"],
            name="fk_knowledge_extractions_generation_id_document_generations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_extractions"),
        sa.UniqueConstraint(
            "generation_id",
            name="uq_knowledge_extractions_generation_id",
        ),
    )
    op.create_index(
        "ix_knowledge_extractions_project_id",
        "knowledge_extractions",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_extractions_plan_id",
        "knowledge_extractions",
        ["plan_id"],
        unique=False,
    )

    op.create_table(
        "generated_sections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("generation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", sa.String(length=64), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("section_type", sa.String(length=80), nullable=False),
        sa.Column(
            "required",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "content",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "citation_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "validation",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('pending', 'generated', 'validated', 'failed', 'skipped')",
            name="status",
        ),
        sa.CheckConstraint("order_index >= 0", name="order_index_non_negative"),
        sa.ForeignKeyConstraint(
            ["generation_id"],
            ["document_generations.id"],
            name="fk_generated_sections_generation_id_document_generations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_generated_sections"),
        sa.UniqueConstraint(
            "generation_id",
            "section_id",
            name="uq_generated_sections_generation_section",
        ),
    )
    op.create_index(
        "ix_generated_sections_generation_id",
        "generated_sections",
        ["generation_id"],
        unique=False,
    )
    op.create_index(
        "ix_generated_sections_project_id",
        "generated_sections",
        ["project_id"],
        unique=False,
    )

    op.create_table(
        "generated_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("generation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="valid",
            nullable=False,
        ),
        sa.Column(
            "schema_version",
            sa.String(length=16),
            server_default="1.0",
            nullable=False,
        ),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("document_type", sa.String(length=80), nullable=False),
        sa.Column(
            "section_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "valid",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "document",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "validation",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.CheckConstraint(
            "section_count >= 0",
            name="section_count_non_negative",
        ),
        sa.CheckConstraint(
            "status IN ('valid', 'partial', 'invalid')",
            name="status",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["document_plans.id"],
            name="fk_generated_documents_plan_id_document_plans",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["generation_id"],
            ["document_generations.id"],
            name="fk_generated_documents_generation_id_document_generations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_generated_documents"),
        sa.UniqueConstraint(
            "generation_id",
            name="uq_generated_documents_generation_id",
        ),
        sa.UniqueConstraint(
            "plan_id",
            "version",
            name="uq_generated_documents_plan_version",
        ),
    )
    op.create_index(
        "ix_generated_documents_project_id",
        "generated_documents",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_generated_documents_plan_id",
        "generated_documents",
        ["plan_id"],
        unique=False,
    )
    op.create_index(
        "ix_generated_documents_project_created",
        "generated_documents",
        ["project_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("generated_documents")
    op.drop_table("generated_sections")
    op.drop_table("knowledge_extractions")
    op.drop_table("document_generations")
