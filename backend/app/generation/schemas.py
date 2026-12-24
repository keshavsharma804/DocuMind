"""Pydantic v2 schemas for Phase 4 knowledge extraction and document generation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.planning.schemas import (
    DiagramType,
    DocumentPlanContent,
    OutputFormat,
    PlanConfiguration,
    PlanSection,
    SourceReference,
)

KnowledgeItemType = Literal[
    "fact",
    "requirement",
    "technical_concept",
    "definition",
    "entity",
    "component",
    "relationship",
    "api_endpoint",
    "database_entity",
    "constraint",
    "decision",
    "assumption",
    "risk",
    "example",
    "code_snippet",
    "formula",
]
ClaimType = Literal[
    "source_fact",
    "user_provided_fact",
    "ai_explanation",
    "inference",
    "assumption",
    "unsupported_or_unresolved",
]
VerificationStatus = Literal["verified", "unverified", "conflicting", "unsupported", "assumed"]
ProvenanceKind = Literal[
    "source_excerpt",
    "user_input",
    "ai_explanation",
    "inference",
    "assumption",
    "unresolved",
    "visual",
]
CalloutStyle = Literal["note", "warning", "assumption", "unresolved", "conflict", "explanation"]
SectionStatus = Literal["pending", "generated", "validated", "failed", "skipped"]
DocumentGenerationStatus = Literal[
    "pending", "running", "completed", "partial", "failed", "cancelled"
]
GenerationStage = Literal[
    "validating_plan",
    "loading_sources",
    "extracting_knowledge",
    "indexing_evidence",
    "generating_sections",
    "validating",
    "assembling",
    "completed",
    "cancelled",
    "failed",
]
DocumentStatus = Literal["valid", "partial", "invalid"]
KnowledgeExtractionStatus = Literal["completed", "partial", "failed"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _zero_usage() -> TokenUsage:
    return TokenUsage(
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
        estimated=False,
        cost_usd=0.0,
    )


class TokenUsage(StrictModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated: bool = False
    cost_usd: float | None = Field(default=None, ge=0)
    calls: int = Field(default=0, ge=0)

    def add(self, other: TokenUsage) -> TokenUsage:
        costs = [value for value in (self.cost_usd, other.cost_usd) if value is not None]
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
            estimated=self.estimated or other.estimated,
            cost_usd=round(sum(costs), 8) if costs else None,
            calls=self.calls + other.calls,
        )


class EvidenceReference(StrictModel):
    source_id: UUID
    block_id: UUID
    locator: str | None = Field(default=None, max_length=500)
    excerpt: str = Field(default="", max_length=600)


class Citation(StrictModel):
    citation_id: str = Field(pattern=r"^cite_[a-f0-9]{16}$")
    source_id: UUID
    block_id: UUID
    label: str = Field(min_length=1, max_length=500)
    locator: str | None = Field(default=None, max_length=500)
    excerpt: str = Field(default="", max_length=500)


class KnowledgeItem(StrictModel):
    item_id: str = Field(pattern=r"^ki_[a-f0-9]{16}$")
    item_type: KnowledgeItemType
    claim_type: ClaimType
    content: str = Field(min_length=1, max_length=2000)
    normalized_content: str = Field(min_length=1, max_length=2000)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    block_ids: list[UUID] = Field(default_factory=list, max_length=100)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list, max_length=100)
    confidence: float = Field(ge=0, le=1)
    verification_status: VerificationStatus
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeConflictStatement(StrictModel):
    source_id: UUID
    block_id: UUID
    statement: str = Field(min_length=1, max_length=1000)


class KnowledgeConflict(StrictModel):
    conflict_id: str = Field(min_length=2, max_length=160)
    conflict_type: Literal["numeric", "opposite_state", "technology", "provider"]
    attribute: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    statements: list[KnowledgeConflictStatement] = Field(min_length=1, max_length=16)
    status: Literal["unresolved"] = "unresolved"
    related_item_ids: list[str] = Field(default_factory=list, max_length=50)
    affected_section_ids: list[str] = Field(default_factory=list, max_length=50)


class KnowledgeBatchSummary(StrictModel):
    batch_index: int = Field(ge=0)
    status: Literal["completed", "failed"] = "completed"
    source_ids: list[UUID] = Field(default_factory=list)
    block_ids: list[UUID] = Field(default_factory=list)
    block_count: int = Field(ge=0)
    char_count: int = Field(ge=0)
    truncated: bool = False
    item_count: int = Field(default=0, ge=0)
    error_code: str | None = None


class GenerationIssue(StrictModel):
    code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)
    severity: Literal["error", "warning"] = "error"
    stage: str | None = Field(default=None, max_length=50)
    section_id: str | None = Field(default=None, max_length=80)
    source_id: UUID | None = None
    retryable: bool | None = None
    attempts: int | None = Field(default=None, ge=0)
    provider: str | None = Field(default=None, max_length=30)


class GenerationValidationIssue(StrictModel):
    code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)
    severity: Literal["error", "warning"] = "error"
    section_id: str | None = Field(default=None, max_length=80)
    block_id: str | None = Field(default=None, max_length=80)
    item_id: str | None = Field(default=None, max_length=80)


class KnowledgeExtractionContent(StrictModel):
    items: list[KnowledgeItem] = Field(default_factory=list, max_length=5000)
    conflicts: list[KnowledgeConflict] = Field(default_factory=list, max_length=200)
    batches: list[KnowledgeBatchSummary] = Field(default_factory=list, max_length=500)
    source_block_count: int = Field(default=0, ge=0)
    processed_block_count: int = Field(default=0, ge=0)
    skipped_block_count: int = Field(default=0, ge=0)
    total_chars_processed: int = Field(default=0, ge=0)
    truncated: bool = False


# ---------------------------------------------------------------------------
# Canonical content blocks
# ---------------------------------------------------------------------------


class _BlockBase(StrictModel):
    block_id: str = Field(pattern=r"^blk_[a-f0-9]{16}$")
    block_type: str
    order: int = Field(ge=0, le=10_000)
    provenance_kind: ProvenanceKind = "source_excerpt"
    evidence_refs: list[EvidenceReference] = Field(default_factory=list, max_length=20)
    citation_ids: list[str] = Field(default_factory=list, max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)


ShortText = Annotated[str, Field(min_length=1, max_length=1000)]
ListItem = Annotated[str, Field(min_length=1, max_length=1000)]


class ParagraphBlock(_BlockBase):
    block_type: Literal["paragraph"] = "paragraph"
    text: str = Field(min_length=1, max_length=8000)


class HeadingBlock(_BlockBase):
    block_type: Literal["heading"] = "heading"
    text: str = Field(min_length=1, max_length=500)
    level: int = Field(default=2, ge=1, le=6)


class BulletListBlock(_BlockBase):
    block_type: Literal["bullet_list"] = "bullet_list"
    items: list[ListItem] = Field(min_length=1, max_length=30)


class NumberedListBlock(_BlockBase):
    block_type: Literal["numbered_list"] = "numbered_list"
    items: list[ListItem] = Field(min_length=1, max_length=30)


class TableBlock(_BlockBase):
    block_type: Literal["table"] = "table"
    headers: list[ShortText] = Field(min_length=1, max_length=12)
    rows: list[list[str]] = Field(default_factory=list, max_length=100)
    caption: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def rows_match_headers(self) -> TableBlock:
        width = len(self.headers)
        for row in self.rows:
            if len(row) != width:
                raise ValueError("Every table row must have the same number of cells as headers.")
            if any(len(cell) > 1000 for cell in row):
                raise ValueError("Table cells must be at most 1000 characters.")
        return self


class CodeBlock(_BlockBase):
    block_type: Literal["code_block"] = "code_block"
    code: str = Field(min_length=1, max_length=8000)
    language: str | None = Field(default=None, max_length=30)
    caption: str | None = Field(default=None, max_length=300)


class QuoteBlock(_BlockBase):
    block_type: Literal["quote"] = "quote"
    text: str = Field(min_length=1, max_length=4000)
    attribution: str | None = Field(default=None, max_length=200)


class FormulaBlock(_BlockBase):
    block_type: Literal["formula"] = "formula"
    expression: str = Field(min_length=1, max_length=1000)
    explanation: str | None = Field(default=None, max_length=1000)


class CalloutBlock(_BlockBase):
    block_type: Literal["callout"] = "callout"
    style: CalloutStyle = "note"
    text: str = Field(min_length=1, max_length=3000)
    title: str | None = Field(default=None, max_length=200)


class CitationReferenceBlock(_BlockBase):
    block_type: Literal["citation_reference"] = "citation_reference"
    citation_ids: list[str] = Field(min_length=1, max_length=20)
    label: str | None = Field(default=None, max_length=300)


class DiagramPlaceholderBlock(_BlockBase):
    block_type: Literal["diagram_placeholder"] = "diagram_placeholder"
    diagram_type: DiagramType
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    concepts: list[str] = Field(default_factory=list, max_length=20)
    diagram_spec: dict[str, Any] | None = None


ContentBlock = Annotated[
    ParagraphBlock
    | HeadingBlock
    | BulletListBlock
    | NumberedListBlock
    | TableBlock
    | CodeBlock
    | QuoteBlock
    | FormulaBlock
    | CalloutBlock
    | CitationReferenceBlock
    | DiagramPlaceholderBlock,
    Field(discriminator="block_type"),
]


# ---------------------------------------------------------------------------
# Provider structured-output drafts (no canonical IDs)
# ---------------------------------------------------------------------------


class ProviderEvidenceRef(StrictModel):
    source_id: UUID
    block_id: UUID


class _ProviderBlockBase(StrictModel):
    block_type: str
    provenance_kind: ProvenanceKind = "source_excerpt"
    evidence_refs: list[ProviderEvidenceRef] = Field(default_factory=list, max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderParagraphDraft(_ProviderBlockBase):
    block_type: Literal["paragraph"] = "paragraph"
    text: str = Field(min_length=1, max_length=8000)


class ProviderHeadingDraft(_ProviderBlockBase):
    block_type: Literal["heading"] = "heading"
    text: str = Field(min_length=1, max_length=500)
    level: int = Field(default=2, ge=1, le=6)


class ProviderBulletListDraft(_ProviderBlockBase):
    block_type: Literal["bullet_list"] = "bullet_list"
    items: list[ListItem] = Field(min_length=1, max_length=30)


class ProviderNumberedListDraft(_ProviderBlockBase):
    block_type: Literal["numbered_list"] = "numbered_list"
    items: list[ListItem] = Field(min_length=1, max_length=30)


class ProviderTableDraft(_ProviderBlockBase):
    block_type: Literal["table"] = "table"
    headers: list[ShortText] = Field(min_length=1, max_length=12)
    rows: list[list[str]] = Field(default_factory=list, max_length=100)
    caption: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def rows_match_headers(self) -> ProviderTableDraft:
        width = len(self.headers)
        for row in self.rows:
            if len(row) != width:
                raise ValueError("Every table row must match the header cell count.")
            if any(len(cell) > 1000 for cell in row):
                raise ValueError("Table cells must be at most 1000 characters.")
        return self


class ProviderCodeBlockDraft(_ProviderBlockBase):
    block_type: Literal["code_block"] = "code_block"
    code: str = Field(min_length=1, max_length=8000)
    language: str | None = Field(default=None, max_length=30)
    caption: str | None = Field(default=None, max_length=300)


class ProviderQuoteDraft(_ProviderBlockBase):
    block_type: Literal["quote"] = "quote"
    text: str = Field(min_length=1, max_length=4000)
    attribution: str | None = Field(default=None, max_length=200)


class ProviderFormulaDraft(_ProviderBlockBase):
    block_type: Literal["formula"] = "formula"
    expression: str = Field(min_length=1, max_length=1000)
    explanation: str | None = Field(default=None, max_length=1000)


class ProviderCalloutDraft(_ProviderBlockBase):
    block_type: Literal["callout"] = "callout"
    style: CalloutStyle = "note"
    text: str = Field(min_length=1, max_length=3000)
    title: str | None = Field(default=None, max_length=200)


class ProviderCitationReferenceDraft(_ProviderBlockBase):
    block_type: Literal["citation_reference"] = "citation_reference"
    citation_ids: list[str] = Field(min_length=1, max_length=20)
    label: str | None = Field(default=None, max_length=300)


class ProviderDiagramPlaceholderDraft(_ProviderBlockBase):
    block_type: Literal["diagram_placeholder"] = "diagram_placeholder"
    diagram_type: DiagramType
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    concepts: list[str] = Field(default_factory=list, max_length=20)


ProviderContentBlock = Annotated[
    ProviderParagraphDraft
    | ProviderHeadingDraft
    | ProviderBulletListDraft
    | ProviderNumberedListDraft
    | ProviderTableDraft
    | ProviderCodeBlockDraft
    | ProviderQuoteDraft
    | ProviderFormulaDraft
    | ProviderCalloutDraft
    | ProviderCitationReferenceDraft
    | ProviderDiagramPlaceholderDraft,
    Field(discriminator="block_type"),
]


class ProviderSectionDraft(StrictModel):
    section_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{1,63}$")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    blocks: list[ProviderContentBlock] = Field(default_factory=list, max_length=40)
    subsections: list[ProviderSectionDraft] = Field(default_factory=list, max_length=12)

    def depth(self) -> int:
        if not self.subsections:
            return 1
        return 1 + max(child.depth() for child in self.subsections)

    @model_validator(mode="after")
    def bounded_depth(self) -> ProviderSectionDraft:
        if self.depth() > 3:
            raise ValueError("Provider subsections may be at most three levels deep.")
        return self


class ProviderKnowledgeItemDraft(StrictModel):
    item_type: KnowledgeItemType
    claim_type: ClaimType = "source_fact"
    content: str = Field(min_length=1, max_length=2000)
    source_ids: list[UUID] = Field(default_factory=list, max_length=30)
    block_ids: list[UUID] = Field(default_factory=list, max_length=30)
    confidence: float = Field(default=0.7, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderConflictStatementDraft(StrictModel):
    source_id: UUID
    block_id: UUID
    statement: str = Field(min_length=1, max_length=1000)


class ProviderConflictDraft(StrictModel):
    attribute: str = Field(min_length=1, max_length=100)
    conflict_type: Literal["numeric", "opposite_state", "technology"] = "opposite_state"
    description: str = Field(min_length=1, max_length=1000)
    statements: list[ProviderConflictStatementDraft] = Field(min_length=1, max_length=16)


class ProviderKnowledgeBatchDraft(StrictModel):
    items: list[ProviderKnowledgeItemDraft] = Field(default_factory=list, max_length=100)
    conflicts: list[ProviderConflictDraft] = Field(default_factory=list, max_length=20)


# ---------------------------------------------------------------------------
# Canonical document sections and document
# ---------------------------------------------------------------------------


class SectionGenerationMetadata(StrictModel):
    provider: str | None = Field(default=None, max_length=30)
    model: str | None = Field(default=None, max_length=120)
    attempts: int = Field(default=1, ge=1)
    duration_ms: int = Field(default=0, ge=0)
    usage: TokenUsage = Field(default_factory=_zero_usage)
    retried: bool = False
    explanation_allowed: bool = False


class SectionValidation(StrictModel):
    valid: bool
    errors: list[GenerationValidationIssue] = Field(default_factory=list)
    warnings: list[GenerationValidationIssue] = Field(default_factory=list)


class DocumentSection(StrictModel):
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    title: str = Field(min_length=1, max_length=200)
    section_type: str = Field(default="content", min_length=1, max_length=80)
    order: int = Field(ge=0, le=10_000)
    required: bool = True
    status: SectionStatus = "validated"
    blocks: list[ContentBlock] = Field(default_factory=list, max_length=80)
    subsections: list[DocumentSection] = Field(default_factory=list, max_length=20)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list, max_length=100)
    citation_ids: list[str] = Field(default_factory=list, max_length=100)
    validation: SectionValidation
    metadata: SectionGenerationMetadata

    def depth(self) -> int:
        if not self.subsections:
            return 1
        return 1 + max(child.depth() for child in self.subsections)

    @model_validator(mode="after")
    def bounded_depth(self) -> DocumentSection:
        if self.depth() > 5:
            raise ValueError("Subsections may be at most five levels deep.")
        return self


class GenerationEffectiveOptions(StrictModel):
    audience: str = Field(min_length=1, max_length=300)
    detail_level: Literal["brief", "standard", "detailed", "comprehensive"] = "standard"
    tone: str = Field(default="professional", min_length=1, max_length=80)
    language: str = Field(default="en", min_length=2, max_length=20)
    document_type: str = Field(min_length=1, max_length=80)
    output_format: OutputFormat = "markdown"
    citation_required: bool = False
    source_grounding_required: bool = True
    allow_explanations: bool
    diagram_preference: Literal["auto", "none", "requested"] = "auto"
    requested_diagram_types: list[DiagramType] = Field(default_factory=list, max_length=20)
    purpose: str | None = Field(default=None, max_length=500)
    audience_preset: str | None = Field(default=None, max_length=40)
    content_requirements: list[str] = Field(default_factory=list, max_length=12)
    writing_style: str = Field(default="professional", max_length=40)
    reading_level: str = Field(default="standard", max_length=40)
    terminology_preferences: str | None = Field(default=None, max_length=500)
    additional_instructions: str | None = Field(default=None, max_length=2000)
    structure_mode: str = Field(default="auto", max_length=40)
    depth_profile: dict[str, Any] | None = None

    @classmethod
    def from_plan(
        cls, plan: DocumentPlanContent, *, allow_explanations: bool
    ) -> GenerationEffectiveOptions:
        from app.generation.profiles import resolve_depth_profile

        configuration: PlanConfiguration = plan.configuration
        spec = configuration.creation_spec
        profile = resolve_depth_profile(plan.detail_level)
        return cls(
            audience=plan.target_audience,
            detail_level=plan.detail_level,
            tone=configuration.tone,
            language=configuration.language,
            document_type=plan.document_type,
            output_format=plan.expected_output_format,
            citation_required=configuration.citation_required,
            source_grounding_required=configuration.source_grounding_required,
            allow_explanations=allow_explanations,
            diagram_preference=configuration.diagram_preference,
            requested_diagram_types=list(configuration.requested_diagram_types),
            purpose=spec.purpose,
            audience_preset=spec.audience_preset,
            content_requirements=list(spec.content_requirements),
            writing_style=spec.writing_style,
            reading_level=spec.reading_level,
            terminology_preferences=spec.terminology_preferences,
            additional_instructions=spec.additional_instructions,
            structure_mode=spec.structure_mode,
            depth_profile=profile.to_metadata(),
        )


class DocumentMetadata(StrictModel):
    document_id: UUID | None = None
    generation_id: UUID | None = None
    plan_id: UUID
    project_id: UUID | None = None
    version: int | None = Field(default=None, ge=1)
    schema_version: Literal["1.0"] = "1.0"
    document_type: str = Field(min_length=1, max_length=80)
    task_type: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    audience: str = Field(min_length=1, max_length=300)
    detail_level: Literal["brief", "standard", "detailed", "comprehensive"]
    tone: str = Field(min_length=1, max_length=80)
    language: str = Field(min_length=2, max_length=20)
    output_format: OutputFormat = "markdown"
    citation_required: bool = False
    source_grounding_required: bool = True
    allow_explanations: bool = False
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DocumentAssumption(StrictModel):
    statement: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=1000)
    origin: Literal["configuration_default", "request_interpretation", "provider", "planner"] = (
        "planner"
    )


class DocumentMissingInfo(StrictModel):
    item_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,79}$")
    description: str = Field(min_length=1, max_length=1000)
    category: Literal["source", "configuration", "document_content", "conflict", "research"] = (
        "document_content"
    )
    impact: str = Field(default="May reduce document completeness.", max_length=1000)
    blocking: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)
    related_section_ids: list[str] = Field(default_factory=list, max_length=20)
    source_references: list[SourceReference] = Field(default_factory=list, max_length=20)


class UnresolvedItem(StrictModel):
    item_id: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    reason: str = Field(min_length=2, max_length=80)
    section_id: str | None = Field(default=None, max_length=80)
    conflict_id: str | None = Field(default=None, max_length=160)
    related_item_ids: list[str] = Field(default_factory=list, max_length=50)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list, max_length=30)


class DocumentValidationSummary(StrictModel):
    valid: bool
    structural_valid: bool = True
    schema_valid: bool = True
    errors: list[GenerationValidationIssue] = Field(default_factory=list)
    warnings: list[GenerationValidationIssue] = Field(default_factory=list)
    required_section_coverage: float = Field(default=1.0, ge=0, le=1)
    factual_support_rate: float = Field(default=1.0, ge=0, le=1)
    citation_correctness: float = Field(default=1.0, ge=0, le=1)
    unsupported_claim_rate: float = Field(default=0.0, ge=0, le=1)
    source_coverage: float = Field(default=1.0, ge=0, le=1)
    duplicate_content_rate: float = Field(default=0.0, ge=0, le=1)
    preserved_conflicts: int = Field(default=0, ge=0)
    required_section_count: int = Field(default=0, ge=0)
    required_sections_generated: int = Field(default=0, ge=0)


class GenerationMetadata(StrictModel):
    provider: str | None = Field(default=None, max_length=30)
    model: str | None = Field(default=None, max_length=120)
    duration_ms: int = Field(default=0, ge=0)
    usage: TokenUsage = Field(default_factory=_zero_usage)
    provider_calls: int = Field(default=0, ge=0)
    batch_count: int = Field(default=0, ge=0)
    knowledge_item_count: int = Field(default=0, ge=0)
    knowledge_conflict_count: int = Field(default=0, ge=0)
    section_count: int = Field(default=0, ge=0)
    failed_section_ids: list[str] = Field(default_factory=list, max_length=100)
    retried_sections: list[str] = Field(default_factory=list, max_length=100)
    options: GenerationEffectiveOptions
    stage_timings_ms: dict[str, int] = Field(default_factory=dict)
    retrieval: dict[str, Any] | None = None


class CanonicalDocument(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    metadata: DocumentMetadata
    document_type: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    executive_summary: str = Field(min_length=1, max_length=4000)
    sections: list[DocumentSection] = Field(default_factory=list, max_length=100)
    citations: list[Citation] = Field(default_factory=list, max_length=2000)
    assumptions: list[DocumentAssumption] = Field(default_factory=list, max_length=100)
    missing_information: list[DocumentMissingInfo] = Field(default_factory=list, max_length=100)
    unresolved_items: list[UnresolvedItem] = Field(default_factory=list, max_length=500)
    conflicts: list[KnowledgeConflict] = Field(default_factory=list, max_length=200)
    validation: DocumentValidationSummary
    generation_metadata: GenerationMetadata

    @model_validator(mode="after")
    def unique_citations_and_sections(self) -> CanonicalDocument:
        citation_ids = [citation.citation_id for citation in self.citations]
        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError("Citation identifiers must be unique.")
        section_ids = [section.section_id for section in self.sections]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("Top-level section identifiers must be unique.")
        return self


# ---------------------------------------------------------------------------
# Report and API request/response models
# ---------------------------------------------------------------------------


class RetryRecord(StrictModel):
    section_id: str = Field(min_length=1, max_length=80)
    attempt: int = Field(ge=1)
    error_code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)


class SectionFailure(StrictModel):
    section_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    error_code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)
    attempts: int = Field(ge=1)
    validation_errors: list[GenerationValidationIssue] = Field(default_factory=list)


class GenerationProgress(StrictModel):
    stage: GenerationStage
    total_sections: int = Field(default=0, ge=0)
    completed_sections: int = Field(default=0, ge=0)
    failed_sections: int = Field(default=0, ge=0)
    current_section_id: str | None = Field(default=None, max_length=80)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class GenerationReport(StrictModel):
    status: DocumentGenerationStatus
    stage: GenerationStage
    provider: str | None = Field(default=None, max_length=30)
    model: str | None = Field(default=None, max_length=120)
    total_sections: int = Field(default=0, ge=0)
    completed_sections: int = Field(default=0, ge=0)
    failed_sections: list[SectionFailure] = Field(default_factory=list, max_length=100)
    skipped_section_ids: list[str] = Field(default_factory=list, max_length=100)
    retries: list[RetryRecord] = Field(default_factory=list, max_length=500)
    selected_source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    knowledge_item_count: int = Field(default=0, ge=0)
    knowledge_conflict_count: int = Field(default=0, ge=0)
    batch_count: int = Field(default=0, ge=0)
    usage: TokenUsage = Field(default_factory=_zero_usage)
    duration_ms: int = Field(default=0, ge=0)
    options: GenerationEffectiveOptions
    validation: DocumentValidationSummary | None = None
    errors: list[GenerationIssue] = Field(default_factory=list, max_length=200)
    document_id: UUID | None = None
    document_version: int | None = Field(default=None, ge=1)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    retrieval: dict[str, Any] | None = None


class GenerationStartRequest(StrictModel):
    allow_explanations: bool | None = None
    target_section_ids: list[str] | None = Field(default=None, max_length=100)
    retrieval_mode: Literal[
        "auto",
        "lexical",
        "dense",
        "sparse",
        "hybrid",
        "hybrid_rerank",
        "hybrid_corrective",
    ] = "auto"


class GenerationJobResponse(StrictModel):
    generation_id: UUID
    project_id: UUID
    plan_id: UUID
    status: DocumentGenerationStatus
    stage: GenerationStage
    provider: str | None = Field(default=None, max_length=30)
    model: str | None = Field(default=None, max_length=120)
    progress: GenerationProgress
    options: GenerationEffectiveOptions
    usage: TokenUsage = Field(default_factory=_zero_usage)
    report: GenerationReport | None = None
    errors: list[GenerationIssue] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    cancel_requested: bool = False
    document_id: UUID | None = None
    document_version: int | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime


class GenerationListResponse(StrictModel):
    items: list[GenerationJobResponse]
    total: int = Field(ge=0)


class GeneratedSectionResponse(StrictModel):
    generation_id: UUID
    project_id: UUID
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    order_index: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    section_type: str = Field(min_length=1, max_length=80)
    status: SectionStatus
    blocks: list[ContentBlock] = Field(default_factory=list)
    subsections: list[DocumentSection] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    validation: SectionValidation
    metadata: SectionGenerationMetadata
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class GeneratedSectionListResponse(StrictModel):
    items: list[GeneratedSectionResponse]
    total: int = Field(ge=0)


class KnowledgeExtractionResponse(KnowledgeExtractionContent):
    extraction_id: UUID
    generation_id: UUID
    project_id: UUID
    status: KnowledgeExtractionStatus
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage = Field(default_factory=_zero_usage)
    errors: list[GenerationIssue] = Field(default_factory=list)
    duration_ms: int = 0
    created_at: datetime
    updated_at: datetime


class GenerationErrorListResponse(StrictModel):
    items: list[GenerationIssue]
    total: int = Field(ge=0)


class GeneratedDocumentSummary(StrictModel):
    document_id: UUID
    project_id: UUID
    plan_id: UUID
    generation_id: UUID
    version: int = Field(ge=1)
    status: DocumentStatus
    schema_version: Literal["1.0"] = "1.0"
    title: str
    document_type: str
    section_count: int = Field(ge=0)
    valid: bool
    provider: str | None = None
    model: str | None = None
    created_at: datetime


class GeneratedDocumentListResponse(StrictModel):
    items: list[GeneratedDocumentSummary]
    total: int = Field(ge=0)


class GeneratedDocumentResponse(GeneratedDocumentSummary):
    document: CanonicalDocument


def resolve_allow_explanations(requested: bool | None, plan: DocumentPlanContent) -> bool:
    if requested is not None:
        return requested
    has_sources = bool(plan.source_analysis.selected_sources)
    if not has_sources:
        return True
    return not plan.configuration.source_grounding_required


# Helper types referenced by builders/engine/tests.
PlanSectionModel = PlanSection
