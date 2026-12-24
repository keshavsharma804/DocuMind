"""Extensible registry of supported document types for Phase 3 planning."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.planning.errors import PlanningError
from app.planning.schemas import DiagramType, ValidationRule


class SectionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    title: str
    description: str
    required_content: list[str] = Field(default_factory=list)
    expected_content_types: list[str] = Field(default_factory=list)


class DiagramTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diagram_type: DiagramType
    title: str
    section_id: str
    concepts: list[str] = Field(default_factory=list)
    rationale: str


class DocumentTypeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(pattern=r"^[a-z][a-z0-9_]{2,79}$")
    display_name: str
    description: str
    intended_audience: str
    required_sections: list[SectionSpec] = Field(min_length=1)
    optional_sections: list[SectionSpec] = Field(default_factory=list)
    validation_requirements: list[str] = Field(default_factory=list)
    suggested_diagrams: list[DiagramTemplate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_internal_references(self) -> "DocumentTypeSpec":
        ids = [s.section_id for s in self.required_sections + self.optional_sections]
        if len(ids) != len(set(ids)):
            raise ValueError("Section identifiers must be unique within a document type.")
        for diagram in self.suggested_diagrams:
            if diagram.section_id not in ids:
                raise ValueError(
                    f"Diagram {diagram.diagram_type!r} references unknown section "
                    f"{diagram.section_id!r}."
                )
        return self

    def section_specs(self) -> list[SectionSpec]:
        return [*self.required_sections, *self.optional_sections]

    def required_section_ids(self) -> list[str]:
        return [section.section_id for section in self.required_sections]

    def validation_rules(self) -> list[ValidationRule]:
        return [
            ValidationRule(rule_id=f"doc_{index + 1}", description=text, severity="error")
            for index, text in enumerate(self.validation_requirements)
        ]


class DocumentTypeRegistry:
    def __init__(self) -> None:
        self._items: dict[str, DocumentTypeSpec] = {}

    def register(self, spec: DocumentTypeSpec) -> None:
        if spec.identifier in self._items:
            raise ValueError(f"Document type {spec.identifier!r} is already registered.")
        self._items[spec.identifier] = spec

    def get(self, identifier: str) -> DocumentTypeSpec:
        spec = self._items.get(identifier)
        if spec is None:
            raise PlanningError(
                "unknown_document_type",
                f"Unsupported document type: {identifier}.",
                status_code=422,
            )
        return spec

    def has(self, identifier: str) -> bool:
        return identifier in self._items

    def list(self) -> list[DocumentTypeSpec]:
        return list(self._items.values())


def _section(
    section_id: str,
    title: str,
    description: str,
    required_content: list[str],
    content_types: list[str],
) -> SectionSpec:
    return SectionSpec(
        section_id=section_id,
        title=title,
        description=description,
        required_content=required_content,
        expected_content_types=content_types,
    )


def _diagram(
    diagram_type: DiagramType,
    title: str,
    section_id: str,
    concepts: list[str],
    rationale: str,
) -> DiagramTemplate:
    return DiagramTemplate(
        diagram_type=diagram_type,
        title=title,
        section_id=section_id,
        concepts=concepts,
        rationale=rationale,
    )


def build_default_registry() -> DocumentTypeRegistry:
    registry = DocumentTypeRegistry()

    registry.register(
        DocumentTypeSpec(
            identifier="product_requirements_document",
            display_name="Product Requirements Document",
            description=(
                "Defines the problem, target users, scope, requirements and success "
                "measures for a product or feature."
            ),
            intended_audience="Product managers, engineering leads, designers and stakeholders",
            required_sections=[
                _section(
                    "problem_and_objectives",
                    "Problem and Objectives",
                    "State the user problem, business goals and measurable objectives.",
                    ["Problem statement", "Goals and objectives"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "target_users",
                    "Target Users",
                    "Describe primary users, their needs and key user scenarios.",
                    ["User personas or segments", "Key user needs"],
                    ["narrative", "table"],
                ),
                _section(
                    "scope",
                    "Scope",
                    "Define what is in scope and explicitly out of scope.",
                    ["In-scope capabilities", "Out-of-scope items"],
                    ["bulleted_list", "table"],
                ),
                _section(
                    "functional_requirements",
                    "Functional Requirements",
                    "List prioritized functional requirements and acceptance criteria.",
                    ["Numbered requirements", "Acceptance criteria"],
                    ["requirements_list", "table"],
                ),
                _section(
                    "success_metrics",
                    "Success Metrics",
                    "Define how success will be measured and validated.",
                    ["Metrics and targets", "Measurement approach"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "constraints_and_assumptions",
                    "Constraints and Assumptions",
                    "Record technical, business, timeline and compliance constraints.",
                    ["Constraints", "Assumptions and dependencies"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "user_stories",
                    "User Stories",
                    "Optional user stories and journey details.",
                    ["User stories"],
                    ["bulleted_list"],
                ),
                _section(
                    "release_plan",
                    "Release Plan",
                    "Optional phased delivery outline.",
                    ["Milestones"],
                    ["timeline"],
                ),
            ],
            validation_requirements=[
                "Include objectives, target users, scope and functional requirements.",
                "Every functional requirement must be testable or mapped to acceptance criteria.",
                "Success metrics must be stated without inventing unsupported targets.",
            ],
            suggested_diagrams=[
                _diagram(
                    "flowchart",
                    "Primary User Flow",
                    "functional_requirements",
                    ["User", "Primary workflow", "Outcome"],
                    "Clarifies the main user journey implied by the functional requirements.",
                )
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="software_architecture_document",
            display_name="Software Architecture Document",
            description=(
                "Describes system structure, components, data, interfaces, quality "
                "attributes and deployment view."
            ),
            intended_audience="Architects, engineers, technical leads and operations staff",
            required_sections=[
                _section(
                    "overview_and_goals",
                    "Overview and Goals",
                    "Summarize the system purpose, architectural drivers and constraints.",
                    ["System overview", "Architectural goals and constraints"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "system_context",
                    "System Context",
                    "Identify users, external systems, boundaries and dependencies.",
                    ["Actors and external systems", "System boundary"],
                    ["narrative", "table"],
                ),
                _section(
                    "architecture_components",
                    "Architecture Components",
                    "Describe major components, responsibilities and interactions.",
                    ["Component responsibilities", "Component interactions"],
                    ["narrative", "table"],
                ),
                _section(
                    "data_architecture",
                    "Data Architecture",
                    "Describe data stores, ownership, flow and retention.",
                    ["Data stores and ownership", "Data flow and retention"],
                    ["narrative", "table"],
                ),
                _section(
                    "interfaces_and_integrations",
                    "Interfaces and Integrations",
                    "Document APIs, events, protocols and integration contracts.",
                    ["Internal and external interfaces", "Protocols and contracts"],
                    ["narrative", "table"],
                ),
                _section(
                    "security_and_nonfunctional",
                    "Security and Non-Functional Requirements",
                    "Capture security, reliability, performance, scalability and observability.",
                    ["Security model", "Quality attributes"],
                    ["bulleted_list", "table"],
                ),
                _section(
                    "deployment_view",
                    "Deployment View",
                    "Describe runtime environments, infrastructure and deployment topology.",
                    ["Environments", "Deployment topology"],
                    ["narrative", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "risks_and_tradeoffs",
                    "Risks and Tradeoffs",
                    "Optional architectural risks, alternatives and tradeoffs.",
                    ["Risks", "Tradeoffs"],
                    ["bulleted_list"],
                ),
                _section(
                    "observability",
                    "Observability",
                    "Optional logging, metrics, tracing and alerting details.",
                    ["Telemetry", "Alerts"],
                    ["bulleted_list"],
                ),
            ],
            validation_requirements=[
                "Describe system context, components, data and integration interfaces.",
                "Distinguish sourced facts from assumptions about the architecture.",
                "Cover deployment, security and quality attributes.",
            ],
            suggested_diagrams=[
                _diagram(
                    "architecture",
                    "System Architecture Overview",
                    "architecture_components",
                    ["Major components", "Connections", "External systems"],
                    "Shows component boundaries and interactions central to the architecture.",
                ),
                _diagram(
                    "data_flow",
                    "Data Flow Overview",
                    "data_architecture",
                    ["Data sources", "Data stores", "Data consumers"],
                    "Communicates how data moves through the described system.",
                ),
                _diagram(
                    "sequence",
                    "Key Integration Sequence",
                    "interfaces_and_integrations",
                    ["Client", "Service", "Dependency"],
                    "Clarifies interaction order across important interfaces.",
                ),
                _diagram(
                    "deployment",
                    "Deployment Topology",
                    "deployment_view",
                    ["Runtime environments", "Services", "Infrastructure"],
                    "Maps architectural components to runtime deployment units.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="technical_design_document",
            display_name="Technical Design Document",
            description=(
                "Specifies a proposed technical solution, component design, data model, "
                "interfaces, tradeoffs and validation approach."
            ),
            intended_audience="Engineers, reviewers and technical leads",
            required_sections=[
                _section(
                    "context_and_goals",
                    "Context and Goals",
                    "Explain the background, requirements and goals of the design.",
                    ["Problem context", "Design goals"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "proposed_design",
                    "Proposed Design",
                    "Describe the selected design and how its parts fit together.",
                    ["Design overview", "Key design decisions"],
                    ["narrative"],
                ),
                _section(
                    "component_details",
                    "Component Details",
                    "Detail component responsibilities, behavior and failure handling.",
                    ["Components", "Behavior and failure handling"],
                    ["narrative", "table"],
                ),
                _section(
                    "data_model",
                    "Data Model",
                    "Describe entities, schemas, storage and data lifecycle.",
                    ["Entities and schema", "Storage and retention"],
                    ["narrative", "table"],
                ),
                _section(
                    "interfaces",
                    "Interfaces",
                    "Define APIs, events, contracts and error behavior.",
                    ["Interfaces", "Contracts and errors"],
                    ["table", "code_reference"],
                ),
                _section(
                    "alternatives_and_tradeoffs",
                    "Alternatives and Tradeoffs",
                    "Compare alternatives and explain the chosen design's tradeoffs.",
                    ["Alternatives considered", "Tradeoffs and risks"],
                    ["narrative", "table"],
                ),
                _section(
                    "testing_and_validation",
                    "Testing and Validation",
                    "Describe how the design will be verified and rolled out safely.",
                    ["Test approach", "Validation criteria"],
                    ["bulleted_list", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "migration_plan",
                    "Migration Plan",
                    "Optional migration and compatibility steps.",
                    ["Migration steps"],
                    ["procedural_steps"],
                ),
                _section(
                    "rollout",
                    "Rollout",
                    "Optional release and rollout details.",
                    ["Rollout stages"],
                    ["timeline"],
                ),
            ],
            validation_requirements=[
                "Cover context, proposed design, data model, interfaces and tradeoffs.",
                "Identify assumptions and unresolved design questions explicitly.",
                "Include validation or testing approach for the proposed design.",
            ],
            suggested_diagrams=[
                _diagram(
                    "architecture",
                    "Proposed Component Design",
                    "proposed_design",
                    ["Components", "Responsibilities", "Dependencies"],
                    "Visualizes the proposed solution structure.",
                ),
                _diagram(
                    "sequence",
                    "Primary Interaction Sequence",
                    "interfaces",
                    ["Caller", "Service", "Data store"],
                    "Explains ordering and contracts for key interactions.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="api_documentation",
            display_name="API Documentation",
            description=(
                "Documents API purpose, authentication, endpoints, schemas, errors and "
                "versioning for developers."
            ),
            intended_audience="Application developers and integration partners",
            required_sections=[
                _section(
                    "overview",
                    "Overview",
                    "Describe the API purpose, base URL, conventions and lifecycle.",
                    ["Purpose", "Base URL and conventions"],
                    ["narrative", "table"],
                ),
                _section(
                    "authentication",
                    "Authentication",
                    "Explain authentication, authorization and credentials handling.",
                    ["Auth scheme", "Authorization rules"],
                    ["narrative", "table"],
                ),
                _section(
                    "endpoints",
                    "Endpoints",
                    "Document each endpoint, method, path, parameters and responses.",
                    ["Endpoint list", "Parameters and responses"],
                    ["table", "schema_reference"],
                ),
                _section(
                    "request_and_response_schemas",
                    "Request and Response Schemas",
                    "Define payload schemas, validation constraints and examples.",
                    ["Request schemas", "Response schemas"],
                    ["schema_reference", "example"],
                ),
                _section(
                    "error_handling",
                    "Error Handling",
                    "Document error response format and error codes.",
                    ["Error format", "Error codes and recovery"],
                    ["table", "narrative"],
                ),
                _section(
                    "rate_limits_and_versioning",
                    "Rate Limits and Versioning",
                    "Describe quotas, rate limits, pagination and versioning.",
                    ["Rate limits and quotas", "Versioning policy"],
                    ["bulleted_list", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "examples",
                    "Examples",
                    "Optional request and response examples.",
                    ["Request examples", "Response examples"],
                    ["code_reference"],
                ),
                _section(
                    "changelog",
                    "Changelog",
                    "Optional API version history.",
                    ["Version changes"],
                    ["timeline"],
                ),
            ],
            validation_requirements=[
                "Document authentication, endpoints and error handling.",
                "Endpoint definitions must match supplied OpenAPI or source evidence "
                "when available.",
                "Clearly mark unspecified authentication, rate limit or versioning details.",
            ],
            suggested_diagrams=[
                _diagram(
                    "sequence",
                    "API Request Lifecycle",
                    "endpoints",
                    ["Client", "API", "Authentication", "Backend service"],
                    "Shows how a request flows through authentication and processing.",
                )
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="database_design_document",
            display_name="Database Design Document",
            description=(
                "Defines entities, relationships, schema constraints, indexes, performance "
                "considerations and migration strategy."
            ),
            intended_audience="Database administrators, backend engineers and architects",
            required_sections=[
                _section(
                    "overview_and_scope",
                    "Overview and Scope",
                    "Describe the database purpose, scope and constraints.",
                    ["Database purpose", "Scope and constraints"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "entity_model",
                    "Entity Model",
                    "Describe entities, attributes and identifiers.",
                    ["Entity list", "Attributes and keys"],
                    ["table", "narrative"],
                ),
                _section(
                    "relationships",
                    "Relationships",
                    "Describe relationships, cardinality and ownership.",
                    ["Relationships", "Cardinality"],
                    ["table", "narrative"],
                ),
                _section(
                    "schema_and_constraints",
                    "Schema and Constraints",
                    "Define tables, data types, constraints and referential actions.",
                    ["Table definitions", "Constraints and indexes"],
                    ["schema_reference", "table"],
                ),
                _section(
                    "indexing_and_performance",
                    "Indexing and Performance",
                    "Explain query patterns, indexing and performance considerations.",
                    ["Query patterns", "Indexing strategy"],
                    ["narrative", "table"],
                ),
                _section(
                    "migration_strategy",
                    "Migration Strategy",
                    "Describe rollout, migration, rollback and compatibility.",
                    ["Migration steps", "Rollback and compatibility"],
                    ["procedural_steps"],
                ),
            ],
            optional_sections=[
                _section(
                    "retention_and_archival",
                    "Retention and Archival",
                    "Optional data retention and archival policy.",
                    ["Retention rules"],
                    ["bulleted_list"],
                ),
                _section(
                    "access_patterns",
                    "Access Patterns",
                    "Optional access patterns and operational queries.",
                    ["Access patterns"],
                    ["table"],
                ),
            ],
            validation_requirements=[
                "Define entities, relationships, schema constraints and indexing.",
                "Keep source-backed schema details distinct from proposed design choices.",
                "Document migration and rollback implications.",
            ],
            suggested_diagrams=[
                _diagram(
                    "er",
                    "Entity Relationship Diagram",
                    "entity_model",
                    ["Entities", "Relationships", "Cardinality"],
                    "Communicates the data model structure and relationships.",
                ),
                _diagram(
                    "data_flow",
                    "Database Data Flow",
                    "relationships",
                    ["Write paths", "Read paths", "Stores"],
                    "Shows how data enters and leaves the schema.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="implementation_plan",
            display_name="Implementation Plan",
            description=(
                "Breaks work into objectives, tasks, milestones, dependencies, resources "
                "and acceptance criteria."
            ),
            intended_audience="Project managers, engineering leads and delivery teams",
            required_sections=[
                _section(
                    "objectives_and_scope",
                    "Objectives and Scope",
                    "State delivery objectives, scope boundaries and success criteria.",
                    ["Objectives", "Scope and success criteria"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "work_breakdown",
                    "Work Breakdown",
                    "Break implementation into tasks with owners and estimates.",
                    ["Tasks and deliverables", "Dependencies and estimates"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "milestones_and_timeline",
                    "Milestones and Timeline",
                    "List milestones, sequencing and target dates or ranges.",
                    ["Milestones", "Timeline and sequencing"],
                    ["timeline", "table"],
                ),
                _section(
                    "dependencies_and_risks",
                    "Dependencies and Risks",
                    "Record dependencies, risks and mitigations.",
                    ["Dependencies", "Risks and mitigations"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "resource_plan",
                    "Resource Plan",
                    "Identify required roles, environments and tooling.",
                    ["Roles and responsibilities", "Environment and tooling needs"],
                    ["table"],
                ),
                _section(
                    "testing_and_acceptance",
                    "Testing and Acceptance",
                    "Define verification activities and acceptance criteria.",
                    ["Verification activities", "Acceptance criteria"],
                    ["bulleted_list", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "communication_plan",
                    "Communication Plan",
                    "Optional stakeholder communication and reporting.",
                    ["Stakeholders", "Cadence"],
                    ["table"],
                ),
                _section(
                    "rollback_plan",
                    "Rollback Plan",
                    "Optional rollback and contingency steps.",
                    ["Rollback triggers", "Rollback steps"],
                    ["procedural_steps"],
                ),
            ],
            validation_requirements=[
                "Include work breakdown, milestones, dependencies and acceptance criteria.",
                "Do not invent dates or owners; mark unknown planning details as missing.",
                "Ensure every major task maps to a deliverable or objective.",
            ],
            suggested_diagrams=[
                _diagram(
                    "flowchart",
                    "Implementation Flow",
                    "work_breakdown",
                    ["Task groups", "Dependencies", "Milestones"],
                    "Shows sequencing and dependencies across the work breakdown.",
                ),
                _diagram(
                    "sequence",
                    "Milestone Sequence",
                    "milestones_and_timeline",
                    ["Workstreams", "Milestones", "Review gates"],
                    "Clarifies delivery order and handoffs.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="test_plan",
            display_name="Test Plan",
            description=(
                "Defines test scope, strategy, environments, cases, coverage, entry/exit "
                "criteria and defect handling."
            ),
            intended_audience="QA engineers, test leads, developers and release managers",
            required_sections=[
                _section(
                    "scope_and_objectives",
                    "Scope and Objectives",
                    "Describe what is tested, what is excluded and test objectives.",
                    ["Test scope", "Objectives and exclusions"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "test_strategy",
                    "Test Strategy",
                    "Describe test levels, types, approaches and tooling.",
                    ["Test levels and types", "Approach and tooling"],
                    ["narrative", "table"],
                ),
                _section(
                    "test_environments",
                    "Test Environments",
                    "List environments, configurations, data and access needs.",
                    ["Environments", "Test data and configuration"],
                    ["table"],
                ),
                _section(
                    "test_cases_and_coverage",
                    "Test Cases and Coverage",
                    "Define test scenarios/cases and requirement coverage.",
                    ["Test cases or scenarios", "Coverage mapping"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "entry_and_exit_criteria",
                    "Entry and Exit Criteria",
                    "Define readiness, suspension and completion criteria.",
                    ["Entry criteria", "Exit criteria"],
                    ["bulleted_list"],
                ),
                _section(
                    "defect_management",
                    "Defect Management",
                    "Describe defect lifecycle, severity, triage and reporting.",
                    ["Defect workflow", "Severity and reporting"],
                    ["procedural_steps", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "automation_plan",
                    "Automation Plan",
                    "Optional test automation scope and approach.",
                    ["Automation candidates", "Automation tooling"],
                    ["bulleted_list"],
                ),
                _section(
                    "schedule",
                    "Schedule",
                    "Optional test schedule and resources.",
                    ["Test milestones"],
                    ["timeline"],
                ),
            ],
            validation_requirements=[
                "Include scope, strategy, environments, cases and entry/exit criteria.",
                "Test cases must trace to requirements or source evidence.",
                "Defect severity and exit criteria must not be silently invented.",
            ],
            suggested_diagrams=[
                _diagram(
                    "flowchart",
                    "Test Execution Flow",
                    "test_strategy",
                    ["Test preparation", "Execution", "Defect triage", "Exit decision"],
                    "Shows the test lifecycle and decision points.",
                )
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="technical_research_report",
            display_name="Technical Research Report",
            description=(
                "Presents research questions, methodology, findings, analysis, "
                "recommendations and references."
            ),
            intended_audience="Technical decision-makers, architects and research consumers",
            required_sections=[
                _section(
                    "executive_summary",
                    "Executive Summary",
                    "Summarize the research purpose, key findings and recommendations.",
                    ["Purpose and key findings", "Recommendations"],
                    ["narrative"],
                ),
                _section(
                    "research_questions",
                    "Research Questions",
                    "State the questions and scope of the research.",
                    ["Research questions", "Scope and constraints"],
                    ["bulleted_list", "narrative"],
                ),
                _section(
                    "methodology",
                    "Methodology",
                    "Describe sources, evaluation criteria and analysis method.",
                    ["Source selection", "Evaluation criteria and method"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "findings",
                    "Findings",
                    "Present evidence-backed findings with source references.",
                    ["Findings", "Supporting evidence"],
                    ["narrative", "table"],
                ),
                _section(
                    "analysis_and_discussion",
                    "Analysis and Discussion",
                    "Interpret findings, compare options and discuss limitations.",
                    ["Analysis", "Limitations and tradeoffs"],
                    ["narrative"],
                ),
                _section(
                    "recommendations",
                    "Recommendations",
                    "Provide actionable recommendations and next steps.",
                    ["Recommendations", "Next steps"],
                    ["bulleted_list"],
                ),
                _section(
                    "references",
                    "References",
                    "List cited sources and evidence identifiers.",
                    ["Referenced sources"],
                    ["reference_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "limitations",
                    "Limitations",
                    "Optional detailed limitations and validity threats.",
                    ["Limitations"],
                    ["narrative"],
                ),
                _section(
                    "appendices",
                    "Appendices",
                    "Optional supporting material.",
                    ["Supporting detail"],
                    ["narrative", "table"],
                ),
            ],
            validation_requirements=[
                "Ground findings in selected sources or explicitly labelled assumptions.",
                "Include methodology, findings, analysis, recommendations and references.",
                "Do not present external research as performed when external research is disabled.",
            ],
            suggested_diagrams=[
                _diagram(
                    "data_flow",
                    "Research Evidence Flow",
                    "methodology",
                    ["Sources", "Evaluation", "Findings"],
                    "Illustrates how evidence moves from sources to findings.",
                )
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="troubleshooting_guide",
            display_name="Troubleshooting Guide",
            description=(
                "Helps operators detect symptoms, diagnose causes, resolve incidents and "
                "escalate or prevent recurrence."
            ),
            intended_audience="Support engineers, operators and on-call staff",
            required_sections=[
                _section(
                    "overview",
                    "Overview",
                    "Describe the system or feature covered and how to use the guide.",
                    ["Scope", "How to use this guide"],
                    ["narrative"],
                ),
                _section(
                    "symptoms_and_detection",
                    "Symptoms and Detection",
                    "List observable symptoms, alerts and detection signals.",
                    ["Symptoms", "Alerts and signals"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "diagnostic_steps",
                    "Diagnostic Steps",
                    "Provide ordered diagnostics with expected observations.",
                    ["Diagnostic steps", "Expected outcomes"],
                    ["procedural_steps", "table"],
                ),
                _section(
                    "root_causes_and_resolutions",
                    "Root Causes and Resolutions",
                    "Map likely root causes to resolutions and verification.",
                    ["Root causes", "Resolution and verification"],
                    ["table", "narrative"],
                ),
                _section(
                    "escalation",
                    "Escalation",
                    "Describe escalation triggers, contacts/roles and evidence to gather.",
                    ["Escalation criteria", "Required evidence"],
                    ["procedural_steps"],
                ),
                _section(
                    "prevention",
                    "Prevention",
                    "Describe preventive measures and follow-up actions.",
                    ["Preventive measures", "Follow-up actions"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "known_issues",
                    "Known Issues",
                    "Optional known issues and workarounds.",
                    ["Known issues", "Workarounds"],
                    ["table"],
                ),
                _section(
                    "command_reference",
                    "Command Reference",
                    "Optional diagnostic commands and expected output.",
                    ["Commands"],
                    ["code_reference"],
                ),
            ],
            validation_requirements=[
                "Include symptoms, diagnostic steps, root causes and escalation.",
                "Commands and thresholds must come from sources or be marked as proposals.",
                "Resolution steps must include verification.",
            ],
            suggested_diagrams=[
                _diagram(
                    "flowchart",
                    "Diagnostic Decision Flow",
                    "diagnostic_steps",
                    ["Symptom", "Check", "Decision", "Resolution or escalation"],
                    "Guides responders through the diagnostic path.",
                ),
                _diagram(
                    "sequence",
                    "Incident Escalation Sequence",
                    "escalation",
                    ["Responder", "On-call", "Service owner"],
                    "Clarifies handoffs during escalation.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="deployment_runbook",
            display_name="Deployment Runbook",
            description=(
                "Provides repeatable prerequisites, environment configuration, deployment "
                "steps, verification, rollback and monitoring guidance."
            ),
            intended_audience="Release engineers, SREs, DevOps and operations teams",
            required_sections=[
                _section(
                    "overview_and_prerequisites",
                    "Overview and Prerequisites",
                    "Describe the deployment scope, roles, access and prerequisites.",
                    ["Deployment scope", "Prerequisites and access"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "environment_configuration",
                    "Environment Configuration",
                    "Document environments, configuration values and secrets handling.",
                    ["Environments", "Configuration and secrets"],
                    ["table", "narrative"],
                ),
                _section(
                    "deployment_steps",
                    "Deployment Steps",
                    "Provide ordered, verifiable deployment procedures.",
                    ["Ordered deployment steps", "Expected outcomes"],
                    ["procedural_steps", "code_reference"],
                ),
                _section(
                    "verification_and_smoke_tests",
                    "Verification and Smoke Tests",
                    "Define post-deployment verification and smoke checks.",
                    ["Verification checks", "Smoke tests"],
                    ["procedural_steps", "table"],
                ),
                _section(
                    "rollback_procedure",
                    "Rollback Procedure",
                    "Describe rollback triggers, steps and verification.",
                    ["Rollback triggers", "Rollback steps and verification"],
                    ["procedural_steps"],
                ),
                _section(
                    "monitoring_and_alerts",
                    "Monitoring and Alerts",
                    "Identify dashboards, metrics, logs and alert thresholds.",
                    ["Monitoring signals", "Alerts and thresholds"],
                    ["table", "bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "post_deployment_tasks",
                    "Post-Deployment Tasks",
                    "Optional cleanup, communication and follow-up tasks.",
                    ["Follow-up tasks"],
                    ["bulleted_list"],
                ),
                _section(
                    "troubleshooting",
                    "Troubleshooting",
                    "Optional common deployment failures and fixes.",
                    ["Common failures", "Fixes"],
                    ["table"],
                ),
            ],
            validation_requirements=[
                "Include deployment steps, verification, rollback and monitoring.",
                "Never include fabricated secrets or credentials; reference "
                "configuration keys only.",
                "Mark missing environment details and owners explicitly.",
            ],
            suggested_diagrams=[
                _diagram(
                    "deployment",
                    "Deployment Topology",
                    "deployment_steps",
                    ["Environments", "Services", "Dependencies"],
                    "Shows deployment units and their runtime relationships.",
                ),
                _diagram(
                    "sequence",
                    "Release Verification Sequence",
                    "verification_and_smoke_tests",
                    ["Release operator", "CI/CD", "Services", "Checks"],
                    "Shows the verification order after deployment.",
                ),
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="learning_notes",
            display_name="Learning Notes",
            description=(
                "Organizes concepts, definitions, worked examples, key takeaways and "
                "practice questions for effective study and revision."
            ),
            intended_audience="Students, learners and educators",
            required_sections=[
                _section(
                    "overview",
                    "Overview",
                    "Introduce the topic, learning goals and scope.",
                    ["Topic summary", "Learning objectives"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "core_concepts",
                    "Core Concepts",
                    "Explain the main ideas in a clear, structured progression.",
                    ["Main concepts", "Explanations"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "important_definitions",
                    "Important Definitions",
                    "Define key terms and terminology referenced in the sources.",
                    ["Key terms and definitions"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "examples",
                    "Examples",
                    "Provide concrete examples illustrating the concepts.",
                    ["Worked or practical examples"],
                    ["narrative", "example"],
                ),
                _section(
                    "key_takeaways",
                    "Key Takeaways",
                    "Summarize the essential points to remember.",
                    ["Summary points"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "practice_questions",
                    "Practice Questions",
                    "Optional review questions and exercises for self-check.",
                    ["Review questions"],
                    ["numbered_list"],
                ),
                _section(
                    "references",
                    "References",
                    "Optional source references and timestamps.",
                    ["Referenced sources"],
                    ["reference_list"],
                ),
            ],
            validation_requirements=[
                "Ground definitions and factual claims in provided sources.",
                "Clearly separate AI-generated examples or practice questions from source facts.",
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="executive_report",
            display_name="Executive Report",
            description=(
                "Delivers a concise, decision-oriented briefing summarizing key metrics, "
                "risks, recommendations and next steps."
            ),
            intended_audience="Executives, managers and leadership stakeholders",
            required_sections=[
                _section(
                    "executive_summary",
                    "Executive Summary",
                    "Summarize the situation, headline findings and recommended decision.",
                    ["Headline summary", "Key decision or takeaway"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "key_metrics_and_findings",
                    "Key Metrics and Findings",
                    "Present core figures, status highlights and evidence-backed findings.",
                    ["Metrics or findings", "Supporting evidence"],
                    ["table", "narrative"],
                ),
                _section(
                    "risks_and_blockers",
                    "Risks and Blockers",
                    "Highlight material risks, constraints and unresolved issues.",
                    ["Key risks", "Impact and blockers"],
                    ["bulleted_list", "table"],
                ),
                _section(
                    "recommendations",
                    "Recommendations and Next Steps",
                    "Provide prioritized recommendations and actionable next steps.",
                    ["Recommended actions", "Priorities"],
                    ["numbered_list", "table"],
                ),
            ],
            optional_sections=[
                _section(
                    "financial_summary",
                    "Financial Summary",
                    "Optional budget, cost or resource comparison.",
                    ["Budget vs. actual figures"],
                    ["table"],
                ),
                _section(
                    "open_questions",
                    "Open Questions",
                    "Optional decisions or data points requiring leadership input.",
                    ["Unresolved questions"],
                    ["bulleted_list"],
                ),
            ],
            validation_requirements=[
                "Match numeric metrics strictly to supplied sources.",
                "Flag missing targets, budgets or owners explicitly instead of inventing them.",
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="standard_operating_procedure",
            display_name="Standard Operating Procedure",
            description=(
                "Documents a repeatable operational workflow with purpose, roles, "
                "prerequisites, step-by-step instructions and verification checks."
            ),
            intended_audience="Operations staff, team members and process owners",
            required_sections=[
                _section(
                    "purpose_and_scope",
                    "Purpose and Scope",
                    "State what the procedure covers and when it applies.",
                    ["Procedure purpose", "Scope and applicability"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "roles_and_prerequisites",
                    "Roles and Prerequisites",
                    "Identify responsible roles, required access and starting conditions.",
                    ["Roles and responsibilities", "Prerequisites"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "procedure_steps",
                    "Step-by-Step Procedure",
                    "Provide ordered, actionable steps to execute the workflow.",
                    ["Ordered steps", "Expected outcomes"],
                    ["procedural_steps"],
                ),
                _section(
                    "verification_checklist",
                    "Verification Checklist",
                    "Provide checks to confirm the procedure completed correctly.",
                    ["Completion checks"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "faqs",
                    "FAQs and Exceptions",
                    "Optional common questions, edge cases and troubleshooting notes.",
                    ["Common questions"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "references",
                    "References",
                    "Optional supporting documents and policies.",
                    ["Referenced sources"],
                    ["reference_list"],
                ),
            ],
            validation_requirements=[
                "Include ordered procedure steps and verification checks.",
                "Mark unspecified owners, SLAs or policies as missing rather than inventing them.",
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="comparison_report",
            display_name="Comparison Report",
            description=(
                "Evaluates two or more options side by side against defined criteria, "
                "tradeoffs, costs and evidence-backed recommendations."
            ),
            intended_audience="Decision-makers, analysts, consultants and project teams",
            required_sections=[
                _section(
                    "overview",
                    "Overview",
                    "Introduce the options being compared and decision context.",
                    ["Options under review", "Decision context"],
                    ["narrative"],
                ),
                _section(
                    "evaluation_criteria",
                    "Evaluation Criteria",
                    "Define the criteria used to compare options consistently.",
                    ["Criteria list", "Weight or rationale if supplied"],
                    ["bulleted_list", "table"],
                ),
                _section(
                    "comparison_matrix",
                    "Side-by-Side Comparison",
                    "Compare options across each criterion using evidence from sources.",
                    ["Comparison table", "Key differences"],
                    ["table", "narrative"],
                ),
                _section(
                    "pros_and_cons",
                    "Tradeoffs, Pros and Cons",
                    "Summarize strengths, weaknesses and constraints of each option.",
                    ["Strengths and weaknesses"],
                    ["bulleted_list", "table"],
                ),
                _section(
                    "recommendation",
                    "Recommendation",
                    "Provide a balanced recommendation grounded in the comparison.",
                    ["Recommended option", "Rationale and caveats"],
                    ["narrative", "bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "cost_analysis",
                    "Cost Analysis",
                    "Optional pricing or resource comparison.",
                    ["Cost breakdown"],
                    ["table"],
                ),
                _section(
                    "data_gaps",
                    "Data Gaps and Risks",
                    "Optional missing vendor or source details.",
                    ["Missing information"],
                    ["bulleted_list"],
                ),
            ],
            validation_requirements=[
                (
                    "Keep comparisons grounded in source evidence and mark unavailable "
                    "data explicitly."
                ),
                "Present tradeoffs fairly without fabricating prices or benchmarks.",
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="meeting_summary",
            display_name="Meeting Summary",
            description=(
                "Converts meeting notes or transcripts into concise summaries, decisions "
                "made, action items and open questions."
            ),
            intended_audience="Meeting participants, managers and project stakeholders",
            required_sections=[
                _section(
                    "summary",
                    "Summary",
                    "Capture the purpose and main topics covered in the meeting.",
                    ["Meeting overview", "Key discussion points"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "decisions_made",
                    "Decisions Made",
                    "Record finalized decisions clearly separated from open discussion.",
                    ["Confirmed decisions"],
                    ["bulleted_list"],
                ),
                _section(
                    "action_items",
                    "Action Items",
                    "List concrete follow-up tasks with owners and due dates when stated.",
                    ["Tasks", "Owners and deadlines if supplied"],
                    ["table", "bulleted_list"],
                ),
                _section(
                    "open_questions",
                    "Open Questions and Unresolved Items",
                    "Track undecided topics, blockers and follow-up questions.",
                    ["Unresolved items"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "next_steps",
                    "Next Steps",
                    "Optional schedule or follow-up meeting plan.",
                    ["Next meeting or milestones"],
                    ["bulleted_list"],
                ),
            ],
            validation_requirements=[
                "Do not present open discussion as finalized decisions.",
                "Never invent action owners or deadlines absent from the notes.",
            ],
        )
    )

    registry.register(
        DocumentTypeSpec(
            identifier="custom_document",
            display_name="Custom Document",
            description=(
                "Domain-neutral template for user-defined chapters, custom structures "
                "and tailored deliverables."
            ),
            intended_audience="General audience specified by the user",
            required_sections=[
                _section(
                    "overview",
                    "Overview",
                    "Introduce the document purpose, scope and context.",
                    ["Purpose and scope"],
                    ["narrative"],
                ),
                _section(
                    "main_content",
                    "Main Content",
                    "Core body content organized according to user instructions.",
                    ["Requested topics and evidence"],
                    ["narrative", "bulleted_list"],
                ),
                _section(
                    "summary_and_next_steps",
                    "Summary and Next Steps",
                    "Conclude with key points, takeaways or follow-up actions.",
                    ["Key takeaways"],
                    ["bulleted_list"],
                ),
            ],
            optional_sections=[
                _section(
                    "references",
                    "References",
                    "Optional source references and citations.",
                    ["Referenced sources"],
                    ["reference_list"],
                ),
                _section(
                    "appendix",
                    "Appendix",
                    "Optional supporting details or supplementary tables.",
                    ["Supporting material"],
                    ["table", "narrative"],
                ),
            ],
            validation_requirements=[
                "Preserve user-defined section structure and source grounding.",
                "Report missing information and assumptions explicitly.",
            ],
        )
    )

    return registry


DOCUMENT_TYPE_REGISTRY = build_default_registry()


def get_document_type_registry() -> DocumentTypeRegistry:
    return DOCUMENT_TYPE_REGISTRY
