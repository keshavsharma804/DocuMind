"""Phase 6 document intelligence: knowledge graph, findings, changes, impact, proposals.

Revision ID: 0006_document_intelligence
Revises: 0005_hybrid_retrieval
Create Date: 2026-12-23 04:55:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_document_intelligence"
down_revision: str | None = "0005_hybrid_retrieval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "provenance",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column(
            "verification_status", sa.String(length=24), server_default="verified", nullable=False
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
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
            "entity_type IN ('requirement', 'technical_decision', 'architecture_component', "
            "'database_entity', 'api_endpoint', 'constraint', 'risk', 'test_case', "
            "'source_evidence', 'document', 'document_section', 'document_version')",
            name=op.f("ck_knowledge_entities_entity_type"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified', 'unverified', 'conflicting', "
            "'unsupported', 'assumed')",
            name=op.f("ck_knowledge_entities_verification_status"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_knowledge_entities_version_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_entities")),
    )
    op.create_index("ix_knowledge_entities_project_id", "knowledge_entities", ["project_id"])
    op.create_index(
        "ix_knowledge_entities_project_type", "knowledge_entities", ["project_id", "entity_type"]
    )

    op.create_table(
        "knowledge_relationships",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relationship_type", sa.String(length=30), nullable=False),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "relationship_type IN ('derives_from', 'implements', 'depends_on', 'constrains', "
            "'documents', 'tested_by', 'contradicts', 'supersedes', 'references')",
            name=op.f("ck_knowledge_relationships_relationship_type"),
        ),
        sa.CheckConstraint(
            "origin IN ('declared', 'source_extracted', 'ai_inferred', 'unresolved')",
            name=op.f("ck_knowledge_relationships_origin"),
        ),
        sa.ForeignKeyConstraint(
            ["from_entity_id"],
            ["knowledge_entities.id"],
            name=op.f("fk_knowledge_relationships_from_entity_id_knowledge_entities"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_entity_id"],
            ["knowledge_entities.id"],
            name=op.f("fk_knowledge_relationships_to_entity_id_knowledge_entities"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_relationships")),
        sa.UniqueConstraint(
            "project_id",
            "from_entity_id",
            "to_entity_id",
            "relationship_type",
            name="uq_knowledge_relationships_edge",
        ),
    )
    op.create_index(
        "ix_knowledge_relationships_project_id", "knowledge_relationships", ["project_id"]
    )
    op.create_index(
        "ix_knowledge_relationships_from", "knowledge_relationships", ["from_entity_id"]
    )
    op.create_index("ix_knowledge_relationships_to", "knowledge_relationships", ["to_entity_id"])

    op.create_table(
        "consistency_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column(
            "affected_documents",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "affected_sections",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "claims",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("suggested_resolution", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="open", nullable=False),
        sa.Column(
            "check_kind", sa.String(length=30), server_default="deterministic", nullable=False
        ),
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
            "category IN ('contradiction', 'missing_info', 'stale_info', 'unsupported_claim')",
            name=op.f("ck_consistency_findings_category"),
        ),
        sa.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'informational')",
            name=op.f("ck_consistency_findings_severity"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved', 'dismissed')",
            name=op.f("ck_consistency_findings_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consistency_findings")),
    )
    op.create_index("ix_consistency_findings_project_id", "consistency_findings", ["project_id"])
    op.create_index(
        "ix_consistency_findings_project_status", "consistency_findings", ["project_id", "status"]
    )

    op.create_table(
        "source_changes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("old_version", sa.Integer(), nullable=False),
        sa.Column("new_version", sa.Integer(), nullable=False),
        sa.Column("old_content_hash", sa.String(length=64), nullable=True),
        sa.Column("new_content_hash", sa.String(length=64), nullable=True),
        sa.Column("added_blocks", sa.Integer(), nullable=False),
        sa.Column("modified_blocks", sa.Integer(), nullable=False),
        sa.Column("removed_blocks", sa.Integer(), nullable=False),
        sa.Column("meaningful", sa.Boolean(), nullable=False),
        sa.Column(
            "block_diffs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "old_version >= 0", name=op.f("ck_source_changes_old_version_non_negative")
        ),
        sa.CheckConstraint("new_version >= 1", name=op.f("ck_source_changes_new_version_positive")),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_source_changes_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_changes")),
    )
    op.create_index("ix_source_changes_project_id", "source_changes", ["project_id"])
    op.create_index("ix_source_changes_source_id", "source_changes", ["source_id"])

    op.create_table(
        "impact_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("change_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "root_entity_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("overall_impact", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "report_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("max_depth", sa.Integer(), nullable=False),
        sa.Column("cycles_detected", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "overall_impact IN ('direct', 'indirect', 'potential', 'none')",
            name=op.f("ck_impact_reports_overall_impact"),
        ),
        sa.ForeignKeyConstraint(
            ["change_id"],
            ["source_changes.id"],
            name=op.f("fk_impact_reports_change_id_source_changes"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_reports")),
    )
    op.create_index("ix_impact_reports_project_id", "impact_reports", ["project_id"])
    op.create_index("ix_impact_reports_change_id", "impact_reports", ["change_id"])

    op.create_table(
        "document_update_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", sa.String(length=64), nullable=False),
        sa.Column("section_title", sa.String(length=200), nullable=False),
        sa.Column("proposal_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("base_document_version", sa.Integer(), nullable=False),
        sa.Column("resulting_document_version", sa.Integer(), nullable=True),
        sa.Column("original_content", sa.Text(), nullable=False),
        sa.Column("proposed_content", sa.Text(), nullable=False),
        sa.Column("original_origin", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("what_changed", sa.Text(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("validation_passed", sa.Boolean(), nullable=False),
        sa.Column(
            "validation_issues",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("impact_report_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("manual_edit_preserved", sa.Boolean(), nullable=False),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "proposal_type IN ('replace_section', 'patch_section')",
            name=op.f("ck_document_update_proposals_type"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name=op.f("ck_document_update_proposals_status"),
        ),
        sa.CheckConstraint(
            "original_origin IN ('ai_generated', 'user_edited', 'source_derived', "
            "'accepted_proposal')",
            name=op.f("ck_document_update_proposals_origin"),
        ),
        sa.CheckConstraint(
            "base_document_version >= 1",
            name=op.f("ck_document_update_proposals_base_version_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["generated_documents.id"],
            name=op.f("fk_document_update_proposals_document_id_generated_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["impact_report_id"],
            ["impact_reports.id"],
            name=op.f("fk_document_update_proposals_impact_report_id_impact_reports"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_update_proposals")),
    )
    op.create_index(
        "ix_document_update_proposals_project_id", "document_update_proposals", ["project_id"]
    )
    op.create_index(
        "ix_document_update_proposals_document_id", "document_update_proposals", ["document_id"]
    )
    op.create_index(
        "ix_document_update_proposals_status", "document_update_proposals", ["project_id", "status"]
    )

    op.create_table(
        "section_version_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_version", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.String(length=64), nullable=False),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("proposal_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "document_version >= 1",
            name=op.f("ck_section_version_history_doc_version_positive"),
        ),
        sa.CheckConstraint(
            "origin IN ('ai_generated', 'user_edited', 'source_derived', 'accepted_proposal')",
            name=op.f("ck_section_version_history_origin"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["generated_documents.id"],
            name=op.f("fk_section_version_history_document_id_generated_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_section_version_history")),
    )
    op.create_index(
        "ix_section_version_history_project_id", "section_version_history", ["project_id"]
    )
    op.create_index(
        "ix_section_version_history_doc_section",
        "section_version_history",
        ["document_id", "section_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_section_version_history_doc_section", table_name="section_version_history")
    op.drop_index("ix_section_version_history_project_id", table_name="section_version_history")
    op.drop_table("section_version_history")

    op.drop_index("ix_document_update_proposals_status", table_name="document_update_proposals")
    op.drop_index(
        "ix_document_update_proposals_document_id", table_name="document_update_proposals"
    )
    op.drop_index("ix_document_update_proposals_project_id", table_name="document_update_proposals")
    op.drop_table("document_update_proposals")

    op.drop_index("ix_impact_reports_change_id", table_name="impact_reports")
    op.drop_index("ix_impact_reports_project_id", "impact_reports")
    op.drop_table("impact_reports")

    op.drop_index("ix_source_changes_source_id", table_name="source_changes")
    op.drop_index("ix_source_changes_project_id", "source_changes")
    op.drop_table("source_changes")

    op.drop_index("ix_consistency_findings_project_status", table_name="consistency_findings")
    op.drop_index("ix_consistency_findings_project_id", "consistency_findings")
    op.drop_table("consistency_findings")

    op.drop_index("ix_knowledge_relationships_to", table_name="knowledge_relationships")
    op.drop_index("ix_knowledge_relationships_from", table_name="knowledge_relationships")
    op.drop_index("ix_knowledge_relationships_project_id", table_name="knowledge_relationships")
    op.drop_table("knowledge_relationships")

    op.drop_index("ix_knowledge_entities_project_type", table_name="knowledge_entities")
    op.drop_index("ix_knowledge_entities_project_id", "knowledge_entities")
    op.drop_table("knowledge_entities")
