"""Phase 8B tests for DocumentCreationSpec, DetailLevel, ContentRequirement, and 16 presets."""

from __future__ import annotations

import asyncio
from typing import get_args

import pytest
from app.generation.schemas import DocumentMetadata, GenerationEffectiveOptions
from app.planning.engine import apply_config_update, build_plan
from app.planning.providers import HeuristicProvider
from app.planning.registry import get_document_type_registry
from app.planning.schemas import (
    AudiencePreset,
    ContentRequirement,
    DetailLevel,
    DocumentCreationSpec,
    DocumentPlanContent,
    PlanConfigUpdate,
    PlanConfiguration,
    PlanCreateRequest,
    PlanResponse,
    ReadingLevel,
    StructureMode,
    WritingStyle,
)
from pydantic import ValidationError

ALL_12_CONTENT_REQUIREMENTS = [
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

SIX_NEW_PRESETS = {
    "learning_notes",
    "executive_report",
    "standard_operating_procedure",
    "comparison_report",
    "meeting_summary",
    "custom_document",
}


def test_valid_creation_spec_and_deduplication():
    spec = DocumentCreationSpec(
        purpose="Onboard new analysts quickly",
        audience_preset="business_professional",
        content_requirements=["tables", "key_takeaways", "tables"],
        writing_style="instructional",
        reading_level="simple",
        terminology_preferences="Spell out KPI on first use",
        additional_instructions="Keep examples realistic",
        structure_mode="template",
    )
    assert spec.purpose == "Onboard new analysts quickly"
    assert spec.audience_preset == "business_professional"
    assert spec.content_requirements == ["tables", "key_takeaways"]
    assert spec.writing_style == "instructional"
    assert spec.reading_level == "simple"
    assert spec.terminology_preferences == "Spell out KPI on first use"
    assert spec.additional_instructions == "Keep examples realistic"
    assert spec.structure_mode == "template"


def test_creation_spec_defaults_and_optional_fields():
    spec = DocumentCreationSpec()
    assert spec.purpose is None
    assert spec.audience_preset is None
    assert spec.content_requirements == []
    assert spec.writing_style == "professional"
    assert spec.reading_level == "standard"
    assert spec.terminology_preferences is None
    assert spec.additional_instructions is None
    assert spec.structure_mode == "auto"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"audience_preset": "invalid_audience"},
        {"writing_style": "poetic"},
        {"reading_level": "expert_plus"},
        {"structure_mode": "random"},
        {"content_requirements": ["unsupported_block"]},
        {"unknown_field": "nope"},
        {"purpose": ""},
        {"additional_instructions": "x" * 2001},
    ],
)
def test_creation_spec_rejects_invalid_values(kwargs):
    with pytest.raises(ValidationError):
        DocumentCreationSpec(**kwargs)


def test_all_12_content_requirement_flags_accepted():
    assert set(get_args(ContentRequirement)) == set(ALL_12_CONTENT_REQUIREMENTS)
    assert len(get_args(ContentRequirement)) == 12
    spec = DocumentCreationSpec(content_requirements=ALL_12_CONTENT_REQUIREMENTS)
    assert spec.content_requirements == ALL_12_CONTENT_REQUIREMENTS


def test_enum_literal_values_match_phase_8a_design():
    assert set(get_args(DetailLevel)) == {"brief", "standard", "detailed", "comprehensive"}
    assert set(get_args(AudiencePreset)) == {
        "beginner",
        "student",
        "technical_professional",
        "business_professional",
        "executive",
        "researcher",
        "custom",
    }
    assert set(get_args(WritingStyle)) == {
        "formal",
        "professional",
        "conversational",
        "academic",
        "instructional",
    }
    assert set(get_args(ReadingLevel)) == {"simple", "standard", "advanced"}
    assert set(get_args(StructureMode)) == {"auto", "template", "custom"}


def test_comprehensive_detail_level_in_planning_and_generation_schemas():
    req = PlanCreateRequest(
        request_text="Create comprehensive learning notes for a beginner.",
        document_type="learning_notes",
        detail_level="comprehensive",
        creation_spec=DocumentCreationSpec(
            audience_preset="student",
            content_requirements=["important_definitions", "exercises_and_questions"],
        ),
    )
    result = asyncio.run(
        build_plan(
            req,
            provider=HeuristicProvider(),
            source_snapshots=[],
            selection_mode="none",
        )
    )
    assert result.content.detail_level == "comprehensive"
    assert result.content.configuration.detail_level == "comprehensive"
    assert result.content.configuration.creation_spec.audience_preset == "student"

    gen_opts = GenerationEffectiveOptions.from_plan(result.content, allow_explanations=True)
    assert gen_opts.detail_level == "comprehensive"

    from uuid import uuid4

    meta = DocumentMetadata(
        plan_id=uuid4(),
        document_type="learning_notes",
        task_type=result.content.task_type,
        title=result.content.title,
        audience=result.content.target_audience,
        detail_level="comprehensive",
        tone="professional",
        language="en",
    )
    assert meta.detail_level == "comprehensive"


def test_existing_plans_without_creation_spec_still_load():
    legacy_config = PlanConfiguration.model_validate(
        {
            "audience": "Engineers",
            "detail_level": "standard",
            "tone": "professional",
            "language": "en",
            "document_type": "technical_design_document",
            "output_format": "markdown",
            "citation_required": False,
            "diagram_preference": "auto",
            "requested_diagram_types": [],
            "source_grounding_required": True,
            "external_research_enabled": False,
        }
    )
    assert legacy_config.creation_spec == DocumentCreationSpec()

    # Round-trip a legacy DocumentPlanContent missing creation_spec in JSONB.
    req = PlanCreateRequest(
        request_text="Create a technical design document for caching.",
        document_type="technical_design_document",
    )
    built = asyncio.run(
        build_plan(req, provider=HeuristicProvider(), source_snapshots=[], selection_mode="none")
    )
    payload = built.content.model_dump(mode="json")
    payload["configuration"].pop("creation_spec", None)
    reloaded = DocumentPlanContent.model_validate(payload)
    assert reloaded.configuration.creation_spec == DocumentCreationSpec()


def test_config_update_preserves_and_updates_creation_spec():
    req = PlanCreateRequest(
        request_text="Write an executive report for Q3 budget status.",
        document_type="executive_report",
        creation_spec=DocumentCreationSpec(
            purpose="Quarterly review",
            audience_preset="executive",
            content_requirements=["tables", "key_takeaways"],
            writing_style="formal",
        ),
    )
    built = asyncio.run(
        build_plan(req, provider=HeuristicProvider(), source_snapshots=[], selection_mode="none")
    )

    # Updating unrelated field preserves creation_spec.
    updated_tone = apply_config_update(built.content, PlanConfigUpdate(tone="concise"))
    assert updated_tone.configuration.tone == "concise"
    assert updated_tone.configuration.creation_spec.purpose == "Quarterly review"
    assert updated_tone.configuration.creation_spec.content_requirements == [
        "tables",
        "key_takeaways",
    ]

    # Updating detail_level to comprehensive and replacing creation_spec works.
    updated_spec = apply_config_update(
        updated_tone,
        PlanConfigUpdate(
            detail_level="comprehensive",
            creation_spec=DocumentCreationSpec(
                purpose="Board decision memo",
                audience_preset="custom",
                content_requirements=["recommendations_and_actions"],
                structure_mode="custom",
            ),
        ),
    )
    assert updated_spec.detail_level == "comprehensive"
    assert updated_spec.configuration.creation_spec.purpose == "Board decision memo"
    assert updated_spec.configuration.creation_spec.structure_mode == "custom"


def test_jsonb_round_trip_and_revision_snapshot_compatibility():
    from datetime import UTC, datetime
    from uuid import uuid4

    req = PlanCreateRequest(
        request_text="Create a comparison report evaluating two options.",
        document_type="comparison_report",
        detail_level="detailed",
        creation_spec=DocumentCreationSpec(
            purpose="Vendor selection",
            audience_preset="business_professional",
            content_requirements=["comparisons", "tables", "recommendations_and_actions"],
            writing_style="professional",
            reading_level="standard",
        ),
    )
    built = asyncio.run(
        build_plan(req, provider=HeuristicProvider(), source_snapshots=[], selection_mode="none")
    )
    now = datetime.now(UTC)
    resp_payload = built.content.model_dump(mode="json")
    resp_payload.update(
        {
            "plan_id": str(uuid4()),
            "project_id": str(uuid4()),
            "status": built.status,
            "current_revision": 1,
            "provider": built.provider,
            "model": built.model,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
    )
    snapshot = PlanResponse.model_validate(resp_payload)
    assert snapshot.configuration.creation_spec.purpose == "Vendor selection"
    assert snapshot.configuration.creation_spec.content_requirements == [
        "comparisons",
        "tables",
        "recommendations_and_actions",
    ]


def test_all_six_new_presets_registered_and_valid():
    registry = get_document_type_registry()
    all_ids = {spec.identifier for spec in registry.list()}
    assert len(all_ids) == 16
    assert SIX_NEW_PRESETS.issubset(all_ids)
    for preset_id in SIX_NEW_PRESETS:
        spec = registry.get(preset_id)
        assert spec.required_sections
        assert spec.validation_requirements
        assert spec.intended_audience
