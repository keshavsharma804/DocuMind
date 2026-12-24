"""SQLAlchemy models for Phase 6 document intelligence, consistency and change impact."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class KnowledgeEntity(Base):
    __tablename__ = "knowledge_entities"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('requirement', 'technical_decision', 'architecture_component', "
            "'database_entity', 'api_endpoint', 'constraint', 'risk', 'test_case', "
            "'source_evidence', 'document', 'document_section', 'document_version')",
            name="entity_type",
        ),
        CheckConstraint(
            "verification_status IN ('verified', 'unverified', 'conflicting', "
            "'unsupported', 'assumed')",
            name="verification_status",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_knowledge_entities_project_id", "project_id"),
        Index("ix_knowledge_entities_project_type", "project_id", "entity_type"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    provenance: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="verified", server_default="verified"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeRelationship(Base):
    __tablename__ = "knowledge_relationships"
    __table_args__ = (
        CheckConstraint(
            "relationship_type IN ('derives_from', 'implements', 'depends_on', 'constrains', "
            "'documents', 'tested_by', 'contradicts', 'supersedes', 'references')",
            name="relationship_type",
        ),
        CheckConstraint(
            "origin IN ('declared', 'source_extracted', 'ai_inferred', 'unresolved')",
            name="origin",
        ),
        UniqueConstraint(
            "project_id",
            "from_entity_id",
            "to_entity_id",
            "relationship_type",
            name="uq_knowledge_relationships_edge",
        ),
        Index("ix_knowledge_relationships_project_id", "project_id"),
        Index("ix_knowledge_relationships_from", "from_entity_id"),
        Index("ix_knowledge_relationships_to", "to_entity_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    from_entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("knowledge_entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("knowledge_entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False)
    origin: Mapped[str] = mapped_column(String(24), nullable=False, default="declared")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ConsistencyFinding(Base):
    __tablename__ = "consistency_findings"
    __table_args__ = (
        CheckConstraint(
            "category IN ('contradiction', 'missing_info', 'stale_info', 'unsupported_claim')",
            name="category",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'informational')",
            name="severity",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved', 'dismissed')",
            name="status",
        ),
        Index("ix_consistency_findings_project_id", "project_id"),
        Index("ix_consistency_findings_project_status", "project_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    affected_documents: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    affected_sections: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    claims: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    suggested_resolution: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default="open"
    )
    check_kind: Mapped[str] = mapped_column(
        String(30), nullable=False, default="deterministic", server_default="deterministic"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SourceChange(Base):
    __tablename__ = "source_changes"
    __table_args__ = (
        CheckConstraint("old_version >= 0", name="old_version_non_negative"),
        CheckConstraint("new_version >= 1", name="new_version_positive"),
        Index("ix_source_changes_project_id", "project_id"),
        Index("ix_source_changes_source_id", "source_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    old_version: Mapped[int] = mapped_column(Integer, nullable=False)
    new_version: Mapped[int] = mapped_column(Integer, nullable=False)
    old_content_hash: Mapped[str | None] = mapped_column(String(64))
    new_content_hash: Mapped[str | None] = mapped_column(String(64))
    added_blocks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modified_blocks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    removed_blocks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    meaningful: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    block_diffs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ImpactReport(Base):
    __tablename__ = "impact_reports"
    __table_args__ = (
        CheckConstraint(
            "overall_impact IN ('direct', 'indirect', 'potential', 'none')",
            name="overall_impact",
        ),
        Index("ix_impact_reports_project_id", "project_id"),
        Index("ix_impact_reports_change_id", "change_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    change_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_changes.id", ondelete="SET NULL"),
        nullable=True,
    )
    root_entity_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    overall_impact: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    report_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    max_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    cycles_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DocumentUpdateProposal(Base):
    __tablename__ = "document_update_proposals"
    __table_args__ = (
        CheckConstraint("proposal_type IN ('replace_section', 'patch_section')", name="type"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        CheckConstraint(
            "original_origin IN ('ai_generated', 'user_edited', 'source_derived', "
            "'accepted_proposal')",
            name="origin",
        ),
        CheckConstraint("base_document_version >= 1", name="base_version_positive"),
        Index("ix_document_update_proposals_project_id", "project_id"),
        Index("ix_document_update_proposals_document_id", "document_id"),
        Index("ix_document_update_proposals_status", "project_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("generated_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    section_id: Mapped[str] = mapped_column(String(64), nullable=False)
    section_title: Mapped[str] = mapped_column(String(200), nullable=False)
    proposal_type: Mapped[str] = mapped_column(String(24), nullable=False, default="patch_section")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    base_document_version: Mapped[int] = mapped_column(Integer, nullable=False)
    resulting_document_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_content: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_content: Mapped[str] = mapped_column(Text, nullable=False)
    original_origin: Mapped[str] = mapped_column(String(24), nullable=False, default="ai_generated")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    what_changed: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    validation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validation_issues: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    impact_report_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("impact_reports.id", ondelete="SET NULL"),
        nullable=True,
    )
    manual_edit_preserved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SectionVersionHistory(Base):
    __tablename__ = "section_version_history"
    __table_args__ = (
        CheckConstraint("document_version >= 1", name="doc_version_positive"),
        CheckConstraint(
            "origin IN ('ai_generated', 'user_edited', 'source_derived', 'accepted_proposal')",
            name="origin",
        ),
        Index("ix_section_version_history_project_id", "project_id"),
        Index("ix_section_version_history_doc_section", "document_id", "section_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("generated_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    document_version: Mapped[int] = mapped_column(Integer, nullable=False)
    section_id: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(String(24), nullable=False, default="ai_generated")
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    proposal_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    change_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
