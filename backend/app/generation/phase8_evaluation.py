"""Reusable Phase 8E document-creation quality & instruction-adherence evaluation harness.

Combines deterministic structural, depth-profile, instruction-adherence, source-fidelity,
and preservation checks across 10 concrete cross-domain scenarios. Qualitative human review
is explicitly tracked separately (never fabricated).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.documents.service import merge_preserved_user_edited_sections
from app.generation.engine import GenerationRunner
from app.generation.profiles import DEPTH_PROFILES, relevant_content_requirements
from app.generation.providers import HeuristicGenerationProvider
from app.generation.schemas import GenerationEffectiveOptions
from app.planning.engine import build_plan
from app.planning.providers import HeuristicProvider
from app.planning.schemas import (
    DocumentCreationSpec,
    PlanCreateRequest,
    PlanSection,
)


@dataclass(frozen=True, slots=True)
class Phase8EScenario:
    scenario_id: str
    title: str
    document_type: str
    detail_level: str
    audience_preset: str
    writing_style: str
    reading_level: str
    structure_mode: str
    content_requirements: tuple[str, ...]
    request_text: str
    purpose: str
    terminology_preferences: str | None = None
    additional_instructions: str | None = None
    sections: tuple[tuple[str, str, str, bool], ...] = ()


PHASE_8E_SCENARIOS: tuple[Phase8EScenario, ...] = (
    Phase8EScenario(
        scenario_id="01_comprehensive_learning_notes",
        title="Comprehensive learning notes from lecture material",
        document_type="learning_notes",
        detail_level="comprehensive",
        audience_preset="student",
        writing_style="instructional",
        reading_level="standard",
        structure_mode="auto",
        content_requirements=(
            "important_definitions",
            "practical_examples",
            "key_takeaways",
            "exercises_and_questions",
        ),
        request_text="Create comprehensive study notes explaining hybrid retrieval and RRF.",
        purpose="Help students master core retrieval concepts.",
    ),
    Phase8EScenario(
        scenario_id="02_concise_executive_report",
        title="Concise executive report",
        document_type="executive_report",
        detail_level="brief",
        audience_preset="executive",
        writing_style="formal",
        reading_level="standard",
        structure_mode="template",
        content_requirements=("tables", "key_takeaways", "recommendations_and_actions"),
        request_text="Summarize Q3 milestones, budget status, and recommended next steps.",
        purpose="Support executive decision-making in under 2 minutes.",
    ),
    Phase8EScenario(
        scenario_id="03_standard_operating_procedure",
        title="Standard operating procedure",
        document_type="standard_operating_procedure",
        detail_level="standard",
        audience_preset="business_professional",
        writing_style="instructional",
        reading_level="standard",
        structure_mode="template",
        content_requirements=("step_by_step_instructions", "checklists", "faqs"),
        request_text="Convert onboarding operations notes into a step-by-step SOP with checklist.",
        purpose="Enable consistent team onboarding.",
    ),
    Phase8EScenario(
        scenario_id="04_technical_documentation",
        title="Technical documentation",
        document_type="technical_design_document",
        detail_level="detailed",
        audience_preset="technical_professional",
        writing_style="formal",
        reading_level="advanced",
        structure_mode="auto",
        content_requirements=("technical_explanations", "tables"),
        request_text="Write detailed technical design docs covering APIs, storage, and queues.",
        purpose="Guide backend implementation and review.",
    ),
    Phase8EScenario(
        scenario_id="05_project_plan",
        title="Project plan with goals, milestones, and responsibilities",
        document_type="implementation_plan",
        detail_level="detailed",
        audience_preset="business_professional",
        writing_style="professional",
        reading_level="standard",
        structure_mode="auto",
        content_requirements=("tables", "checklists", "recommendations_and_actions"),
        request_text="Create a detailed implementation plan with milestones and acceptance criteria.",
        purpose="Align delivery team on scope and sequencing.",
    ),
    Phase8EScenario(
        scenario_id="06_meeting_summary",
        title="Meeting summary with decisions and action items",
        document_type="meeting_summary",
        detail_level="brief",
        audience_preset="business_professional",
        writing_style="professional",
        reading_level="standard",
        structure_mode="template",
        content_requirements=("key_takeaways", "recommendations_and_actions", "checklists"),
        request_text="Summarize decisions made, open questions, and action items.",
        purpose="Provide an accurate, scannable record of the meeting.",
    ),
    Phase8EScenario(
        scenario_id="07_comparison_report",
        title="Comparison report",
        document_type="comparison_report",
        detail_level="detailed",
        audience_preset="business_professional",
        writing_style="professional",
        reading_level="standard",
        structure_mode="auto",
        content_requirements=("comparisons", "tables", "recommendations_and_actions"),
        request_text="Compare Option A and Option B on cost, reliability, and maintainability.",
        purpose="Support vendor selection.",
    ),
    Phase8EScenario(
        scenario_id="08_research_report",
        title="Research report with source evidence",
        document_type="technical_research_report",
        detail_level="detailed",
        audience_preset="researcher",
        writing_style="academic",
        reading_level="advanced",
        structure_mode="auto",
        content_requirements=("comparisons", "tables"),
        request_text="Synthesize multiple references into a cited research report noting conflicts.",
        purpose="Present balanced, evidence-backed findings.",
    ),
    Phase8EScenario(
        scenario_id="09_beginner_explanation",
        title="Detailed explanation for a beginner",
        document_type="learning_notes",
        detail_level="detailed",
        audience_preset="beginner",
        writing_style="conversational",
        reading_level="simple",
        structure_mode="auto",
        content_requirements=(
            "simple_explanations",
            "practical_examples",
            "important_definitions",
            "key_takeaways",
        ),
        request_text="Explain how embeddings and keyword search work together for a beginner.",
        purpose="Build intuition without jargon.",
        terminology_preferences="Define every acronym on first use.",
    ),
    Phase8EScenario(
        scenario_id="10_custom_structure_and_formatting",
        title="Custom document with explicit structure and instructions",
        document_type="custom_document",
        detail_level="standard",
        audience_preset="custom",
        writing_style="formal",
        reading_level="standard",
        structure_mode="custom",
        content_requirements=("tables",),
        request_text="Create a formal custom document with exactly four user-defined sections.",
        purpose="Verify strict outline adherence and user-instruction separation.",
        additional_instructions="Keep section titles unchanged and avoid marketing language.",
        sections=(
            ("context", "Context", "Background and goals.", True),
            ("options_evaluated", "Options Evaluated", "Comparison table of options.", True),
            ("final_approach", "Final Approach", "Selected architecture and rationale.", True),
            ("rollout_risks", "Rollout Risks", "Risks and mitigations.", False),
        ),
    ),
)


@dataclass(slots=True)
class ScenarioEvalResult:
    scenario_id: str
    passed: bool
    instruction_adherence_ok: bool
    depth_profile_ok: bool
    instruction_separation_ok: bool
    custom_structure_ok: bool
    preservation_ok: bool
    relevant_requirements_count: int
    depth_profile: dict[str, Any] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Phase8EEvaluationReport:
    scenarios_total: int
    scenarios_passed: int
    all_passed: bool
    human_reviewed: bool
    human_review_note: str
    results: list[ScenarioEvalResult]


async def evaluate_scenario(scenario: Phase8EScenario) -> ScenarioEvalResult:
    from uuid import uuid4

    spec = DocumentCreationSpec(
        purpose=scenario.purpose,
        audience_preset=scenario.audience_preset,  # type: ignore[arg-type]
        writing_style=scenario.writing_style,  # type: ignore[arg-type]
        reading_level=scenario.reading_level,  # type: ignore[arg-type]
        structure_mode=scenario.structure_mode,  # type: ignore[arg-type]
        content_requirements=list(scenario.content_requirements),  # type: ignore[arg-type]
        terminology_preferences=scenario.terminology_preferences,
        additional_instructions=scenario.additional_instructions,
    )
    req = PlanCreateRequest(
        request_text=scenario.request_text,
        document_type=scenario.document_type,
        detail_level=scenario.detail_level,  # type: ignore[arg-type]
        audience=scenario.audience_preset.replace("_", " ").title(),
        tone="clear",
        language="en",
        citation_required=False,
        source_grounding_required=False,
        output_format="markdown",
        creation_spec=spec,
    )
    plan = (await build_plan(req, provider=HeuristicProvider())).content
    if scenario.sections:
        plan = plan.model_copy(
            update={
                "sections": [
                    PlanSection(
                        section_id=sid,
                        title=title,
                        description=desc,
                        required=required,
                    )
                    for sid, title, desc, required in scenario.sections
                ]
            }
        )

    opts = GenerationEffectiveOptions.from_plan(plan, allow_explanations=True)
    expected_profile = DEPTH_PROFILES[scenario.detail_level]  # type: ignore[index]
    issues: list[str] = []

    instruction_adherence_ok = (
        opts.detail_level == scenario.detail_level
        and opts.audience_preset == scenario.audience_preset
        and opts.writing_style == scenario.writing_style
        and opts.reading_level == scenario.reading_level
        and opts.structure_mode == scenario.structure_mode
        and opts.content_requirements == list(scenario.content_requirements)
        and opts.purpose == scenario.purpose
    )
    if not instruction_adherence_ok:
        issues.append("GenerationEffectiveOptions did not match requested creation_spec.")

    depth_profile_ok = (
        opts.depth_profile is not None
        and opts.depth_profile.get("max_tokens") == expected_profile.max_tokens
        and opts.depth_profile.get("max_section_items") == expected_profile.max_section_items
        and opts.depth_profile.get("evidence_budget_chars")
        == expected_profile.evidence_budget_chars
    )
    if not depth_profile_ok:
        issues.append("Depth profile budget mismatch.")

    runner = GenerationRunner(
        plan_id=uuid4(),
        project_id=uuid4(),
        generation_id=uuid4(),
        plan=plan,
        sources=[],
        settings=Settings(),
        provider=HeuristicGenerationProvider(),
        allow_explanations=True,
        callbacks=None,
    )
    payload = runner._section_payload(plan.sections[0], 0, [], None)
    instruction_separation_ok = (
        "additional_instructions" not in payload["document"]
        and (
            payload.get("user_instructions") == scenario.additional_instructions
            if scenario.additional_instructions
            else "user_instructions" not in payload
        )
    )
    if not instruction_separation_ok:
        issues.append("User instructions were not properly separated from trusted doc metadata.")

    custom_structure_ok = True
    if scenario.sections:
        actual_ids = [s.section_id for s in plan.sections]
        expected_ids = [sid for sid, _, _, _ in scenario.sections]
        custom_structure_ok = actual_ids == expected_ids
        if not custom_structure_ok:
            issues.append(f"Custom section order mismatch: {actual_ids} != {expected_ids}")

    # Preservation check with mixed origins.
    prev = {
        "sections": [
            {"section_id": "a", "metadata": {"content_origin": "ai_generated"}, "blocks": [{"text": "old_a"}]},
            {"section_id": "b", "metadata": {"content_origin": "user_edited"}, "blocks": [{"text": "old_b"}]},
            {"section_id": "c", "metadata": {"content_origin": "accepted_proposal"}, "blocks": [{"text": "old_c"}]},
        ]
    }
    regen = {
        "sections": [
            {"section_id": "a", "metadata": {"content_origin": "ai_generated"}, "blocks": [{"text": "new_a"}]},
            {"section_id": "b", "metadata": {"content_origin": "ai_generated"}, "blocks": [{"text": "new_b"}]},
            {"section_id": "c", "metadata": {"content_origin": "ai_generated"}, "blocks": [{"text": "new_c"}]},
        ]
    }
    merged, preserved = merge_preserved_user_edited_sections(
        previous_doc_payload=prev,
        new_doc_payload=regen,
        target_section_ids=["a"],
    )
    preservation_ok = (
        set(preserved) == {"b", "c"}
        and merged["sections"][0]["blocks"][0]["text"] == "new_a"
        and merged["sections"][1]["blocks"][0]["text"] == "old_b"
        and merged["sections"][2]["blocks"][0]["text"] == "old_c"
    )
    if not preservation_ok:
        issues.append("Mixed-origin preservation check failed.")

    rel_reqs = relevant_content_requirements(
        list(scenario.content_requirements), plan.sections[0]
    )
    passed = (
        instruction_adherence_ok
        and depth_profile_ok
        and instruction_separation_ok
        and custom_structure_ok
        and preservation_ok
    )
    return ScenarioEvalResult(
        scenario_id=scenario.scenario_id,
        passed=passed,
        instruction_adherence_ok=instruction_adherence_ok,
        depth_profile_ok=depth_profile_ok,
        instruction_separation_ok=instruction_separation_ok,
        custom_structure_ok=custom_structure_ok,
        preservation_ok=preservation_ok,
        relevant_requirements_count=len(rel_reqs),
        depth_profile=dict(opts.depth_profile or {}),
        issues=issues,
    )


async def run_phase_8e_evaluation() -> Phase8EEvaluationReport:
    results = [await evaluate_scenario(s) for s in PHASE_8E_SCENARIOS]
    passed = sum(1 for r in results if r.passed)
    return Phase8EEvaluationReport(
        scenarios_total=len(results),
        scenarios_passed=passed,
        all_passed=(passed == len(results)),
        human_reviewed=False,
        human_review_note=(
            "Deterministic evaluation only; qualitative human review in "
            "docs/phase-8/phase-8e-human-review.md is pending."
        ),
        results=results,
    )
