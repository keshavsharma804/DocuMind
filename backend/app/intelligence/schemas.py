"""Strict Pydantic v2 schemas for Phase 6 document intelligence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EntityType = Literal[
    "requirement",
    "technical_decision",
    "architecture_component",
    "database_entity",
    "api_endpoint",
    "constraint",
    "risk",
    "test_case",
    "source_evidence",
    "document",
    "document_section",
    "document_version",
]

RelationshipType = Literal[
    "derives_from",
    "implements",
    "depends_on",
    "constrains",
    "documents",
    "tested_by",
    "contradicts",
    "supersedes",
    "references",
]

RelationshipOrigin = Literal[
    "declared",
    "source_extracted",
    "ai_inferred",
    "unresolved",
]

VerificationStatus = Literal["verified", "unverified", "conflicting", "unsupported", "assumed"]
FindingCategory = Literal["contradiction", "missing_info", "stale_info", "unsupported_claim"]
FindingSeverity = Literal["critical", "high", "medium", "low", "informational"]
FindingStatus = Literal["open", "acknowledged", "resolved", "dismissed"]
ImpactCategory = Literal["direct", "indirect", "potential", "none"]
ProposalStatus = Literal["pending", "approved", "rejected"]
ProposalType = Literal["replace_section", "patch_section"]
ContentOrigin = Literal[
    "ai_generated",
    "user_edited",
    "source_derived",
    "accepted_proposal",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceLink(StrictModel):
    source_id: UUID | None = None
    block_id: UUID | None = None
    document_id: UUID | None = None
    section_id: str | None = None
    excerpt: str = ""
    locator: str | None = None


class KnowledgeEntityRecord(StrictModel):
    entity_id: UUID
    project_id: UUID
    entity_type: EntityType
    name: str = Field(min_length=1, max_length=300)
    description: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    provenance: list[EvidenceLink] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    verification_status: VerificationStatus = "verified"
    version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class KnowledgeEntityCreateRequest(StrictModel):
    entity_type: EntityType
    name: str = Field(min_length=1, max_length=300)
    description: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    provenance: list[EvidenceLink] = Field(default_factory=list)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    verification_status: VerificationStatus = "verified"


class KnowledgeRelationshipRecord(StrictModel):
    relationship_id: UUID
    project_id: UUID
    from_entity_id: UUID
    to_entity_id: UUID
    relationship_type: RelationshipType
    origin: RelationshipOrigin = "source_extracted"
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    evidence: list[EvidenceLink] = Field(default_factory=list)
    description: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class KnowledgeRelationshipCreateRequest(StrictModel):
    from_entity_id: UUID
    to_entity_id: UUID
    relationship_type: RelationshipType
    origin: RelationshipOrigin = "declared"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence: list[EvidenceLink] = Field(default_factory=list)
    description: str = ""


class DependencyPathStep(StrictModel):
    entity_id: UUID
    entity_type: EntityType
    name: str
    via_relationship: RelationshipType | None = None
    origin: RelationshipOrigin | None = None
    confidence: float = 1.0


class DependencyImpactItem(StrictModel):
    entity_id: UUID
    entity_type: EntityType
    name: str
    impact: ImpactCategory
    depth: int = Field(ge=0)
    uncertain: bool = False
    path: list[DependencyPathStep] = Field(default_factory=list)
    document_id: UUID | None = None
    section_id: str | None = None
    explanation: str = ""


class TraceabilityRow(StrictModel):
    requirement_id: UUID
    requirement_name: str
    status: str = "documented"
    implementation_status: str = "not_verified"
    documentation_covered: bool = False
    architecture_components: list[str] = Field(default_factory=list)
    api_endpoints: list[str] = Field(default_factory=list)
    database_entities: list[str] = Field(default_factory=list)
    test_cases: list[str] = Field(default_factory=list)
    document_sections: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    assumption_only: bool = False


class TraceabilityReport(StrictModel):
    project_id: UUID
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    total_requirements: int = 0
    covered_requirements: int = 0
    uncovered_requirements: list[str] = Field(default_factory=list)
    missing_design: list[str] = Field(default_factory=list)
    missing_api: list[str] = Field(default_factory=list)
    missing_tests: list[str] = Field(default_factory=list)
    assumption_only_requirements: list[str] = Field(default_factory=list)
    orphaned_components: list[str] = Field(default_factory=list)
    unmapped_tests: list[str] = Field(default_factory=list)
    rows: list[TraceabilityRow] = Field(default_factory=list)


class ConsistencyFindingRecord(StrictModel):
    finding_id: UUID
    project_id: UUID
    category: FindingCategory
    severity: FindingSeverity
    affected_documents: list[str] = Field(default_factory=list)
    affected_sections: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)
    evidence: list[EvidenceLink] = Field(default_factory=list)
    explanation: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    suggested_resolution: str = ""
    status: FindingStatus = "open"
    check_kind: str = "deterministic"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FindingStatusUpdateRequest(StrictModel):
    status: FindingStatus
    note: str = ""


class BlockDiffItem(StrictModel):
    block_id: UUID | None = None
    change_type: Literal["added", "modified", "removed"]
    old_content: str | None = None
    new_content: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    meaningful: bool = True


class SourceChangeRecord(StrictModel):
    change_id: UUID
    project_id: UUID
    source_id: UUID
    old_version: int = Field(ge=0)
    new_version: int = Field(ge=1)
    old_content_hash: str | None = None
    new_content_hash: str | None = None
    added_blocks: int = 0
    modified_blocks: int = 0
    removed_blocks: int = 0
    meaningful: bool = False
    block_diffs: list[BlockDiffItem] = Field(default_factory=list)
    summary: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ImpactReportRecord(StrictModel):
    report_id: UUID
    project_id: UUID
    change_id: UUID | None = None
    root_entity_ids: list[UUID] = Field(default_factory=list)
    overall_impact: ImpactCategory = "none"
    summary: str = ""
    affected_entities: list[DependencyImpactItem] = Field(default_factory=list)
    affected_sections: list[str] = Field(default_factory=list)
    unaffected_sections: list[str] = Field(default_factory=list)
    secondary_findings: list[ConsistencyFindingRecord] = Field(default_factory=list)
    ordered_update_plan: list[str] = Field(default_factory=list)
    max_depth: int = 5
    cycles_detected: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UpdateProposalRecord(StrictModel):
    proposal_id: UUID
    project_id: UUID
    document_id: UUID
    section_id: str
    section_title: str
    proposal_type: ProposalType = "patch_section"
    status: ProposalStatus = "pending"
    base_document_version: int = Field(ge=1)
    resulting_document_version: int | None = None
    original_content: str
    proposed_content: str
    original_origin: ContentOrigin = "ai_generated"
    reason: str
    what_changed: str
    evidence: list[EvidenceLink] = Field(default_factory=list)
    validation_passed: bool = True
    validation_issues: list[str] = Field(default_factory=list)
    impact_report_id: UUID | None = None
    manual_edit_preserved: bool = True
    decision_note: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None


class ProposalDecisionRequest(StrictModel):
    note: str = ""
    force_overwrite_manual_edit: bool = False


class ProposalGenerateRequest(StrictModel):
    document_id: UUID
    impact_report_id: UUID | None = None
    section_ids: list[str] = Field(default_factory=list)
    reason: str = "Update affected section based on latest verified evidence."


class SectionDiffItem(StrictModel):
    section_id: str
    title: str
    status: Literal["unchanged", "modified", "added", "removed"]
    old_text: str = ""
    new_text: str = ""


class DocumentVersionCompareResponse(StrictModel):
    project_id: UUID
    plan_id: UUID
    from_document_id: UUID
    from_version: int
    to_document_id: UUID
    to_version: int
    changed_sections: int
    unchanged_sections: int
    sections: list[SectionDiffItem] = Field(default_factory=list)


class SourceVersionRegisterRequest(StrictModel):
    source_id: UUID
    new_content: str = Field(min_length=1)
    heading_path: list[str] = Field(default_factory=list)
    block_id: UUID | None = None
    note: str = ""


class ImpactAnalyzeRequest(StrictModel):
    change_id: UUID | None = None
    root_entity_ids: list[UUID] = Field(default_factory=list)
    max_depth: int = Field(default=5, ge=1, le=10)


class ScenarioEvaluationMetrics(StrictModel):
    scenario_id: str
    title: str
    human_reviewed: bool = False
    passed: bool
    contradiction_precision: float = 1.0
    contradiction_recall: float = 1.0
    missing_info_precision: float = 1.0
    missing_info_recall: float = 1.0
    stale_precision: float = 1.0
    stale_recall: float = 1.0
    unsupported_precision: float = 1.0
    unsupported_recall: float = 1.0
    direct_impact_precision: float = 1.0
    direct_impact_recall: float = 1.0
    indirect_impact_precision: float = 1.0
    indirect_impact_recall: float = 1.0
    unaffected_preservation_rate: float = 1.0
    dependency_path_correct: bool = True
    proposal_correct: bool = True
    evidence_valid: bool = True
    manual_edit_preserved: bool = True
    unintended_modification_rate: float = 0.0
    approval_workflow_correct: bool = True
    schema_valid: bool = True
    latency_ms: float = 0.0
    notes: list[str] = Field(default_factory=list)


class Phase6EvaluationReport(StrictModel):
    dataset_version: str = "1.0"
    total_scenarios: int
    passed_scenarios: int
    human_reviewed_scenarios: int = 0
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    notes: list[str] = Field(default_factory=list)
    scenarios: list[ScenarioEvaluationMetrics] = Field(default_factory=list)
