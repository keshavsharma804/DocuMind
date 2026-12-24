import pytest
from app.planning.classify import (
    classify_request,
    detect_requested_diagrams,
    requires_source_material,
)
from app.planning.errors import PlanningError
from app.planning.registry import (
    DocumentTypeRegistry,
    DocumentTypeSpec,
    SectionSpec,
    get_document_type_registry,
)

EXPECTED_DOCUMENT_TYPES = {
    "product_requirements_document",
    "software_architecture_document",
    "technical_design_document",
    "api_documentation",
    "database_design_document",
    "implementation_plan",
    "test_plan",
    "technical_research_report",
    "troubleshooting_guide",
    "deployment_runbook",
    "learning_notes",
    "executive_report",
    "standard_operating_procedure",
    "comparison_report",
    "meeting_summary",
    "custom_document",
}


def test_default_registry_contains_all_sixteen_required_document_types():
    registry = get_document_type_registry()
    specs = registry.list()
    assert {spec.identifier for spec in specs} == EXPECTED_DOCUMENT_TYPES
    assert len(specs) == 16
    for spec in specs:
        assert spec.display_name
        assert spec.description
        assert spec.intended_audience
        assert spec.required_sections
        assert spec.validation_requirements
        section_ids = [
            section.section_id
            for section in spec.required_sections + spec.optional_sections
        ]
        assert len(section_ids) == len(set(section_ids))
        for section in spec.required_sections + spec.optional_sections:
            assert section.title
            assert section.description
            assert section.required_content
            assert section.expected_content_types
        for diagram in spec.suggested_diagrams:
            assert diagram.section_id in section_ids
            assert diagram.concepts
            assert diagram.rationale


def test_registry_is_extensible_and_rejects_duplicates_and_unknown_types():
    registry = DocumentTypeRegistry()
    spec = DocumentTypeSpec(
        identifier="security_threat_model",
        display_name="Security Threat Model",
        description="Threat model document.",
        intended_audience="Security engineers",
        required_sections=[
            SectionSpec(
                section_id="system_overview",
                title="System Overview",
                description="Describe the system.",
                required_content=["Context"],
                expected_content_types=["narrative"],
            )
        ],
        validation_requirements=["Cover trust boundaries."],
    )
    registry.register(spec)
    assert registry.has("security_threat_model")
    assert registry.get("security_threat_model") == spec
    with pytest.raises(ValueError, match="already registered"):
        registry.register(spec)
    with pytest.raises(PlanningError) as exc_info:
        registry.get("missing_type")
    assert exc_info.value.code == "unknown_document_type"
    assert exc_info.value.status_code == 422


@pytest.mark.parametrize(
    ("request_text", "overrides", "expected_task", "expected_doc"),
    [
        (
            "Create a PRD for a mobile expense tracking app for small businesses.",
            {},
            "generate_from_prompt",
            "product_requirements_document",
        ),
        (
            "Create a software architecture document from these PDFs.",
            {},
            "generate_from_sources",
            "software_architecture_document",
        ),
        (
            (
                "Create technical documentation from the uploaded GitHub repository "
                "description and OpenAPI specification."
            ),
            {},
            "technical_documentation",
            "api_documentation",
        ),
        (
            "Transform the existing design document into a technical design document.",
            {},
            "transform_source",
            "technical_design_document",
        ),
        (
            "Summarize the attached PDF into a summary document.",
            {},
            "summarize_source",
            "technical_design_document",
        ),
        (
            "Combine these sources into a technical research report on ingestion.",
            {},
            "combine_sources",
            "technical_research_report",
        ),
        (
            "Create a technical research report on vector search.",
            {},
            "research_report",
            "technical_research_report",
        ),
        (
            "Create a checklist and template pack for the migration rollout.",
            {},
            "create_structured_deliverables",
            "implementation_plan",
        ),
        (
            "Create an API documentation site for the billing service.",
            {},
            "technical_documentation",
            "api_documentation",
        ),
        (
            "Create a deployment runbook for the release process.",
            {},
            "generate_from_prompt",
            "deployment_runbook",
        ),
        (
            "Create a troubleshooting guide for ingestion failures.",
            {},
            "generate_from_prompt",
            "troubleshooting_guide",
        ),
        (
            "Create a test plan for the planning API.",
            {},
            "generate_from_prompt",
            "test_plan",
        ),
        (
            "Create a database design document for billing.",
            {},
            "generate_from_prompt",
            "database_design_document",
        ),
        (
            "Create a PRD for billing.",
            {
                "task_type": "research_report",
                "document_type": "technical_research_report",
            },
            "research_report",
            "technical_research_report",
        ),
    ],
)
def test_deterministic_request_classification(
    request_text, overrides, expected_task, expected_doc
):
    decision = classify_request(request_text, **overrides)
    assert decision.task_type == expected_task
    assert decision.document_type == expected_doc
    assert decision.task_reason
    assert decision.document_type_reason
    assert decision.ambiguous is False


def test_unknown_document_type_override_is_rejected():
    with pytest.raises(PlanningError) as exc_info:
        classify_request("Create a document.", document_type="made_up_type")
    assert exc_info.value.code == "unknown_document_type"


def test_unsupported_request_is_rejected():
    with pytest.raises(PlanningError) as exc_info:
        classify_request("Write a poem about clouds.")
    assert exc_info.value.code == "unsupported_request"
    assert exc_info.value.status_code == 422


def test_ambiguous_request_sets_clarification_question():
    decision = classify_request("Create a document about our platform.")
    assert decision.ambiguous is True
    assert decision.clarification_questions
    assert "document type" in decision.clarification_questions[0].lower()


def test_multiple_document_type_mentions_are_ambiguous():
    decision = classify_request(
        "Create a PRD and API documentation for the billing service."
    )
    assert decision.ambiguous is True
    assert decision.clarification_questions
    assert "PRD" in decision.clarification_questions[0] or (
        "Product Requirements" in decision.clarification_questions[0]
    )


def test_requested_diagram_detection_supports_all_diagram_types():
    text = (
        "Include an architecture diagram, flowchart, sequence diagram, ER diagram, "
        "class diagram, data flow diagram and deployment diagram."
    )
    detected = detect_requested_diagrams(text)
    assert set(detected) == {
        "architecture",
        "flowchart",
        "sequence",
        "er",
        "class",
        "data_flow",
        "deployment",
    }
    assert detect_requested_diagrams(
        "Include architecture diagrams and flowcharts."
    ) == [
        "architecture",
        "flowchart",
    ]
    assert detect_requested_diagrams("No visuals required.") == []


def test_source_material_requirement_detection():
    assert (
        requires_source_material("Transform this document.", "transform_source") is True
    )
    assert (
        requires_source_material("Summarize the attached PDF.", "transform_source")
        is True
    )
    assert requires_source_material("Create a PRD.", "generate_from_prompt") is False
