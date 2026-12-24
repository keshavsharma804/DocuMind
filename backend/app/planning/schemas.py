from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

TaskType = Literal[
    "generate_from_prompt",
    "generate_from_sources",
    "transform_source",
    "summarize_source",
    "combine_sources",
    "technical_documentation",
    "research_report",
    "create_structured_deliverables",
]

DiagramType = Literal[
    "architecture",
    "flowchart",
    "sequence",
    "er",
    "class",
    "data_flow",
    "deployment",
]

DiagramOrigin = Literal["user_requested", "auto_suggested"]
PlanStatus = Literal["draft", "needs_clarification", "approved"]
PlanAction = Literal["created", "config_updated", "sections_updated", "approved"]
DetailLevel = Literal["brief", "standard", "detailed", "comprehensive"]
DiagramPreference = Literal["auto", "none", "requested"]
OutputFormat = Literal["markdown", "html", "json", "docx", "pdf"]
IssueSeverity = Literal["error", "warning"]
AudiencePreset = Literal[
    "beginner",
    "student",
    "technical_professional",
    "business_professional",
    "executive",
    "researcher",
    "custom",
]
WritingStyle = Literal[
    "formal",
    "professional",
    "conversational",
    "academic",
    "instructional",
]
ReadingLevel = Literal["simple", "standard", "advanced"]
StructureMode = Literal["auto", "template", "custom"]
ContentRequirement = Literal[
    "simple_explanations",
    "technical_explanations",
    "practical_examples",
    "step_by_step_instructions",
    "tables",
    "comparisons",
    "key_takeaways",
    "important_definitions",
    "checklists",
    "faqs",
    "exercises_and_questions",
    "recommendations_and_actions",
]


class DocumentCreationSpec(BaseModel):
    """Typed, backward-compatible Phase 8 document creation specification."""

    model_config = ConfigDict(extra="forbid")

    purpose: str | None = Field(default=None, min_length=1, max_length=500)
    audience_preset: AudiencePreset | None = None
    content_requirements: list[ContentRequirement] = Field(default_factory=list, max_length=12)
    writing_style: WritingStyle = "professional"
    reading_level: ReadingLevel = "standard"
    terminology_preferences: str | None = Field(default=None, min_length=1, max_length=500)
    additional_instructions: str | None = Field(default=None, min_length=1, max_length=2000)
    structure_mode: StructureMode = "auto"

    @model_validator(mode="after")
    def dedupe_content_requirements(self) -> "DocumentCreationSpec":
        if self.content_requirements:
            self.content_requirements = list(dict.fromkeys(self.content_requirements))
        return self


class SourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    block_id: UUID | None = None
    locator: str | None = Field(default=None, max_length=500)


class PlanConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audience: str = Field(min_length=1, max_length=300)
    detail_level: DetailLevel = "standard"
    tone: str = Field(default="professional", min_length=1, max_length=80)
    language: str = Field(
        default="en", min_length=2, max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"
    )
    document_type: str = Field(min_length=3, max_length=80)
    output_format: OutputFormat = "markdown"
    citation_required: bool = False
    diagram_preference: DiagramPreference = "auto"
    requested_diagram_types: list[DiagramType] = Field(default_factory=list)
    source_grounding_required: bool = True
    external_research_enabled: bool = False
    creation_spec: DocumentCreationSpec = Field(default_factory=DocumentCreationSpec)


class PlanCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_text: str = Field(min_length=3, max_length=20_000)
    task_type: TaskType | None = None
    document_type: str | None = Field(default=None, min_length=3, max_length=80)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    source_ids: list[UUID] | None = Field(default=None, max_length=50)
    audience: str | None = Field(default=None, min_length=1, max_length=300)
    detail_level: DetailLevel | None = None
    tone: str | None = Field(default=None, min_length=1, max_length=80)
    language: str = Field(
        default="en", min_length=2, max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"
    )
    output_format: OutputFormat = "markdown"
    citation_required: bool = False
    diagram_preference: DiagramPreference = "auto"
    requested_diagram_types: list[DiagramType] = Field(default_factory=list)
    source_grounding_required: bool = True
    external_research_enabled: bool = False
    creation_spec: DocumentCreationSpec | None = None


class PlanConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: str | None = Field(default=None, min_length=3, max_length=80)
    audience: str | None = Field(default=None, min_length=1, max_length=300)
    detail_level: DetailLevel | None = None
    tone: str | None = Field(default=None, min_length=1, max_length=80)
    language: str | None = Field(
        default=None, min_length=2, max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"
    )
    output_format: OutputFormat | None = None
    citation_required: bool | None = None
    diagram_preference: DiagramPreference | None = None
    requested_diagram_types: list[DiagramType] | None = None
    source_grounding_required: bool | None = None
    external_research_enabled: bool | None = None
    creation_spec: DocumentCreationSpec | None = None

    @model_validator(mode="after")
    def require_update(self) -> "PlanConfigUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one configuration field must be supplied.")
        return self


class PlanSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    required: bool = True
    required_content: list[str] = Field(default_factory=list, max_length=20)
    expected_content_types: list[str] = Field(default_factory=list, max_length=20)
    source_references: list[SourceReference] = Field(default_factory=list, max_length=20)


class DiagramSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diagram_type: DiagramType
    title: str = Field(min_length=1, max_length=200)
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    concepts: list[str] = Field(default_factory=list, max_length=20)
    rationale: str = Field(min_length=1, max_length=1000)
    required_source_references: list[SourceReference] = Field(default_factory=list, max_length=20)
    origin: DiagramOrigin


class PlanSectionsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[PlanSection] = Field(min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    executive_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    suggested_diagrams: list[DiagramSuggestion] | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def unique_sections(self) -> "PlanSectionsUpdate":
        ids = [section.section_id for section in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError("Section identifiers must be unique.")
        return self


class MissingInfoItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,79}$")
    description: str = Field(min_length=1, max_length=1000)
    category: Literal["source", "configuration", "document_content", "conflict", "research"] = (
        "document_content"
    )
    impact: str = Field(default="May reduce plan completeness.", max_length=1000)
    blocking: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)
    related_section_ids: list[str] = Field(default_factory=list, max_length=20)
    source_references: list[SourceReference] = Field(default_factory=list, max_length=20)


class Assumption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=1000)
    origin: Literal["configuration_default", "request_interpretation", "provider", "planner"] = (
        "planner"
    )


class UserSuppliedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)
    category: Literal["request_statement", "configuration"] = "request_statement"


class SourceSupportedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)
    source_id: UUID
    block_id: UUID | None = None


class InformationProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_supplied: list[UserSuppliedFact] = Field(default_factory=list)
    source_supported: list[SourceSupportedFact] = Field(default_factory=list)


class ValidationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    description: str
    severity: IssueSeverity = "warning"


class SourceSectionRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: UUID
    heading_path: list[str] = Field(default_factory=list)
    block_type: str
    excerpt: str


class SourceSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    display_name: str
    source_type: str
    extraction_status: str
    original_filename: str | None = None
    source_url: str | None = None
    total_blocks: int = 0
    relevant_sections: list[SourceSectionRef] = Field(default_factory=list)


class ConflictStatement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    block_id: UUID
    statement: str


class SourceConflict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflict_id: str
    conflict_type: Literal["numeric", "opposite_state", "technology"]
    attribute: str
    description: str
    statements: list[ConflictStatement]
    affected_section_ids: list[str] = Field(default_factory=list)
    severity: Literal["warning"] = "warning"


class SourceAnalysisSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_sources: list[SourceSummary] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    conflicts: list[SourceConflict] = Field(default_factory=list)
    context_chars_used: int = 0
    context_truncated: bool = False
    excluded_source_ids: list[UUID] = Field(default_factory=list)


class ClassificationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_reason: str
    document_type_reason: str
    ambiguous: bool = False
    unsupported_reason: str | None = None


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    severity: IssueSeverity
    section_id: str | None = None
    source_id: UUID | None = None


class ValidationResponse(BaseModel):
    plan_id: UUID
    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


class DocumentPlanContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: TaskType
    document_type: str
    title: str = Field(min_length=1, max_length=500)
    executive_summary: str = Field(min_length=1, max_length=4000)
    target_audience: str = Field(min_length=1, max_length=300)
    detail_level: DetailLevel
    configuration: PlanConfiguration
    sections: list[PlanSection] = Field(min_length=1, max_length=100)
    expected_output_format: OutputFormat
    suggested_diagrams: list[DiagramSuggestion] = Field(default_factory=list)
    missing_information: list[MissingInfoItem] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    information_provenance: InformationProvenance
    source_analysis: SourceAnalysisSummary
    validation_rules: list[ValidationRule] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    classification: ClassificationSummary

    @model_validator(mode="after")
    def unique_sections(self) -> "DocumentPlanContent":
        ids = [section.section_id for section in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError("Section identifiers must be unique.")
        return self


class PlanResponse(DocumentPlanContent):
    plan_id: UUID
    project_id: UUID
    status: PlanStatus
    current_revision: int = Field(ge=1)
    provider: str | None = None
    model: str | None = None
    created_at: datetime
    updated_at: datetime


class PlanListResponse(BaseModel):
    items: list[PlanResponse]
    total: int


class PlanRevisionResponse(BaseModel):
    revision_id: UUID
    plan_id: UUID
    project_id: UUID
    revision_number: int
    action: PlanAction
    provider: str | None = None
    model: str | None = None
    created_at: datetime
    snapshot: PlanResponse


class PlanRevisionListResponse(BaseModel):
    items: list[PlanRevisionResponse]
    total: int
