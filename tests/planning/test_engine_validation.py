import copy
from uuid import UUID, uuid4

import pytest
from app.planning.engine import (
    PlanningLimits,
    apply_config_update,
    apply_sections_update,
    build_plan,
    initial_status,
)
from app.planning.errors import PlanningError
from app.planning.providers import (
    HeuristicProvider,
    PlanningProvider,
    ProviderError,
    ProviderPlanDraft,
    StructuredRequest,
    StructuredResponse,
)
from app.planning.registry import get_document_type_registry
from app.planning.schemas import (
    DiagramSuggestion,
    PlanConfigUpdate,
    PlanCreateRequest,
    PlanSection,
    PlanSectionsUpdate,
    SourceReference,
)
from app.planning.sources import BlockSnapshot
from app.planning.validation import validate_plan
from pydantic import ValidationError


async def _build(
    request_text: str,
    *,
    snapshots=(),
    selection_mode: str = "none",
    limits: PlanningLimits | None = None,
    provider: PlanningProvider | None = None,
    **request_fields,
):
    request = PlanCreateRequest(request_text=request_text, **request_fields)
    return await build_plan(
        request,
        provider=provider or HeuristicProvider(),
        source_snapshots=list(snapshots),
        selection_mode=selection_mode,  # type: ignore[arg-type]
        limits=limits,
    )


class CapturingProvider(PlanningProvider):
    provider_name = "capturing"
    model = "capturing-v1"

    def __init__(self) -> None:
        self.payload: dict | None = None

    async def complete(self, request: StructuredRequest) -> StructuredResponse:
        self.payload = request.payload
        return StructuredResponse(
            data=ProviderPlanDraft.model_validate(request.payload["heuristic_draft"]),
            provider=self.provider_name,
            model=self.model,
            attempts=1,
        )


class MutatingProvider(PlanningProvider):
    provider_name = "fake"
    model = "fake-v1"

    def __init__(self, mutate) -> None:
        self.mutate = mutate

    async def complete(self, request: StructuredRequest) -> StructuredResponse:
        draft = copy.deepcopy(request.payload["heuristic_draft"])
        self.mutate(draft)
        return StructuredResponse(
            data=ProviderPlanDraft.model_validate(draft),
            provider=self.provider_name,
            model=self.model,
            attempts=2,
        )


async def test_prd_from_prompt_plan_structure_and_defaults():
    result = await _build(
        "Create a PRD for a mobile expense tracking app for small businesses."
    )
    content = result.content
    spec = get_document_type_registry().get("product_requirements_document")
    assert result.status == "draft"
    assert result.provider == "heuristic"
    assert result.model == "deterministic-v1"
    assert result.attempts == 1
    assert content.task_type == "generate_from_prompt"
    assert content.document_type == "product_requirements_document"
    assert content.title.startswith("Product Requirements Document:")
    assert content.target_audience == spec.intended_audience
    assert content.configuration.audience == spec.intended_audience
    assert content.detail_level == "standard"
    assert content.configuration.detail_level == "standard"
    assert content.expected_output_format == "markdown"
    assert content.configuration.output_format == "markdown"
    assert content.configuration.external_research_enabled is False
    assert content.configuration.source_grounding_required is True
    assert content.configuration.citation_required is False
    assert [section.section_id for section in content.sections] == (
        spec.required_section_ids()
    )
    assert all(section.required for section in content.sections)
    assert content.suggested_diagrams
    assert all(
        diagram.origin == "auto_suggested" for diagram in content.suggested_diagrams
    )
    assert all(
        diagram.section_id in {section.section_id for section in content.sections}
        for diagram in content.suggested_diagrams
    )
    assumption_statements = [item.statement for item in content.assumptions]
    assert all(item.origin == "configuration_default" for item in content.assumptions)
    assert any("Target audience defaulted" in item for item in assumption_statements)
    assert any("Detail level defaulted" in item for item in assumption_statements)
    assert any("Tone defaulted" in item for item in assumption_statements)
    assert any("Language defaulted" in item for item in assumption_statements)
    assert content.information_provenance.user_supplied
    assert content.information_provenance.source_supported == []
    assert content.validation_rules
    assert content.classification.task_reason
    assert content.classification.document_type_reason
    assert not content.classification.ambiguous
    missing_ids = {item.item_id for item in content.missing_information}
    assert "missing_success_metrics" in missing_ids
    assert "missing_objectives" in missing_ids
    assert "missing_optional_sources" in missing_ids
    assert all(not item.blocking for item in content.missing_information)

    validation = validate_plan(uuid4(), content)
    assert validation.valid is True
    assert validation.errors == []
    assert validation.warnings


async def test_request_configuration_is_honored_and_marks_user_requested_diagrams():
    result = await _build(
        (
            "Create a product requirements document for a payments dashboard and "
            "include an architecture diagram and a sequence diagram."
        ),
        audience="Executive stakeholders",
        detail_level="detailed",
        tone="concise",
        language="en-US",
        output_format="html",
        citation_required=True,
        diagram_preference="requested",
        source_grounding_required=False,
    )
    content = result.content
    config = content.configuration
    assert config.audience == "Executive stakeholders"
    assert config.detail_level == "detailed"
    assert config.tone == "concise"
    assert config.language == "en-US"
    assert config.output_format == "html"
    assert config.citation_required is True
    assert config.diagram_preference == "requested"
    assert config.source_grounding_required is False
    assert config.requested_diagram_types == ["architecture", "sequence"]
    assert content.target_audience == "Executive stakeholders"
    assert content.detail_level == "detailed"
    assert content.expected_output_format == "html"
    assert content.assumptions == []
    assert {diagram.diagram_type for diagram in content.suggested_diagrams} == {
        "architecture",
        "sequence",
    }
    assert all(
        diagram.origin == "user_requested" for diagram in content.suggested_diagrams
    )
    assert all(
        diagram.rationale == "Explicitly requested by the user."
        for diagram in content.suggested_diagrams
    )
    section_ids = {section.section_id for section in content.sections}
    assert all(
        diagram.section_id in section_ids for diagram in content.suggested_diagrams
    )
    provenance_text = " ".join(
        item.statement for item in content.information_provenance.user_supplied
    )
    assert "Audience: Executive stakeholders" in provenance_text
    assert "Output format: html" in provenance_text
    assert validate_plan(uuid4(), content).valid is True


async def test_diagram_preferences_none_and_requested_without_explicit_request():
    none_result = await _build(
        "Create a PRD for a billing service.", diagram_preference="none"
    )
    assert none_result.content.suggested_diagrams == []
    validation = validate_plan(uuid4(), none_result.content)
    assert validation.valid is True
    assert not any(
        issue.code == "diagrams_disabled_but_present" for issue in validation.warnings
    )

    requested_only = await _build(
        "Create a PRD for a billing service.", diagram_preference="requested"
    )
    assert requested_only.content.suggested_diagrams == []

    explicit_none = await _build(
        "Create a PRD for a billing service and include a class diagram.",
        diagram_preference="none",
    )
    assert explicit_none.content.suggested_diagrams == []


async def test_external_research_flag_is_recorded_but_not_executed():
    default_result = await _build("Create a PRD for a billing service.")
    assert default_result.content.configuration.external_research_enabled is False
    assert not any(
        item.item_id == "missing_external_research_not_performed"
        for item in default_result.content.missing_information
    )

    enabled = await _build(
        "Create a PRD for a billing service.", external_research_enabled=True
    )
    assert enabled.content.configuration.external_research_enabled is True
    missing = {item.item_id: item for item in enabled.content.missing_information}
    assert "missing_external_research_not_performed" in missing
    assert missing["missing_external_research_not_performed"].category == "research"
    assert missing["missing_external_research_not_performed"].blocking is False
    validation = validate_plan(uuid4(), enabled.content)
    assert validation.valid is True
    assert any(
        issue.code == "external_research_not_implemented"
        for issue in validation.warnings
    )


async def test_source_plan_selects_bounded_relevant_context_and_preserves_ids(
    make_source,
):
    billing = make_source(
        "Billing data model design",
        [
            BlockSnapshot(
                block_id=UUID(int=111),
                block_type="paragraph",
                content="Billing data model defines invoice and payment records.",
                order_index=0,
            ),
            BlockSnapshot(
                block_id=UUID(int=112),
                block_type="paragraph",
                content="Interface contract exposes billing API endpoints.",
                order_index=1,
            ),
            BlockSnapshot(
                block_id=UUID(int=113),
                block_type="paragraph",
                content="Unrelated footnote about office snacks.",
                order_index=2,
            ),
        ],
        source_id=UUID(int=11),
    )
    unrelated = make_source(
        "Employee handbook",
        [
            BlockSnapshot(
                block_id=UUID(int=211),
                block_type="paragraph",
                content="Holiday policy and leave requests.",
                order_index=0,
            )
        ],
        source_id=UUID(int=21),
    )
    result = await _build(
        "Create a technical design document from these sources about billing data model.",
        snapshots=[billing, unrelated],
        selection_mode="auto",
        limits=PlanningLimits(
            max_sources=1,
            max_blocks_per_source=1,
            max_block_chars=200,
            max_context_chars=500,
        ),
    )
    content = result.content
    assert content.task_type == "generate_from_sources"
    assert content.document_type == "technical_design_document"
    # The billing source is more relevant and must win the deterministic ranking.
    assert [
        summary.source_id for summary in content.source_analysis.selected_sources
    ] == [UUID(int=11)]
    assert content.source_analysis.excluded_source_ids == [UUID(int=21)]
    selected = content.source_analysis.selected_sources[0]
    assert selected.total_blocks == 3
    assert len(selected.relevant_sections) == 1
    assert selected.relevant_sections[0].block_id in {
        UUID(int=111),
        UUID(int=112),
        UUID(int=113),
    }
    assert content.source_analysis.context_truncated is True
    assert content.information_provenance.source_supported
    for fact in content.information_provenance.source_supported:
        assert fact.source_id == UUID(int=11)
        assert fact.block_id in {UUID(int=111), UUID(int=112), UUID(int=113)}
    allowed_blocks = {UUID(int=111), UUID(int=112), UUID(int=113)}
    for section in content.sections:
        assert section.source_references
        for ref in section.source_references:
            assert ref.source_id == UUID(int=11)
            assert ref.block_id in allowed_blocks
    validation = validate_plan(uuid4(), content)
    assert validation.valid is True, validation.errors


async def test_source_oriented_request_without_sources_requires_clarification():
    result = await _build(
        "Summarize the attached PDF documents into a technical design document."
    )
    content = result.content
    assert content.task_type == "summarize_source"
    assert result.status == "needs_clarification"
    missing = {item.item_id: item for item in content.missing_information}
    assert "missing_source_material" in missing
    assert missing["missing_source_material"].category == "source"
    assert missing["missing_source_material"].blocking is True
    assert missing["missing_source_material"].clarification_question
    assert any(
        "attach or select at least one" in question.lower()
        for question in content.clarification_questions
    )
    assert initial_status(content) == "needs_clarification"
    validation = validate_plan(uuid4(), content)
    assert validation.valid is False
    assert any(issue.code == "source_material_required" for issue in validation.errors)


async def test_ambiguous_request_needs_clarification_and_is_resolved_by_doc_type_update():
    result = await _build("Create a document about our platform.")
    content = result.content
    assert content.classification.ambiguous is True
    assert result.status == "needs_clarification"
    assert content.clarification_questions
    assert any(
        "document type" in question.lower()
        for question in content.clarification_questions
    )

    updated = apply_config_update(
        content, PlanConfigUpdate(document_type="technical_design_document")
    )
    assert updated.document_type == "technical_design_document"
    assert updated.classification.ambiguous is False
    assert not any(
        "document type" in question.lower()
        for question in updated.clarification_questions
    )
    assert initial_status(updated) == "draft"
    assert validate_plan(uuid4(), updated).valid is True


async def test_unsupported_request_raises_classified_error():
    with pytest.raises(PlanningError) as exc_info:
        await _build("Write a poem about clouds.")
    assert exc_info.value.code == "unsupported_request"
    assert exc_info.value.status_code == 422


async def test_provider_refinement_is_merged_and_untrusted_data_is_filtered(
    make_source,
):
    source = make_source(
        "Billing design",
        [
            BlockSnapshot(
                block_id=UUID(int=311),
                block_type="paragraph",
                content="Billing context, data model, interface and validation testing plan.",
                order_index=0,
            )
        ],
        source_id=UUID(int=31),
    )
    fake_source_id = uuid4()
    fake_block_id = uuid4()

    def mutate(draft: dict) -> None:
        draft["title"] = "Provider Refined Title"
        draft["sections"] = draft["sections"][1:]
        draft["sections"][0]["source_references"] = [
            {
                "source_id": str(fake_source_id),
                "block_id": str(fake_block_id),
                "locator": "Fabricated reference",
            }
        ]
        draft["sections"].append(
            {
                "section_id": "cost_analysis",
                "title": "Cost Analysis",
                "description": "Provider supplied optional cost analysis.",
                "required": False,
                "required_content": ["Cost drivers"],
                "expected_content_types": ["bulleted_list"],
                "source_references": [],
            }
        )
        draft["assumptions"] = [
            {
                "statement": "Provider assumes a single region deployment.",
                "rationale": "Provider reasoning.",
            }
        ]
        draft["missing_information"] = [
            {
                "description": "Provider identified missing security review.",
                "impact": "Security sign-off may be delayed.",
                "blocking": False,
                "clarification_question": "Who owns the security review?",
            }
        ]
        draft["suggested_diagrams"] = [
            {
                "diagram_type": "class",
                "title": "Provider Class Diagram",
                "section_id": "missing_section",
                "concepts": ["Billing"],
                "rationale": "Provider suggests a class view.",
            }
        ]

    provider = MutatingProvider(mutate)
    result = await _build(
        "Create a technical design document from these sources about billing.",
        snapshots=[source],
        selection_mode="explicit",
        provider=provider,
    )
    content = result.content
    spec = get_document_type_registry().get("technical_design_document")
    assert content.title == "Provider Refined Title"
    assert result.provider == "fake"
    assert result.model == "fake-v1"
    assert result.attempts == 2
    section_by_id = {section.section_id: section for section in content.sections}
    assert set(spec.required_section_ids()).issubset(section_by_id)
    assert "cost_analysis" in section_by_id
    assert section_by_id["cost_analysis"].required is False
    assert section_by_id["cost_analysis"].section_id not in spec.required_section_ids()
    refs = [ref for section in content.sections for ref in section.source_references]
    assert refs
    assert all(ref.source_id == UUID(int=31) for ref in refs)
    assert all(ref.block_id == UUID(int=311) for ref in refs)
    assert not any(
        ref.source_id == fake_source_id or ref.block_id == fake_block_id for ref in refs
    )
    assert any(
        item.origin == "provider"
        and item.statement == "Provider assumes a single region deployment."
        for item in content.assumptions
    )
    assert any(
        item.description == "Provider identified missing security review."
        for item in content.missing_information
    )
    assert any(
        diagram.diagram_type == "class"
        and diagram.title == "Provider Class Diagram"
        and diagram.section_id in section_by_id
        and diagram.origin == "auto_suggested"
        for diagram in content.suggested_diagrams
    )
    assert validate_plan(uuid4(), content).valid is True


async def test_provider_can_refine_document_type_and_engine_restores_registry_sections():
    def mutate(draft: dict) -> None:
        draft["document_type"] = "api_documentation"
        draft["task_type"] = "research_report"
        draft["sections"] = []

    result = await _build(
        "Create a PRD for a billing service.", provider=MutatingProvider(mutate)
    )
    content = result.content
    spec = get_document_type_registry().get("api_documentation")
    assert content.document_type == "api_documentation"
    assert content.task_type == "research_report"
    assert content.configuration.document_type == "api_documentation"
    assert [section.section_id for section in content.sections] == (
        spec.required_section_ids()
    )
    assert "Refined by fake provider" in content.classification.task_reason
    assert "Refined by fake provider" in content.classification.document_type_reason
    missing_ids = {item.item_id for item in content.missing_information}
    assert "missing_endpoints" in missing_ids
    assert "missing_objectives" not in missing_ids
    validation = validate_plan(uuid4(), content)
    assert validation.valid is True, validation.errors


async def test_provider_conflicting_custom_section_ids_raise_schema_error():
    def mutate(draft: dict) -> None:
        draft["sections"].append(
            {
                "section_id": "scope",
                "title": "Duplicate Scope",
                "description": "Conflicting duplicate section.",
                "required": False,
            }
        )

    with pytest.raises(ProviderError) as exc_info:
        await _build(
            "Create a PRD for a billing service.", provider=MutatingProvider(mutate)
        )
    assert exc_info.value.code == "schema_validation_error"
    assert exc_info.value.status_code == 502


async def test_config_update_rebuilds_sections_assumptions_diagrams_and_missing_info():
    result = await _build("Create a PRD for a mobile expense tracker.")
    content = result.content
    updated = apply_config_update(
        content,
        PlanConfigUpdate(
            audience="Executives",
            detail_level="brief",
            tone="concise",
            language="en-US",
            output_format="html",
            citation_required=True,
            diagram_preference="requested",
            requested_diagram_types=["er"],
            external_research_enabled=True,
        ),
    )
    config = updated.configuration
    assert config.audience == "Executives"
    assert config.detail_level == "brief"
    assert config.tone == "concise"
    assert config.language == "en-US"
    assert config.output_format == "html"
    assert config.citation_required is True
    assert config.diagram_preference == "requested"
    assert config.requested_diagram_types == ["er"]
    assert config.external_research_enabled is True
    assert updated.target_audience == "Executives"
    assert updated.detail_level == "brief"
    assert updated.expected_output_format == "html"
    assert updated.assumptions == []
    assert len(updated.suggested_diagrams) == 1
    assert updated.suggested_diagrams[0].diagram_type == "er"
    assert updated.suggested_diagrams[0].origin == "user_requested"
    assert any(
        item.item_id == "missing_external_research_not_performed"
        for item in updated.missing_information
    )
    validation = validate_plan(uuid4(), updated)
    assert validation.valid is True
    assert any(
        issue.code == "external_research_not_implemented"
        for issue in validation.warnings
    )

    research_off = apply_config_update(
        updated, PlanConfigUpdate(external_research_enabled=False)
    )
    assert not any(
        item.item_id == "missing_external_research_not_performed"
        for item in research_off.missing_information
    )
    assert not any(
        issue.code == "external_research_not_implemented"
        for issue in validate_plan(uuid4(), research_off).warnings
    )

    test_plan = apply_config_update(
        research_off, PlanConfigUpdate(document_type="test_plan")
    )
    test_spec = get_document_type_registry().get("test_plan")
    assert test_plan.document_type == "test_plan"
    assert test_plan.configuration.document_type == "test_plan"
    assert [section.section_id for section in test_plan.sections] == (
        test_spec.required_section_ids()
    )
    assert "changed to test_plan" in test_plan.classification.document_type_reason
    assert {rule.rule_id for rule in test_plan.validation_rules} >= {
        "stable_section_ids",
        "required_sections_present",
        "source_grounding",
    }
    missing_ids = {item.item_id for item in test_plan.missing_information}
    assert "missing_objectives" not in missing_ids
    assert "missing_scope" in missing_ids
    assert "missing_environments" in missing_ids
    assert validate_plan(uuid4(), test_plan).valid is True


async def test_config_update_rejects_null_and_unknown_document_type():
    result = await _build("Create a PRD for a mobile expense tracker.")
    content = result.content
    with pytest.raises(PlanningError) as exc_info:
        apply_config_update(content, PlanConfigUpdate(audience=None))
    assert exc_info.value.code == "invalid_configuration"
    assert exc_info.value.status_code == 422

    with pytest.raises(PlanningError) as exc_info:
        apply_config_update(content, PlanConfigUpdate(document_type="not_registered"))
    assert exc_info.value.code == "unknown_document_type"


async def test_sections_update_edits_preserve_structure_and_enforce_validation():
    result = await _build("Create a PRD for a mobile expense tracker.")
    content = result.content

    sections = [
        section.model_copy(update={"title": f"{section.title} (edited)"})
        for section in content.sections
    ]
    custom = PlanSection(
        section_id="launch_checklist",
        title="Launch Checklist",
        description="Additional launch readiness checklist.",
        required=False,
        required_content=["Checklist items"],
        expected_content_types=["bulleted_list"],
    )
    edited = apply_sections_update(
        content,
        PlanSectionsUpdate(
            sections=[*sections, custom],
            title="Edited Expense Tracker PRD",
            executive_summary="Edited summary for planning.",
        ),
    )
    assert edited.title == "Edited Expense Tracker PRD"
    assert edited.executive_summary == "Edited summary for planning."
    assert [section.section_id for section in edited.sections][-1] == "launch_checklist"
    assert validate_plan(uuid4(), edited).valid is True

    with pytest.raises(ValidationError):
        PlanSectionsUpdate(sections=[content.sections[0], content.sections[0]])

    missing_required = [s for s in content.sections if s.section_id != "scope"]
    broken = apply_sections_update(
        content, PlanSectionsUpdate(sections=missing_required)
    )
    validation = validate_plan(uuid4(), broken)
    assert validation.valid is False
    assert any(issue.code == "missing_required_section" for issue in validation.errors)


async def test_sections_update_invalid_source_references_fail_validation():
    result = await _build("Create a PRD for a mobile expense tracker.")
    content = result.content
    sections = list(content.sections)
    sections[0] = sections[0].model_copy(
        update={
            "source_references": [
                SourceReference(
                    source_id=uuid4(),
                    block_id=uuid4(),
                    locator="Invented reference",
                )
            ]
        }
    )
    updated = apply_sections_update(content, PlanSectionsUpdate(sections=sections))
    validation = validate_plan(uuid4(), updated)
    assert validation.valid is False
    assert any(issue.code == "invalid_source_reference" for issue in validation.errors)


async def test_validation_grounding_diagram_disable_and_conflict_warnings(make_source):
    source = make_source(
        "Billing design",
        [
            BlockSnapshot(
                block_id=UUID(int=411),
                block_type="paragraph",
                content="Billing context, data model, interface and validation testing plan.",
                order_index=0,
            )
        ],
        source_id=UUID(int=41),
    )
    result = await _build(
        "Create a technical design document from these sources about billing.",
        snapshots=[source],
        selection_mode="explicit",
    )
    content = result.content
    assert validate_plan(uuid4(), content).valid is True

    sections = list(content.sections)
    sections[0] = sections[0].model_copy(update={"source_references": []})
    missing_refs = apply_sections_update(content, PlanSectionsUpdate(sections=sections))
    validation = validate_plan(uuid4(), missing_refs)
    assert validation.valid is False
    assert any(
        issue.code == "missing_section_source_references"
        and issue.section_id == content.sections[0].section_id
        for issue in validation.errors
    )

    bad_diagram = DiagramSuggestion(
        diagram_type="architecture",
        title="Broken diagram",
        section_id="unknown_section",
        concepts=["Component"],
        rationale="References a missing section and fake source.",
        required_source_references=[
            SourceReference(source_id=uuid4(), block_id=uuid4())
        ],
        origin="auto_suggested",
    )
    diagram_update = apply_sections_update(
        content,
        PlanSectionsUpdate(sections=content.sections, suggested_diagrams=[bad_diagram]),
    )
    validation = validate_plan(uuid4(), diagram_update)
    codes = {issue.code for issue in validation.errors}
    assert "invalid_diagram_section" in codes
    assert "invalid_diagram_source_reference" in codes

    diagrams_disabled = content.model_copy(
        update={
            "configuration": content.configuration.model_copy(
                update={"diagram_preference": "none"}
            ),
            "suggested_diagrams": content.suggested_diagrams,
        }
    )
    assert any(
        issue.code == "diagrams_disabled_but_present" and issue.severity == "warning"
        for issue in validate_plan(uuid4(), diagrams_disabled).warnings
    )

    conflict_a = make_source(
        "Conflict A",
        [
            BlockSnapshot(
                block_id=UUID(int=511),
                block_type="paragraph",
                content="Service timeout is 5 seconds. The service uses PostgreSQL.",
                order_index=0,
            )
        ],
        source_id=UUID(int=51),
    )
    conflict_b = make_source(
        "Conflict B",
        [
            BlockSnapshot(
                block_id=UUID(int=512),
                block_type="paragraph",
                content="Service timeout is 30 seconds. The service uses MySQL.",
                order_index=0,
            )
        ],
        source_id=UUID(int=52),
    )
    conflict_result = await _build(
        "Combine the attached sources into a technical design document.",
        snapshots=[conflict_a, conflict_b],
        selection_mode="auto",
    )
    assert conflict_result.content.source_analysis.conflicts
    assert any(
        item.category == "conflict"
        for item in conflict_result.content.missing_information
    )
    conflict_validation = validate_plan(uuid4(), conflict_result.content)
    assert conflict_validation.valid is True
    assert any(
        issue.code == "source_conflict" for issue in conflict_validation.warnings
    )
    assert conflict_result.status == "draft"


async def test_provider_payload_is_bounded_for_large_request_and_sources(make_source):
    source = make_source(
        "Billing design",
        [
            BlockSnapshot(
                block_id=UUID(int=600 + index),
                block_type="paragraph",
                content=(
                    "Billing data model and interface contract "
                    + ("x" * 1200)
                    + "SECRET_TAIL_MARKER"
                ),
                order_index=index,
            )
            for index in range(20)
        ],
        source_id=UUID(int=61),
    )
    provider = CapturingProvider()
    result = await _build(
        "Create a technical design document from these sources. " + ("context " * 900),
        snapshots=[source],
        selection_mode="auto",
        limits=PlanningLimits(
            max_sources=1,
            max_blocks_per_source=2,
            max_block_chars=100,
            max_context_chars=150,
        ),
        provider=provider,
    )
    assert provider.payload is not None
    payload = provider.payload
    assert len(payload["request"]["text"]) <= 6000
    assert payload["request"]["text"].endswith("…")
    assert len(payload["source_context"]) == 1
    excerpts = payload["source_context"][0]["excerpts"]
    assert 1 <= len(excerpts) <= 2
    assert all(len(item["excerpt"]) <= 101 for item in excerpts)
    assert sum(len(item["excerpt"]) for item in excerpts) <= 150
    assert "SECRET_TAIL_MARKER" not in str(payload)
    assert result.content.source_analysis.context_truncated is True
    assert UUID(int=600) in {
        fact.block_id for fact in result.content.information_provenance.source_supported
    }


async def test_every_registered_document_type_can_be_planned():
    registry = get_document_type_registry()
    for spec in registry.list():
        result = await _build(
            "Create a document for a billing platform.",
            document_type=spec.identifier,
        )
        section_ids = [section.section_id for section in result.content.sections]
        assert section_ids[: len(spec.required_sections)] == spec.required_section_ids()
        assert validate_plan(uuid4(), result.content).valid is True
