"""Deterministic Phase 3 planning evaluation suite.

The suite exercises the pure planning engine with the heuristic provider and
fixed in-memory source snapshots. Every metric is rule-based and repeatable; no
LLM judge, network call, database or provider credential is required.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.planning.engine import PlanBuildResult, build_plan
from app.planning.errors import PlanningError
from app.planning.providers import HeuristicProvider
from app.planning.registry import get_document_type_registry
from app.planning.schemas import (
    DocumentPlanContent,
    PlanCreateRequest,
    PlanStatus,
    SourceReference,
)
from app.planning.sources import BlockSnapshot, SourceSnapshot
from app.planning.validation import validate_plan


def _uuid(value: int) -> UUID:
    return UUID(int=value)


def _block(
    block_id: int,
    content: str,
    *,
    order_index: int,
    block_type: str = "paragraph",
    heading_path: list[str] | None = None,
) -> BlockSnapshot:
    return BlockSnapshot(
        block_id=_uuid(block_id),
        block_type=block_type,
        content=content,
        order_index=order_index,
        heading_path=list(heading_path or []),
    )


def _source(
    source_id: int,
    display_name: str,
    source_type: str,
    blocks: list[BlockSnapshot],
) -> SourceSnapshot:
    return SourceSnapshot(
        source_id=_uuid(source_id),
        display_name=display_name,
        source_type=source_type,
        extraction_status="completed",
        original_filename=f"{display_name.lower().replace(' ', '-')}.{source_type}",
        blocks=blocks,
    )


@dataclass(frozen=True)
class EvaluationScenario:
    scenario_id: str
    description: str
    request_text: str
    request_fields: dict[str, Any] = field(default_factory=dict)
    sources: tuple[SourceSnapshot, ...] = ()
    selection_mode: Literal["auto", "explicit", "none"] = "auto"
    expected_task_type: str | None = None
    expected_document_type: str | None = None
    expected_error_code: str | None = None
    expected_status: PlanStatus | None = None
    expected_missing_ids: frozenset[str] = frozenset()
    forbidden_missing_ids: frozenset[str] = frozenset()
    expected_blocking_ids: frozenset[str] = frozenset()
    expected_sources: frozenset[UUID] | None = None
    expect_sections_have_refs: bool = False
    expected_conflict_attributes: frozenset[str] = frozenset()
    expected_default_assumptions: bool | None = None
    expected_diagram_origins: dict[str, str] = field(default_factory=dict)
    expect_any_auto_diagrams: bool = False
    expected_ambiguous: bool | None = None
    expect_clarification_questions: bool = False
    expected_validation_valid: bool = True


class ScenarioResult(BaseModel):
    scenario_id: str
    description: str
    passed: bool
    details: list[str] = Field(default_factory=list)
    task_correct: bool | None = None
    document_type_correct: bool | None = None
    required_section_coverage: float | None = None
    source_refs_correct: bool | None = None
    missing_info_correct: bool | None = None
    assumptions_correct: bool | None = None
    schema_valid: bool | None = None
    repeatable: bool | None = None


class EvaluationMetrics(BaseModel):
    scenarios_total: int
    scenarios_passed: int
    task_accuracy: float
    document_type_accuracy: float
    required_section_coverage: float
    source_reference_correctness: float
    missing_info_detection: float
    assumption_correctness: float
    schema_validity: float
    repeatability: float
    all_passed: bool


class EvaluationReport(BaseModel):
    metrics: EvaluationMetrics
    scenarios: list[ScenarioResult]


def _scenarios() -> list[EvaluationScenario]:
    return [
        EvaluationScenario(
            scenario_id="prd_from_prompt",
            description="PRD from a natural-language product request without sources.",
            request_text=("Create a PRD for a mobile expense tracking app for small businesses."),
            selection_mode="none",
            expected_task_type="generate_from_prompt",
            expected_document_type="product_requirements_document",
            expected_status="draft",
            expected_missing_ids=frozenset(
                {
                    "missing_objectives",
                    "missing_success_metrics",
                    "missing_scope_boundaries",
                    "missing_constraints",
                    "missing_optional_sources",
                }
            ),
            expected_sources=frozenset(),
            expected_default_assumptions=True,
            expected_diagram_origins={"flowchart": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="architecture_document_from_multiple_pdfs",
            description="Architecture document planned from two PDF sources.",
            request_text=("Create a software architecture document from these attached PDFs."),
            sources=(
                _source(
                    201,
                    "Payments Platform Overview",
                    "pdf",
                    [
                        _block(
                            2011,
                            "The payments platform consists of gateway service, ledger "
                            "service, worker pool and frontend dashboard.",
                            order_index=1,
                        ),
                        _block(
                            2012,
                            "Services use REST APIs and event queues for integrations. "
                            "Authentication uses OAuth tokens and TLS encryption.",
                            order_index=2,
                        ),
                    ],
                ),
                _source(
                    202,
                    "Payments Runtime Notes",
                    "pdf",
                    [
                        _block(
                            2021,
                            "Data architecture stores records in PostgreSQL and caches "
                            "sessions in Redis with 30 days retention.",
                            order_index=0,
                        ),
                        _block(
                            2022,
                            "Deployment runs on Docker containers in Kubernetes across "
                            "staging and production environments.",
                            order_index=1,
                        ),
                    ],
                ),
            ),
            expected_task_type="generate_from_sources",
            expected_document_type="software_architecture_document",
            expected_status="draft",
            expected_sources=frozenset({_uuid(201), _uuid(202)}),
            expect_sections_have_refs=True,
            expected_default_assumptions=True,
            expected_diagram_origins={"architecture": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="technical_documentation_from_repo_and_openapi",
            description=(
                "Technical API documentation planned from a GitHub repository "
                "description and an OpenAPI specification."
            ),
            request_text=(
                "Create technical documentation from the uploaded GitHub repository "
                "description and OpenAPI specification."
            ),
            sources=(
                _source(
                    301,
                    "Payments API Repository README",
                    "markdown",
                    [
                        _block(
                            3011,
                            "Payments API provides invoice and payment endpoints for the "
                            "billing platform.",
                            order_index=0,
                        ),
                        _block(
                            3012,
                            "Authentication uses bearer API keys. Request and response "
                            "payloads use JSON schemas with id, amount and currency fields.",
                            order_index=1,
                        ),
                    ],
                ),
                _source(
                    302,
                    "Payments OpenAPI Specification",
                    "yaml",
                    [
                        _block(
                            3021,
                            "GET /invoices lists invoices. POST /invoices creates an "
                            "invoice. Error responses return 401 and 422 status codes "
                            "with problem details.",
                            order_index=0,
                        ),
                        _block(
                            3022,
                            "The Invoice schema contains id, amount, currency and status "
                            "parameters.",
                            order_index=1,
                        ),
                    ],
                ),
            ),
            expected_task_type="technical_documentation",
            expected_document_type="api_documentation",
            expected_status="draft",
            expected_sources=frozenset({_uuid(301), _uuid(302)}),
            expect_sections_have_refs=True,
            expected_default_assumptions=True,
            expected_diagram_origins={"sequence": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="transform_existing_document",
            description="Existing design document transformed into a technical design.",
            request_text=(
                "Transform the existing design document into a technical design document."
            ),
            sources=(
                _source(
                    401,
                    "Existing Billing Design Document",
                    "markdown",
                    [
                        _block(
                            4011,
                            "Billing service design context, data model invoice table, API "
                            "interface endpoint contract and validation test plan.",
                            order_index=0,
                            heading_path=["Billing Design"],
                        )
                    ],
                ),
            ),
            selection_mode="explicit",
            expected_task_type="transform_source",
            expected_document_type="technical_design_document",
            expected_status="draft",
            expected_sources=frozenset({_uuid(401)}),
            expect_sections_have_refs=True,
            expected_default_assumptions=True,
            expected_diagram_origins={"architecture": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="combine_overlapping_sources",
            description="Overlapping consistent sources combined into a research report.",
            request_text=("Combine these sources into a technical research report on ingestion."),
            sources=(
                _source(
                    501,
                    "Ingestion Design Notes",
                    "markdown",
                    [
                        _block(
                            5011,
                            "Ingestion pipeline parses uploaded PDF documents. The service "
                            "timeout is 5 seconds. It stores metadata in PostgreSQL.",
                            order_index=0,
                        )
                    ],
                ),
                _source(
                    502,
                    "Ingestion Operations Notes",
                    "text",
                    [
                        _block(
                            5021,
                            "The ingestion pipeline extracts text from PDF files. Service "
                            "timeout is 5 seconds. Metadata storage uses PostgreSQL.",
                            order_index=0,
                        )
                    ],
                ),
            ),
            expected_task_type="combine_sources",
            expected_document_type="technical_research_report",
            expected_status="draft",
            expected_missing_ids=frozenset({"missing_research_questions", "missing_methodology"}),
            expected_sources=frozenset({_uuid(501), _uuid(502)}),
            expect_sections_have_refs=True,
            expected_default_assumptions=True,
            expected_diagram_origins={"data_flow": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="conflicting_sources",
            description="Conflicting numeric, state and technology statements are detected.",
            request_text=("Combine the attached sources into a technical design document."),
            sources=(
                _source(
                    601,
                    "Service Notes A",
                    "pdf",
                    [
                        _block(
                            6011,
                            "Service timeout is 5 seconds.",
                            order_index=0,
                        ),
                        _block(
                            6012,
                            "The service uses PostgreSQL.",
                            order_index=1,
                        ),
                        _block(
                            6013,
                            "Two-factor authentication is required.",
                            order_index=2,
                        ),
                    ],
                ),
                _source(
                    602,
                    "Service Notes B",
                    "pdf",
                    [
                        _block(
                            6021,
                            "Service timeout is 30 seconds.",
                            order_index=0,
                        ),
                        _block(
                            6022,
                            "The service uses MySQL.",
                            order_index=1,
                        ),
                        _block(
                            6023,
                            "Two-factor authentication is disabled.",
                            order_index=2,
                        ),
                    ],
                ),
            ),
            expected_task_type="combine_sources",
            expected_document_type="technical_design_document",
            expected_status="draft",
            expected_missing_ids=frozenset({"missing_context"}),
            expected_sources=frozenset({_uuid(601), _uuid(602)}),
            expect_sections_have_refs=True,
            expected_conflict_attributes=frozenset(
                {"timeout", "primary_database", "two_factor_authentication"}
            ),
            expected_default_assumptions=True,
            expected_diagram_origins={"architecture": "auto_suggested"},
        ),
        EvaluationScenario(
            scenario_id="insufficient_information",
            description="Source-based request without usable sources asks for clarification.",
            request_text=("Summarize the attached PDF into a technical design document."),
            selection_mode="none",
            expected_task_type="summarize_source",
            expected_document_type="technical_design_document",
            expected_status="needs_clarification",
            expected_missing_ids=frozenset({"missing_source_material"}),
            expected_blocking_ids=frozenset({"missing_source_material"}),
            expected_sources=frozenset(),
            expected_default_assumptions=True,
            expect_clarification_questions=True,
            expected_validation_valid=False,
        ),
        EvaluationScenario(
            scenario_id="explicit_architecture_diagram",
            description="Explicitly requested architecture diagram is marked user_requested.",
            request_text=(
                "Create a product requirements document for a payments dashboard and "
                "include an architecture diagram."
            ),
            request_fields={
                "audience": "Product managers",
                "detail_level": "detailed",
                "tone": "concise",
                "language": "en-US",
            },
            selection_mode="none",
            expected_task_type="generate_from_prompt",
            expected_document_type="product_requirements_document",
            expected_status="draft",
            expected_sources=frozenset(),
            expected_default_assumptions=False,
            expected_diagram_origins={
                "architecture": "user_requested",
                "flowchart": "auto_suggested",
            },
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="automatic_diagram_suggestions",
            description="Auto diagram suggestions for an architecture request.",
            request_text=(
                "Create a software architecture document for a multi-service payments platform."
            ),
            selection_mode="none",
            expected_task_type="generate_from_prompt",
            expected_document_type="software_architecture_document",
            expected_status="draft",
            expected_missing_ids=frozenset({"missing_data_architecture"}),
            expected_sources=frozenset(),
            expected_default_assumptions=True,
            expected_diagram_origins={"architecture": "auto_suggested"},
            expect_any_auto_diagrams=True,
        ),
        EvaluationScenario(
            scenario_id="ambiguous_request",
            description="Ambiguous request needs clarification without inventing scope.",
            request_text="Create a document about our platform.",
            selection_mode="none",
            expected_task_type="generate_from_prompt",
            expected_document_type="product_requirements_document",
            expected_status="needs_clarification",
            expected_missing_ids=frozenset({"missing_objectives"}),
            expected_sources=frozenset(),
            expected_default_assumptions=True,
            expected_ambiguous=True,
            expect_clarification_questions=True,
        ),
        EvaluationScenario(
            scenario_id="unsupported_request",
            description="Out-of-scope creative request is rejected with a classified error.",
            request_text="Write a poem about clouds.",
            selection_mode="none",
            expected_error_code="unsupported_request",
        ),
    ]


def _source_ref_issues(
    content: DocumentPlanContent, references: list[SourceReference], *, label: str
) -> list[str]:
    allowed: dict[UUID, set[UUID]] = {
        source.source_id: {section.block_id for section in source.relevant_sections}
        for source in content.source_analysis.selected_sources
    }
    issues: list[str] = []
    for reference in references:
        if reference.source_id not in allowed:
            issues.append(f"{label} references unselected source {reference.source_id}.")
        elif (
            reference.block_id is not None
            and reference.block_id not in allowed[reference.source_id]
        ):
            issues.append(
                f"{label} references unknown block {reference.block_id} for "
                f"source {reference.source_id}."
            )
    return issues


async def _build_once(
    scenario: EvaluationScenario,
) -> tuple[
    PlanBuildResult | None,
    PlanningError | None,
]:
    try:
        request = PlanCreateRequest(request_text=scenario.request_text, **scenario.request_fields)
        result = await build_plan(
            request,
            provider=HeuristicProvider(),
            source_snapshots=list(scenario.sources),
            selection_mode=scenario.selection_mode,
        )
        return result, None
    except PlanningError as exc:
        return None, exc


def _evaluate_error_scenario(
    scenario: EvaluationScenario,
    first: tuple[PlanBuildResult | None, PlanningError | None],
    second: tuple[PlanBuildResult | None, PlanningError | None],
) -> ScenarioResult:
    error = first[1]
    details: list[str] = []
    schema_valid = False
    if error is None:
        details.append("Expected a PlanningError but the plan was built.")
    elif error.code != scenario.expected_error_code:
        details.append(f"Expected error {scenario.expected_error_code!r}, got {error.code!r}.")
    elif error.status_code != 422:
        details.append(f"Expected HTTP 422 for unsupported request, got {error.status_code}.")
    else:
        schema_valid = True
    second_error = second[1]
    repeatable = bool(
        error is not None
        and second_error is not None
        and (error.code, error.status_code, error.message)
        == (second_error.code, second_error.status_code, second_error.message)
    )
    if not repeatable:
        details.append("Unsupported-request handling was not repeatable.")
    passed = schema_valid and repeatable
    return ScenarioResult(
        scenario_id=scenario.scenario_id,
        description=scenario.description,
        passed=passed,
        details=details,
        schema_valid=schema_valid,
        repeatable=repeatable,
    )


def _evaluate_plan_scenario(
    scenario: EvaluationScenario,
    result: PlanBuildResult,
    second: PlanBuildResult | None,
) -> ScenarioResult:
    content = result.content
    details: list[str] = []

    task_correct = content.task_type == scenario.expected_task_type
    if not task_correct:
        details.append(f"Expected task {scenario.expected_task_type!r}, got {content.task_type!r}.")

    document_type_correct = content.document_type == scenario.expected_document_type
    if not document_type_correct:
        details.append(
            f"Expected document type {scenario.expected_document_type!r}, got "
            f"{content.document_type!r}."
        )

    spec = get_document_type_registry().get(content.document_type)
    section_ids = [section.section_id for section in content.sections]
    required_ids = spec.required_section_ids()
    present = sum(1 for section_id in required_ids if section_id in section_ids)
    coverage = present / len(required_ids) if required_ids else 1.0
    ordered_prefix = section_ids[: len(required_ids)] == required_ids
    if coverage < 1.0 or not ordered_prefix:
        details.append(
            f"Required section coverage {coverage:.2f}, ordered prefix={ordered_prefix}, "
            f"expected={required_ids}, actual={section_ids}."
        )

    source_issues: list[str] = []
    for section in content.sections:
        source_issues.extend(
            _source_ref_issues(
                content, section.source_references, label=f"section {section.section_id}"
            )
        )
    for diagram in content.suggested_diagrams:
        source_issues.extend(
            _source_ref_issues(
                content,
                diagram.required_source_references,
                label=f"diagram {diagram.title}",
            )
        )
        if diagram.section_id not in section_ids:
            source_issues.append(
                f"Diagram {diagram.title} targets unknown section {diagram.section_id}."
            )
    for item in content.missing_information:
        source_issues.extend(
            _source_ref_issues(
                content,
                item.source_references,
                label=f"missing item {item.item_id}",
            )
        )
    allowed: dict[UUID, set[UUID]] = {
        source.source_id: {section.block_id for section in source.relevant_sections}
        for source in content.source_analysis.selected_sources
    }
    for fact in content.information_provenance.source_supported:
        if fact.source_id not in allowed or (
            fact.block_id is not None and fact.block_id not in allowed[fact.source_id]
        ):
            source_issues.append(
                f"Source-supported fact references invalid source/block "
                f"{fact.source_id}/{fact.block_id}."
            )

    selected_source_ids = {source.source_id for source in content.source_analysis.selected_sources}
    if scenario.expected_sources is not None and selected_source_ids != set(
        scenario.expected_sources
    ):
        source_issues.append(
            f"Expected selected sources {sorted(map(str, scenario.expected_sources))}, "
            f"got {sorted(map(str, selected_source_ids))}."
        )
    if scenario.expect_sections_have_refs and any(
        not section.source_references for section in content.sections
    ):
        source_issues.append("Every section should carry source references.")
    if scenario.expected_sources == frozenset():
        if content.information_provenance.source_supported:
            source_issues.append("Prompt-only plan must not invent source-supported facts.")
        for section in content.sections:
            if section.source_references:
                source_issues.append(
                    f"Prompt-only section {section.section_id} must not have source refs."
                )
    elif scenario.expected_sources and not content.information_provenance.source_supported:
        source_issues.append("Source-based plan should expose source-supported provenance.")
    if source_issues:
        details.extend(source_issues)
    source_refs_correct = not source_issues

    missing_issues: list[str] = []
    missing_by_id = {item.item_id: item for item in content.missing_information}
    missing_ids = set(missing_by_id)
    if not scenario.expected_missing_ids.issubset(missing_ids):
        missing_diff = sorted(scenario.expected_missing_ids - missing_ids)
        missing_issues.append(f"Missing expected missing-info IDs {missing_diff}.")
    unexpected_forbidden = scenario.forbidden_missing_ids & missing_ids
    if unexpected_forbidden:
        missing_issues.append(f"Unexpected missing-info IDs {sorted(unexpected_forbidden)}.")
    for item_id in scenario.expected_blocking_ids:
        item = missing_by_id.get(item_id)
        if item is None or not item.blocking or not item.clarification_question:
            missing_issues.append(
                f"Missing-info item {item_id} must be blocking with a clarification question."
            )
    conflict_attributes = {conflict.attribute for conflict in content.source_analysis.conflicts}
    if conflict_attributes != set(scenario.expected_conflict_attributes):
        missing_issues.append(
            f"Expected conflict attributes {sorted(scenario.expected_conflict_attributes)}, "
            f"got {sorted(conflict_attributes)}."
        )
    conflict_missing = [item for item in content.missing_information if item.category == "conflict"]
    if len(conflict_missing) != len(content.source_analysis.conflicts):
        missing_issues.append(
            "Each detected source conflict should produce one conflict missing-info item."
        )
    if missing_issues:
        details.extend(missing_issues)
    missing_info_correct = not missing_issues

    assumption_issues: list[str] = []
    default_assumptions = [
        item for item in content.assumptions if item.origin == "configuration_default"
    ]
    allowed_origins = {
        "configuration_default",
        "request_interpretation",
        "provider",
        "planner",
    }
    if any(item.origin not in allowed_origins for item in content.assumptions):
        assumption_issues.append("Assumption has an unknown origin.")
    if scenario.expected_default_assumptions is True and not default_assumptions:
        assumption_issues.append("Expected explicit default configuration assumptions.")
    if scenario.expected_default_assumptions is False and default_assumptions:
        assumption_issues.append(
            "Explicitly supplied configuration must not emit default assumptions."
        )
    user_facts = content.information_provenance.user_supplied
    if not user_facts:
        assumption_issues.append("Plan must record user-supplied request facts.")
    supplied_labels = {
        "audience": "Audience",
        "detail_level": "Detail level",
        "tone": "Tone",
        "language": "Language",
        "output_format": "Output format",
    }
    fact_statements = [fact.statement for fact in user_facts]
    for field_name, label in supplied_labels.items():
        if field_name in scenario.request_fields:
            expected_statement = f"{label}: {scenario.request_fields[field_name]}"
            if expected_statement not in fact_statements:
                assumption_issues.append(
                    f"User-supplied configuration fact {expected_statement!r} is missing."
                )
    if scenario.expected_sources == frozenset() and (
        content.information_provenance.source_supported
    ):
        assumption_issues.append("Prompt-only plan must not claim source-supported provenance.")
    if assumption_issues:
        details.extend(assumption_issues)
    assumptions_correct = not assumption_issues

    schema_issues: list[str] = []
    try:
        roundtrip = DocumentPlanContent.model_validate(content.model_dump())
        if roundtrip.model_dump(mode="json") != content.model_dump(mode="json"):
            schema_issues.append("Plan schema round-trip changed content.")
    except Exception as exc:  # pragma: no cover - defensive schema check
        schema_issues.append(f"Plan failed Pydantic schema validation: {exc}")
    validation = validate_plan(_uuid(9000), content)
    if validation.valid != scenario.expected_validation_valid:
        schema_issues.append(
            f"Expected validation.valid={scenario.expected_validation_valid}, "
            f"got {validation.valid} (errors: {[e.code for e in validation.errors]})."
        )
    if scenario.expected_status is not None and result.status != scenario.expected_status:
        schema_issues.append(
            f"Expected status {scenario.expected_status!r}, got {result.status!r}."
        )
    if scenario.expected_ambiguous is not None and (
        content.classification.ambiguous != scenario.expected_ambiguous
    ):
        schema_issues.append(
            f"Expected classification.ambiguous={scenario.expected_ambiguous}, got "
            f"{content.classification.ambiguous}."
        )
    if scenario.expect_clarification_questions and not content.clarification_questions:
        schema_issues.append("Expected clarification questions to be present.")
    diagram_by_type = {diagram.diagram_type: diagram for diagram in content.suggested_diagrams}
    for diagram_type, origin in scenario.expected_diagram_origins.items():
        diagram = diagram_by_type.get(diagram_type)
        if diagram is None:
            schema_issues.append(f"Expected a {diagram_type} diagram suggestion.")
        elif diagram.origin != origin:
            schema_issues.append(
                f"Expected {diagram_type} diagram origin {origin!r}, got {diagram.origin!r}."
            )
    if scenario.expect_any_auto_diagrams and not any(
        diagram.origin == "auto_suggested" for diagram in content.suggested_diagrams
    ):
        schema_issues.append("Expected at least one auto_suggested diagram.")
    for diagram in content.suggested_diagrams:
        if diagram.section_id not in section_ids:
            schema_issues.append(
                f"Diagram {diagram.title!r} references unknown section {diagram.section_id!r}."
            )
        if not diagram.concepts or not diagram.rationale:
            schema_issues.append(
                f"Diagram {diagram.title!r} must include concepts and a rationale."
            )
    if schema_issues:
        details.extend(schema_issues)
    schema_valid = not schema_issues

    repeatable = False
    if second is None:
        details.append("Repeatability run failed to build a plan.")
    else:
        repeatable = (
            second.content.model_dump(mode="json") == content.model_dump(mode="json")
            and second.status == result.status
            and second.provider == result.provider
            and second.model == result.model
        )
        if not repeatable:
            details.append("Repeated planning run produced different output.")

    passed = all(
        [
            task_correct,
            document_type_correct,
            coverage == 1.0 and ordered_prefix,
            source_refs_correct,
            missing_info_correct,
            assumptions_correct,
            schema_valid,
            repeatable,
        ]
    )
    return ScenarioResult(
        scenario_id=scenario.scenario_id,
        description=scenario.description,
        passed=passed,
        details=details,
        task_correct=task_correct,
        document_type_correct=document_type_correct,
        required_section_coverage=coverage,
        source_refs_correct=source_refs_correct,
        missing_info_correct=missing_info_correct,
        assumptions_correct=assumptions_correct,
        schema_valid=schema_valid,
        repeatable=repeatable,
    )


async def run_evaluation() -> EvaluationReport:
    scenario_specs = _scenarios()
    results: list[ScenarioResult] = []
    error_scenario_ids = {
        scenario.scenario_id
        for scenario in scenario_specs
        if scenario.expected_error_code is not None
    }
    for scenario in scenario_specs:
        first = await _build_once(scenario)
        second = await _build_once(scenario)
        if scenario.expected_error_code is not None:
            results.append(_evaluate_error_scenario(scenario, first, second))
            continue
        if first[0] is None:
            error = first[1]
            results.append(
                ScenarioResult(
                    scenario_id=scenario.scenario_id,
                    description=scenario.description,
                    passed=False,
                    details=[
                        f"Expected a plan but planning failed with "
                        f"{error.code if error else 'unknown error'}."
                    ],
                )
            )
            continue
        results.append(_evaluate_plan_scenario(scenario, first[0], second[0]))

    def average(values: list[bool | None]) -> float:
        present = [1.0 if value else 0.0 for value in values if value is not None]
        return sum(present) / len(present) if present else 1.0

    plan_results = [result for result in results if result.scenario_id not in error_scenario_ids]
    coverage_values = [
        result.required_section_coverage
        for result in plan_results
        if result.required_section_coverage is not None
    ]
    required_coverage = sum(coverage_values) / len(coverage_values) if coverage_values else 1.0
    metrics = EvaluationMetrics(
        scenarios_total=len(results),
        scenarios_passed=sum(1 for result in results if result.passed),
        task_accuracy=average([result.task_correct for result in results]),
        document_type_accuracy=average([result.document_type_correct for result in results]),
        required_section_coverage=required_coverage,
        source_reference_correctness=average([result.source_refs_correct for result in results]),
        missing_info_detection=average([result.missing_info_correct for result in results]),
        assumption_correctness=average([result.assumptions_correct for result in results]),
        schema_validity=average([result.schema_valid for result in results]),
        repeatability=average([result.repeatable for result in results]),
        all_passed=all(result.passed for result in results),
    )
    return EvaluationReport(metrics=metrics, scenarios=results)


def main() -> None:
    report = asyncio.run(run_evaluation())
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    if not report.metrics.all_passed:
        raise SystemExit(1)


__all__ = [
    "EvaluationMetrics",
    "EvaluationReport",
    "EvaluationScenario",
    "ScenarioResult",
    "run_evaluation",
    "main",
]


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
