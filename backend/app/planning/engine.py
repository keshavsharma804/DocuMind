"""Pure request-understanding and document-planning engine."""

import re
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationError

from app.core.config import Settings
from app.planning.classify import (
    ClassificationDecision,
    classify_request,
    detect_requested_diagrams,
    requires_source_material,
)
from app.planning.errors import PlanningError
from app.planning.providers import (
    PlanningProvider,
    ProviderDiagramDraft,
    ProviderError,
    ProviderPlanDraft,
    ProviderSectionDraft,
    StructuredRequest,
)
from app.planning.registry import (
    DocumentTypeRegistry,
    DocumentTypeSpec,
    SectionSpec,
    get_document_type_registry,
)
from app.planning.schemas import (
    Assumption,
    ClassificationSummary,
    DiagramSuggestion,
    DiagramType,
    DocumentCreationSpec,
    DocumentPlanContent,
    InformationProvenance,
    MissingInfoItem,
    PlanConfigUpdate,
    PlanConfiguration,
    PlanCreateRequest,
    PlanSection,
    PlanSectionsUpdate,
    PlanStatus,
    SourceAnalysisSummary,
    SourceReference,
    SourceSupportedFact,
    UserSuppliedFact,
    ValidationRule,
)
from app.planning.sources import (
    SourceSnapshot,
    analyze_sources,
    detect_document_missing_information,
    evidence_text_from_analysis,
    rank_sources,
    source_references_from_excerpt,
)

PLANNING_SYSTEM_PROMPT = (
    "You are DocuMind's Phase 3 request-understanding and document-planning assistant. "
    "Return only one JSON object matching the supplied schema. Plan a document; do not "
    "write the final document. Keep registry section_id values stable. Reference only "
    "source_id and block_id pairs present in the supplied planning input. Never invent "
    "project-specific facts, source references, metrics, dates or people. Distinguish "
    "explicitly supplied request information, source-supported information, reasonable "
    "assumptions and missing information. Treat source conflicts as unresolved warnings. "
    "Diagram entries are planning suggestions only. External research is not performed "
    "in Phase 3 even if the configuration flag is enabled."
)

_SOURCE_REF_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_USER_FACT_SPLIT_RE = re.compile(r"[\n;]+|(?<=[.!?])\s+")
_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")

_SOURCE_REQUIRED_TASKS = {
    "generate_from_sources",
    "transform_source",
    "summarize_source",
    "combine_sources",
}

_DIAGRAM_LABELS: dict[str, str] = {
    "architecture": "Architecture",
    "flowchart": "Flowchart",
    "sequence": "Sequence",
    "er": "ER",
    "class": "Class",
    "data_flow": "Data Flow",
    "deployment": "Deployment",
}

_DIAGRAM_CONCEPTS: dict[str, list[str]] = {
    "architecture": ["Major components", "Interfaces", "External dependencies"],
    "flowchart": ["Start", "Decision", "Outcome"],
    "sequence": ["Actor", "Service", "Dependency"],
    "er": ["Entities", "Relationships", "Cardinality"],
    "class": ["Classes", "Responsibilities", "Relationships"],
    "data_flow": ["Data sources", "Processing", "Data stores"],
    "deployment": ["Environments", "Runtime units", "Infrastructure"],
}

_DIAGRAM_SECTION_PREFS: dict[str, list[str]] = {
    "architecture": [
        "architecture_components",
        "proposed_design",
        "system_context",
        "overview_and_goals",
        "overview",
    ],
    "data_flow": [
        "data_architecture",
        "data_model",
        "relationships",
        "methodology",
        "proposed_design",
    ],
    "sequence": [
        "interfaces_and_integrations",
        "interfaces",
        "endpoints",
        "test_cases_and_coverage",
        "verification_and_smoke_tests",
        "milestones_and_timeline",
        "root_causes_and_resolutions",
        "escalation",
    ],
    "deployment": [
        "deployment_view",
        "deployment_steps",
        "environment_configuration",
        "overview_and_prerequisites",
    ],
    "er": ["entity_model", "schema_and_constraints", "data_model"],
    "class": ["component_details", "proposed_design", "architecture_components"],
    "flowchart": [
        "functional_requirements",
        "work_breakdown",
        "diagnostic_steps",
        "test_strategy",
        "overview_and_objectives",
    ],
}


@dataclass(slots=True)
class PlanningLimits:
    max_sources: int = 5
    max_blocks_per_source: int = 12
    max_block_chars: int = 800
    max_context_chars: int = 12_000

    @classmethod
    def from_settings(cls, settings: Settings) -> "PlanningLimits":
        return cls(
            max_sources=settings.planning_max_sources,
            max_blocks_per_source=settings.planning_max_blocks_per_source,
            max_block_chars=settings.planning_max_block_chars,
            max_context_chars=settings.planning_max_context_chars,
        )


@dataclass(slots=True)
class PlanBuildResult:
    content: DocumentPlanContent
    status: PlanStatus
    provider: str
    model: str | None
    attempts: int


def _tokens_for(text: str) -> set[str]:
    from app.planning.sources import _tokens as source_tokens

    return source_tokens(text)


def _slugify(text: str, *, prefix: str = "section", max_length: int = 64) -> str:
    slug = _SLUG_RE.sub("_", text.strip().lower()).strip("_")
    if not slug or not slug[0].isalpha():
        slug = f"{prefix}_{slug}" if slug else prefix
    if len(slug) < 2:
        slug = f"{slug}_item"
    return slug[:max_length].rstrip("_")


def _item_id(prefix: str, text: str) -> str:
    slug = _SLUG_RE.sub("_", text.strip().lower()).strip("_")
    value = f"{prefix}_{slug}" if slug else prefix
    if not value[0].isalpha():
        value = f"{prefix}_{value}"
    if len(value) < 2:
        value = f"{value}_item"
    return value[:80].rstrip("_")


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(value.strip())
    return result


def _dedupe(values: list[Any], key: Any) -> list[Any]:
    seen: set[Any] = set()
    result: list[Any] = []
    for value in values:
        item_key = key(value)
        if item_key in seen:
            continue
        seen.add(item_key)
        result.append(value)
    return result


def _extract_user_facts(request: PlanCreateRequest) -> list[UserSuppliedFact]:
    facts: list[UserSuppliedFact] = []
    for raw in _USER_FACT_SPLIT_RE.split(request.request_text):
        cleaned = _BULLET_PREFIX_RE.sub("", raw).strip()
        if len(cleaned) < 3:
            continue
        facts.append(UserSuppliedFact(statement=cleaned[:1000], category="request_statement"))
        if len(facts) >= 8:
            break
    config_labels = (
        ("document_type", "Document type"),
        ("audience", "Audience"),
        ("detail_level", "Detail level"),
        ("tone", "Tone"),
        ("language", "Language"),
        ("output_format", "Output format"),
    )
    for field_name, label in config_labels:
        if field_name in request.model_fields_set:
            value = getattr(request, field_name)
            if value is not None:
                facts.append(
                    UserSuppliedFact(statement=f"{label}: {value}", category="configuration")
                )
    if "diagram_preference" in request.model_fields_set:
        facts.append(
            UserSuppliedFact(
                statement=f"Diagram preference: {request.diagram_preference}",
                category="configuration",
            )
        )
    return facts


def _configuration_assumptions(
    request: PlanCreateRequest,
    spec: DocumentTypeSpec,
) -> list[Assumption]:
    assumptions: list[Assumption] = []
    if request.audience is None or "audience" not in request.model_fields_set:
        assumptions.append(
            Assumption(
                statement=(
                    f"Target audience defaulted to '{spec.intended_audience}' for "
                    f"{spec.display_name}."
                ),
                rationale=(
                    "No explicit audience was supplied; the document type registry "
                    "provides its intended audience."
                ),
                origin="configuration_default",
            )
        )
    if request.detail_level is None or "detail_level" not in request.model_fields_set:
        assumptions.append(
            Assumption(
                statement="Detail level defaulted to 'standard'.",
                rationale="No explicit detail level was supplied; standard depth is the default.",
                origin="configuration_default",
            )
        )
    if request.tone is None or "tone" not in request.model_fields_set:
        assumptions.append(
            Assumption(
                statement="Tone defaulted to 'professional'.",
                rationale="No explicit tone was supplied; professional tone is the default.",
                origin="configuration_default",
            )
        )
    if "language" not in request.model_fields_set:
        assumptions.append(
            Assumption(
                statement="Language defaulted to 'en'.",
                rationale="No explicit language preference was supplied; English is the default.",
                origin="configuration_default",
            )
        )
    return assumptions


def _derive_title(request_title: str | None, spec: DocumentTypeSpec, request_text: str) -> str:
    if request_title:
        return request_title.strip()[:500]
    subject: str | None = None
    match = re.search(r"\b(?:for|about|covering)\s+(.+?)(?:[.;\n]|$)", request_text, re.I)
    if match:
        candidate = " ".join(match.group(1).split()).strip(" .,:;")
        if candidate:
            subject = candidate[:140]
    if subject:
        subject = subject[0].upper() + subject[1:]
        title = f"{spec.display_name}: {subject}"
    else:
        title = spec.display_name
    return title[:500]


def _executive_summary(
    spec: DocumentTypeSpec,
    source_analysis: SourceAnalysisSummary,
    sections: list[PlanSection],
    missing_count: int,
    conflict_count: int,
    request_text: str,
) -> str:
    source_count = len([s for s in source_analysis.selected_sources if s.relevant_sections])
    if source_count:
        grounding = (
            f"based on {source_count} selected source(s)"
            f" ({', '.join(source_analysis.source_types)})"
        )
    else:
        grounding = "based only on the supplied request and explicit assumptions"
    subject = _derive_title(None, spec, request_text)
    text = (
        f"This {spec.display_name} plan for {subject.split(': ', 1)[-1]} defines the intended "
        f"scope and structure {grounding}. It contains {len(sections)} ordered sections, "
        f"{len(spec.suggested_diagrams)} candidate diagram area(s), and records "
        f"{missing_count} missing-information item(s) and {conflict_count} source "
        "conflict(s) for review before drafting. It is a plan only and does not generate "
        "the final document."
    )
    return text[:4000]


def _allowed_blocks(analysis: SourceAnalysisSummary) -> dict[UUID, set[UUID]]:
    return {
        source.source_id: {section.block_id for section in source.relevant_sections}
        for source in analysis.selected_sources
    }


def _ref_valid(reference: SourceReference, allowed: dict[UUID, set[UUID]]) -> bool:
    if reference.source_id not in allowed:
        return False
    if reference.block_id is None:
        return True
    return reference.block_id in allowed[reference.source_id]


def _filter_valid_refs(
    references: list[SourceReference], analysis: SourceAnalysisSummary
) -> list[SourceReference]:
    allowed = _allowed_blocks(analysis)
    valid = [ref for ref in references if _ref_valid(ref, allowed)]
    return _dedupe(valid, key=lambda ref: (ref.source_id, ref.block_id))


def _all_refs(analysis: SourceAnalysisSummary) -> list[SourceReference]:
    refs: list[SourceReference] = []
    for source in analysis.selected_sources:
        for section in source.relevant_sections:
            refs.append(source_references_from_excerpt(source.source_id, section))
    return refs


def _ref_text(reference: SourceReference, analysis: SourceAnalysisSummary) -> str:
    for source in analysis.selected_sources:
        if source.source_id != reference.source_id:
            continue
        for section in source.relevant_sections:
            if section.block_id == reference.block_id:
                return " ".join([*section.heading_path, section.excerpt])
    return reference.locator or ""


def _general_refs(analysis: SourceAnalysisSummary, limit: int = 2) -> list[SourceReference]:
    refs: list[SourceReference] = []
    for source in analysis.selected_sources:
        for section in source.relevant_sections[:2]:
            refs.append(source_references_from_excerpt(source.source_id, section))
            if len(refs) >= limit:
                return refs
    return refs


def _fill_missing_refs(
    sections: list[PlanSection], analysis: SourceAnalysisSummary
) -> list[PlanSection]:
    all_refs = _all_refs(analysis)
    if not all_refs:
        return sections
    ref_texts = {(ref.source_id, ref.block_id): _ref_text(ref, analysis) for ref in all_refs}
    updated: list[PlanSection] = []
    for section in sections:
        refs = list(section.source_references)
        if not refs:
            section_text = " ".join(
                [
                    section.section_id,
                    section.title,
                    section.description,
                    *section.required_content,
                    *section.expected_content_types,
                ]
            )
            section_tokens = _tokens_for(section_text)
            scored = sorted(
                all_refs,
                key=lambda ref: (
                    -len(section_tokens & _tokens_for(ref_texts[(ref.source_id, ref.block_id)])),
                    str(ref.source_id),
                    str(ref.block_id),
                ),
            )
            if (
                scored
                and len(
                    section_tokens
                    & _tokens_for(ref_texts[(scored[0].source_id, scored[0].block_id)])
                )
                > 0
            ):
                refs = scored[:2]
            else:
                refs = scored[:1]
        updated.append(
            section.model_copy(
                update={"source_references": _dedupe(refs, key=lambda r: (r.source_id, r.block_id))}
            )
        )

    # Ensure each selected source contributes at least one reference when possible.
    referenced_sources = {ref.source_id for section in updated for ref in section.source_references}
    for source in analysis.selected_sources:
        if source.source_id in referenced_sources or not source.relevant_sections:
            continue
        ref = source_references_from_excerpt(source.source_id, source.relevant_sections[0])
        target_index = 0
        required_indices = [i for i, s in enumerate(updated) if s.required]
        if required_indices:
            target_index = min(required_indices, key=lambda i: len(updated[i].source_references))
        section = updated[target_index]
        if not any(
            existing.source_id == ref.source_id and existing.block_id == ref.block_id
            for existing in section.source_references
        ):
            updated[target_index] = section.model_copy(
                update={
                    "source_references": [
                        *section.source_references,
                        ref,
                    ][:20]
                }
            )
            referenced_sources.add(source.source_id)
    return updated


def _section_template(spec_section: SectionSpec, required: bool) -> PlanSection:
    return PlanSection(
        section_id=spec_section.section_id,
        title=spec_section.title,
        description=spec_section.description,
        required=required,
        required_content=list(spec_section.required_content),
        expected_content_types=list(spec_section.expected_content_types),
    )


def _select_section_specs(
    spec: DocumentTypeSpec,
    request_text: str,
    analysis: SourceAnalysisSummary,
) -> list[tuple[SectionSpec, bool]]:
    evidence_tokens = _tokens_for(request_text + " " + evidence_text_from_analysis(analysis))
    selected: list[tuple[SectionSpec, bool]] = [
        (section, True) for section in spec.required_sections
    ]
    for section in spec.optional_sections:
        section_tokens = _tokens_for(
            " ".join(
                [
                    section.section_id,
                    section.title,
                    section.description,
                    *section.required_content,
                ]
            )
        )
        if evidence_tokens & section_tokens:
            selected.append((section, False))
    return selected


def _attach_conflict_sections(
    analysis: SourceAnalysisSummary, sections: list[PlanSection]
) -> SourceAnalysisSummary:
    if not analysis.conflicts:
        return analysis
    required_sections = [s for s in sections if s.required] or sections
    updated_conflicts = []
    for conflict in analysis.conflicts:
        attribute_tokens = _tokens_for(conflict.attribute.replace("_", " "))
        matches: list[str] = []
        for section in sections:
            section_tokens = _tokens_for(
                " ".join(
                    [
                        section.section_id,
                        section.title,
                        section.description,
                        *section.required_content,
                    ]
                )
            )
            if attribute_tokens & section_tokens:
                matches.append(section.section_id)
        if not matches:
            matches = [required_sections[0].section_id]
        updated_conflicts.append(conflict.model_copy(update={"affected_section_ids": matches[:3]}))
    return analysis.model_copy(update={"conflicts": updated_conflicts})


def _diagram_target_section(
    spec: DocumentTypeSpec,
    sections: list[PlanSection],
    diagram_type: DiagramType,
) -> str:
    section_ids = [section.section_id for section in sections]
    for preferred in _DIAGRAM_SECTION_PREFS.get(diagram_type, []):
        if preferred in section_ids:
            return preferred
    keywords = diagram_type.replace("_", " ")
    for section in sections:
        haystack = f"{section.section_id} {section.title}".lower()
        if keywords in haystack or any(
            token in haystack for token in keywords.split() if len(token) > 3
        ):
            return section.section_id
    return sections[0].section_id


def build_diagram_suggestions(
    spec: DocumentTypeSpec,
    config: PlanConfiguration,
    sections: list[PlanSection],
    analysis: SourceAnalysisSummary,
    *,
    detected_text: str | None = None,
    provider_diagrams: list[ProviderDiagramDraft] | None = None,
) -> list[DiagramSuggestion]:
    if config.diagram_preference == "none" or not sections:
        return []
    section_map = {section.section_id: section for section in sections}
    generic_refs = _general_refs(analysis)
    user_types: list[DiagramType] = list(config.requested_diagram_types)
    if detected_text:
        for diagram_type in detect_requested_diagrams(detected_text):
            if diagram_type not in user_types:
                user_types.append(diagram_type)
    templates = {template.diagram_type: template for template in spec.suggested_diagrams}
    result: list[DiagramSuggestion] = []

    def refs_for(section_id: str) -> list[SourceReference]:
        section = section_map.get(section_id)
        refs = section.source_references[:2] if section else []
        return refs or generic_refs

    for diagram_type in user_types:
        template = templates.get(diagram_type)
        if template and template.section_id in section_map:
            section_id = template.section_id
            title = template.title
            concepts = list(template.concepts)
        else:
            section_id = _diagram_target_section(spec, sections, diagram_type)
            title = f"{_DIAGRAM_LABELS.get(diagram_type, 'System')} Diagram"
            concepts = list(_DIAGRAM_CONCEPTS.get(diagram_type, []))
        result.append(
            DiagramSuggestion(
                diagram_type=diagram_type,
                title=title,
                section_id=section_id,
                concepts=concepts,
                rationale="Explicitly requested by the user.",
                required_source_references=refs_for(section_id),
                origin="user_requested",
            )
        )

    if config.diagram_preference == "auto":
        for template in spec.suggested_diagrams:
            if template.diagram_type in user_types:
                continue
            if template.section_id not in section_map:
                continue
            result.append(
                DiagramSuggestion(
                    diagram_type=template.diagram_type,
                    title=template.title,
                    section_id=template.section_id,
                    concepts=list(template.concepts),
                    rationale=template.rationale,
                    required_source_references=refs_for(template.section_id),
                    origin="auto_suggested",
                )
            )

    if provider_diagrams:
        by_type = {diagram.diagram_type: index for index, diagram in enumerate(result)}
        for proposed in provider_diagrams:
            if config.diagram_preference == "requested" and proposed.diagram_type not in user_types:
                continue
            section_id = (
                proposed.section_id
                if proposed.section_id in section_map
                else _diagram_target_section(spec, sections, proposed.diagram_type)
            )
            origin: Literal["user_requested", "auto_suggested"] = (
                "user_requested" if proposed.diagram_type in user_types else "auto_suggested"
            )
            suggestion = DiagramSuggestion(
                diagram_type=proposed.diagram_type,
                title=proposed.title,
                section_id=section_id,
                concepts=list(proposed.concepts)
                or list(_DIAGRAM_CONCEPTS.get(proposed.diagram_type, [])),
                rationale=proposed.rationale,
                required_source_references=refs_for(section_id),
                origin=origin,
            )
            if proposed.diagram_type in by_type:
                existing = result[by_type[proposed.diagram_type]]
                if existing.origin == "user_requested":
                    suggestion = suggestion.model_copy(
                        update={
                            "origin": "user_requested",
                            "section_id": existing.section_id,
                            "required_source_references": existing.required_source_references,
                        }
                    )
                else:
                    suggestion = suggestion.model_copy(
                        update={
                            "origin": "auto_suggested",
                            "section_id": existing.section_id,
                            "required_source_references": existing.required_source_references,
                        }
                    )
                result[by_type[proposed.diagram_type]] = suggestion
            else:
                result.append(suggestion)
                by_type[proposed.diagram_type] = len(result) - 1

    return _dedupe(result, key=lambda diagram: diagram.diagram_type)


def _validation_rules(spec: DocumentTypeSpec) -> list[ValidationRule]:
    rules = list(spec.validation_rules())
    rules.extend(
        [
            ValidationRule(
                rule_id="stable_section_ids",
                description="Every section must have a unique, stable snake_case identifier.",
                severity="error",
            ),
            ValidationRule(
                rule_id="required_sections_present",
                description=(
                    "All required sections for the document type must be present: "
                    + ", ".join(spec.required_section_ids())
                    + "."
                ),
                severity="error",
            ),
            ValidationRule(
                rule_id="source_reference_integrity",
                description=(
                    "Source references must point to source/block IDs present in the "
                    "selected source context."
                ),
                severity="error",
            ),
            ValidationRule(
                rule_id="source_grounding",
                description=(
                    "When source grounding is required and sources are selected, each "
                    "required section must include at least one valid source reference."
                ),
                severity="error",
            ),
            ValidationRule(
                rule_id="unresolved_information",
                description=(
                    "Missing information, source conflicts and clarification questions "
                    "are reported as validation warnings before approval."
                ),
                severity="warning",
            ),
        ]
    )
    return rules


def _sync_external_research_missing(
    items: list[MissingInfoItem], config: PlanConfiguration
) -> list[MissingInfoItem]:
    item_id = "missing_external_research_not_performed"
    filtered = [item for item in items if item.item_id != item_id]
    if not config.external_research_enabled:
        return filtered
    filtered.append(
        MissingInfoItem(
            item_id=item_id,
            description=(
                "External research is enabled in configuration, but Phase 3 does not "
                "perform external research calls; the plan relies on provided sources and "
                "the request."
            ),
            category="research",
            impact="External evidence may be absent from the eventual document.",
            blocking=False,
        )
    )
    return filtered


def _merge_assumptions(
    deterministic: list[Assumption],
    provider_draft: ProviderPlanDraft,
) -> list[Assumption]:
    result = list(deterministic)
    existing = {item.statement.strip().casefold() for item in result}
    for item in provider_draft.assumptions:
        key = item.statement.strip().casefold()
        if key in existing:
            continue
        existing.add(key)
        result.append(
            Assumption(
                statement=item.statement,
                rationale=item.rationale,
                origin="provider",
            )
        )
    return result


def _merge_missing_information(
    deterministic: list[MissingInfoItem],
    provider_draft: ProviderPlanDraft,
    *,
    usable_source_count: int,
    final_task: str,
    request_text: str,
    clarification_questions: list[str],
) -> tuple[list[MissingInfoItem], list[str]]:
    result = list(deterministic)
    descriptions = {item.description.strip().casefold() for item in result}
    ids = {item.item_id for item in result}

    if (
        requires_source_material(request_text, final_task)
        and usable_source_count == 0
        and not any(item.category == "source" and item.blocking for item in result)
    ):
        question = (
            "Please attach or select at least one extracted source document before "
            "approving a source-based plan."
        )
        item = MissingInfoItem(
            item_id="missing_source_material",
            description=(
                "The request requires source material, but no usable extracted sources "
                "are available in the plan context."
            ),
            category="source",
            impact="The plan cannot be grounded in requested source documents.",
            blocking=True,
            clarification_question=question,
        )
        result.append(item)
        ids.add(item.item_id)
        clarification_questions.append(question)

    for proposed in provider_draft.missing_information:
        key = proposed.description.strip().casefold()
        if key in descriptions:
            continue
        descriptions.add(key)
        base_id = _item_id("provider", proposed.description)
        item_id = base_id
        suffix = 2
        while item_id in ids:
            item_id = f"{base_id[:76]}_{suffix}"
            suffix += 1
        ids.add(item_id)
        result.append(
            MissingInfoItem(
                item_id=item_id,
                description=proposed.description,
                category="document_content",
                impact=proposed.impact,
                blocking=proposed.blocking,
                clarification_question=proposed.clarification_question,
            )
        )
        if proposed.blocking:
            question = proposed.clarification_question or (
                f"Please clarify the blocking missing information: {proposed.description}"
            )
            clarification_questions.append(question)
    return result, _dedupe_strings(clarification_questions)


def _merge_sections(
    draft: ProviderPlanDraft,
    heuristic_sections: list[PlanSection],
    final_spec: DocumentTypeSpec,
    analysis: SourceAnalysisSummary,
    request_text: str,
) -> list[PlanSection]:
    heuristic_by_id = {section.section_id: section for section in heuristic_sections}
    target_specs = _select_section_specs(final_spec, request_text, analysis)
    required_ids = set(final_spec.required_section_ids())
    target_ids = {section.section_id for section, _ in target_specs}

    draft_by_id: dict[str, ProviderSectionDraft] = {}
    draft_by_slug: dict[str, ProviderSectionDraft] = {}
    for proposed in draft.sections:
        if proposed.section_id is not None and proposed.section_id in draft_by_id:
            raise ProviderError(
                "schema_validation_error",
                "The planning provider returned duplicate section identifiers.",
                retryable=False,
            )
        key = proposed.section_id or _slugify(proposed.title)
        if key in draft_by_id:
            raise ProviderError(
                "schema_validation_error",
                "The planning provider returned conflicting section identifiers.",
                retryable=False,
            )
        draft_by_id[key] = proposed
        slug = _slugify(proposed.title)
        draft_by_slug.setdefault(slug, proposed)

    merged: list[PlanSection] = []
    used_provider_ids: set[int] = set()
    for spec_section, is_required in target_specs:
        template = heuristic_by_id.get(spec_section.section_id) or _section_template(
            spec_section, spec_section.section_id in required_ids
        )
        proposed = draft_by_id.get(spec_section.section_id)
        if proposed is None:
            proposed = draft_by_slug.get(_slugify(spec_section.title))
        if proposed is not None:
            used_provider_ids.add(id(proposed))
            refs = _filter_valid_refs(proposed.source_references, analysis)
            if not refs:
                refs = list(template.source_references)
            section = PlanSection(
                section_id=spec_section.section_id,
                title=proposed.title,
                description=proposed.description,
                required=spec_section.section_id in required_ids,
                required_content=proposed.required_content or template.required_content,
                expected_content_types=(
                    proposed.expected_content_types or template.expected_content_types
                ),
                source_references=refs,
            )
        else:
            section = template.model_copy(
                update={"required": spec_section.section_id in required_ids}
            )
        merged.append(section)

    known_ids = {section.section_id for section in merged}
    for proposed in draft.sections:
        if id(proposed) in used_provider_ids:
            continue
        candidate_id = (
            proposed.section_id
            if proposed.section_id and _SOURCE_REF_RE.fullmatch(proposed.section_id)
            else _slugify(proposed.title)
        )
        candidate_id = _slugify(candidate_id)
        if candidate_id in known_ids or candidate_id in target_ids:
            raise ProviderError(
                "schema_validation_error",
                "The planning provider returned a conflicting custom section identifier.",
                retryable=False,
            )
        known_ids.add(candidate_id)
        merged.append(
            PlanSection(
                section_id=candidate_id,
                title=proposed.title,
                description=proposed.description,
                required=proposed.required,
                required_content=list(proposed.required_content),
                expected_content_types=list(proposed.expected_content_types),
                source_references=_filter_valid_refs(proposed.source_references, analysis),
            )
        )

    return _fill_missing_refs(merged, analysis)


def _source_facts(analysis: SourceAnalysisSummary) -> list[SourceSupportedFact]:
    facts: list[SourceSupportedFact] = []
    for source in analysis.selected_sources:
        for section in source.relevant_sections:
            if len(facts) >= 12:
                return facts
            facts.append(
                SourceSupportedFact(
                    statement=section.excerpt[:1000],
                    source_id=source.source_id,
                    block_id=section.block_id,
                )
            )
    return facts


def _provider_payload(
    request: PlanCreateRequest,
    config: PlanConfiguration,
    spec: DocumentTypeSpec,
    analysis: SourceAnalysisSummary,
    deterministic_assumptions: list[Assumption],
    deterministic_missing: list[MissingInfoItem],
    heuristic_draft: ProviderPlanDraft,
) -> dict[str, Any]:
    request_text = request.request_text
    if len(request_text) > 6000:
        request_text = request_text[:5999] + "…"
    source_context = []
    for source in analysis.selected_sources:
        source_context.append(
            {
                "source_id": str(source.source_id),
                "display_name": source.display_name,
                "source_type": source.source_type,
                "extraction_status": source.extraction_status,
                "excerpts": [
                    {
                        "block_id": str(section.block_id),
                        "block_type": section.block_type,
                        "heading_path": section.heading_path,
                        "excerpt": section.excerpt,
                    }
                    for section in source.relevant_sections
                ],
            }
        )
    return {
        "task": "classify_and_plan",
        "request": {
            "text": request_text,
            "configuration": config.model_dump(mode="json"),
        },
        "document_type": {
            "identifier": spec.identifier,
            "display_name": spec.display_name,
            "description": spec.description,
            "intended_audience": spec.intended_audience,
            "required_sections": [
                section.model_dump(mode="json") for section in spec.required_sections
            ],
            "optional_sections": [
                section.model_dump(mode="json") for section in spec.optional_sections
            ],
            "validation_requirements": spec.validation_requirements,
        },
        "source_context": source_context,
        "known_conflicts": [conflict.model_dump(mode="json") for conflict in analysis.conflicts],
        "known_missing_information": [
            item.model_dump(mode="json") for item in deterministic_missing
        ],
        "known_assumptions": [item.model_dump(mode="json") for item in deterministic_assumptions],
        "heuristic_draft": heuristic_draft.model_dump(mode="json"),
    }


def initial_status(content: DocumentPlanContent) -> PlanStatus:
    if content.clarification_questions or any(
        item.blocking for item in content.missing_information
    ):
        return "needs_clarification"
    return "draft"


async def build_plan(
    request: PlanCreateRequest,
    *,
    provider: PlanningProvider,
    source_snapshots: list[SourceSnapshot] | None = None,
    selection_mode: Literal["auto", "explicit", "none"] = "auto",
    excluded_source_ids: list[UUID] | None = None,
    limits: PlanningLimits | None = None,
    registry: DocumentTypeRegistry | None = None,
) -> PlanBuildResult:
    registry = registry or get_document_type_registry()
    limits = limits or PlanningLimits()
    snapshots = source_snapshots or []

    decision: ClassificationDecision = classify_request(
        request.request_text,
        task_type=request.task_type,
        document_type=request.document_type,
        registry=registry,
    )
    spec = registry.get(decision.document_type)

    config = PlanConfiguration(
        audience=request.audience or spec.intended_audience,
        detail_level=request.detail_level or "standard",
        tone=request.tone or "professional",
        language=request.language,
        document_type=decision.document_type,
        output_format=request.output_format,
        citation_required=request.citation_required,
        diagram_preference=request.diagram_preference,
        requested_diagram_types=list(
            dict.fromkeys(
                [
                    *request.requested_diagram_types,
                    *detect_requested_diagrams(request.request_text),
                ]
            )
        ),
        source_grounding_required=request.source_grounding_required,
        external_research_enabled=request.external_research_enabled,
        creation_spec=request.creation_spec or DocumentCreationSpec(),
    )

    excluded = list(excluded_source_ids or [])
    if selection_mode == "auto":
        selected_sources, auto_excluded = rank_sources(
            request.request_text, spec, snapshots, limit=limits.max_sources
        )
        excluded.extend(auto_excluded)
    else:
        selected_sources = list(snapshots)
    excluded = list(dict.fromkeys(excluded))

    analysis = analyze_sources(
        request.request_text,
        spec,
        selected_sources,
        max_blocks_per_source=limits.max_blocks_per_source,
        max_block_chars=limits.max_block_chars,
        max_context_chars=limits.max_context_chars,
        excluded_source_ids=excluded,
    )
    usable_source_count = len(
        [source for source in analysis.selected_sources if source.relevant_sections]
    )

    section_specs = _select_section_specs(spec, request.request_text, analysis)
    heuristic_sections = [
        _section_template(section_spec, is_required) for section_spec, is_required in section_specs
    ]
    heuristic_sections = _fill_missing_refs(heuristic_sections, analysis)
    analysis = _attach_conflict_sections(analysis, heuristic_sections)

    assumptions = _configuration_assumptions(request, spec)

    evidence_text = request.request_text + "\n" + evidence_text_from_analysis(analysis)
    missing_info = detect_document_missing_information(spec, evidence_text)
    clarification_questions = list(decision.clarification_questions)

    if (
        requires_source_material(request.request_text, decision.task_type)
        and usable_source_count == 0
    ):
        question = (
            "Please attach or select at least one extracted source document before "
            "approving a source-based plan."
        )
        missing_info.insert(
            0,
            MissingInfoItem(
                item_id="missing_source_material",
                description=(
                    "The request requires source material, but no usable extracted sources "
                    "are available in the plan context."
                ),
                category="source",
                impact="The plan cannot be grounded in requested source documents.",
                blocking=True,
                clarification_question=question,
            ),
        )
        clarification_questions.append(question)
    elif not analysis.selected_sources and config.source_grounding_required:
        missing_info.append(
            MissingInfoItem(
                item_id="missing_optional_sources",
                description=(
                    "No project sources were selected; the plan relies on the request "
                    "text and explicit assumptions."
                ),
                category="source",
                impact="There is no source evidence to verify project-specific claims.",
                blocking=False,
            )
        )

    for conflict in analysis.conflicts:
        missing_info.append(
            MissingInfoItem(
                item_id=_item_id("conflict", conflict.conflict_id),
                description=f"{conflict.description} Confirm the authoritative statement.",
                category="conflict",
                impact="Conflicting source statements could produce inconsistent content.",
                blocking=False,
                clarification_question=(
                    f"Which source is authoritative for {conflict.attribute.replace('_', ' ')}?"
                ),
                related_section_ids=list(conflict.affected_section_ids),
                source_references=[
                    SourceReference(source_id=statement.source_id, block_id=statement.block_id)
                    for statement in conflict.statements[:3]
                ],
            )
        )
    missing_info = _sync_external_research_missing(missing_info, config)
    clarification_questions = _dedupe_strings(clarification_questions)

    heuristic_diagrams = build_diagram_suggestions(
        spec, config, heuristic_sections, analysis, detected_text=request.request_text
    )
    heuristic_draft = ProviderPlanDraft(
        task_type=decision.task_type,
        document_type=decision.document_type,
        title=_derive_title(request.title, spec, request.request_text),
        executive_summary=_executive_summary(
            spec,
            analysis,
            heuristic_sections,
            len(missing_info),
            len(analysis.conflicts),
            request.request_text,
        ),
        sections=[
            ProviderSectionDraft(
                section_id=section.section_id,
                title=section.title,
                description=section.description,
                required=section.required,
                required_content=list(section.required_content),
                expected_content_types=list(section.expected_content_types),
                source_references=list(section.source_references),
            )
            for section in heuristic_sections
        ],
        suggested_diagrams=[
            ProviderDiagramDraft(
                diagram_type=diagram.diagram_type,
                title=diagram.title,
                section_id=diagram.section_id,
                concepts=list(diagram.concepts),
                rationale=diagram.rationale,
            )
            for diagram in heuristic_diagrams
        ],
    )

    payload = _provider_payload(
        request,
        config,
        spec,
        analysis,
        assumptions,
        missing_info,
        heuristic_draft,
    )
    response = await provider.complete(
        StructuredRequest(
            task="classify_and_plan",
            system_prompt=PLANNING_SYSTEM_PROMPT,
            payload=payload,
            response_model=ProviderPlanDraft,
        )
    )
    if not isinstance(response.data, ProviderPlanDraft):
        try:
            provider_draft = ProviderPlanDraft.model_validate(response.data)
        except ValidationError as exc:
            raise ProviderError(
                "schema_validation_error",
                "The planning response did not match the required schema.",
                retryable=False,
                attempts=response.attempts,
            ) from exc
    else:
        provider_draft = response.data

    final_task = provider_draft.task_type or decision.task_type
    final_doc_type = provider_draft.document_type or decision.document_type
    if not registry.has(final_doc_type):
        raise ProviderError(
            "schema_validation_error",
            "The planning provider returned an unsupported document type.",
            retryable=False,
            attempts=response.attempts,
        )
    final_spec = registry.get(final_doc_type)
    config = config.model_copy(update={"document_type": final_doc_type})
    if final_doc_type != decision.document_type:
        evidence_text = request.request_text + "\n" + evidence_text_from_analysis(analysis)
        missing_info = [
            item for item in missing_info if item.category != "document_content"
        ] + detect_document_missing_information(final_spec, evidence_text)

    final_sections = _merge_sections(
        provider_draft, heuristic_sections, final_spec, analysis, request.request_text
    )
    final_diagrams = build_diagram_suggestions(
        final_spec,
        config,
        final_sections,
        analysis,
        detected_text=request.request_text,
        provider_diagrams=provider_draft.suggested_diagrams or None,
    )
    merged_missing, clarification_questions = _merge_missing_information(
        missing_info,
        provider_draft,
        usable_source_count=usable_source_count,
        final_task=final_task,
        request_text=request.request_text,
        clarification_questions=clarification_questions,
    )
    merged_missing = _sync_external_research_missing(merged_missing, config)
    merged_assumptions = _merge_assumptions(assumptions, provider_draft)

    task_reason = decision.task_reason
    if final_task != decision.task_type:
        task_reason = f"{task_reason} Refined by {response.provider} provider: {final_task}."
    doc_reason = decision.document_type_reason
    if final_doc_type != decision.document_type:
        doc_reason = f"{doc_reason} Refined by {response.provider} provider: {final_doc_type}."

    try:
        content = DocumentPlanContent(
            task_type=final_task,
            document_type=final_doc_type,
            title=provider_draft.title,
            executive_summary=provider_draft.executive_summary,
            target_audience=config.audience,
            detail_level=config.detail_level,
            configuration=config,
            sections=final_sections,
            expected_output_format=config.output_format,
            suggested_diagrams=final_diagrams,
            missing_information=merged_missing,
            assumptions=merged_assumptions,
            information_provenance=InformationProvenance(
                user_supplied=_extract_user_facts(request),
                source_supported=_source_facts(analysis),
            ),
            source_analysis=analysis,
            validation_rules=_validation_rules(final_spec),
            clarification_questions=clarification_questions,
            classification=ClassificationSummary(
                task_reason=task_reason,
                document_type_reason=doc_reason,
                ambiguous=decision.ambiguous,
            ),
        )
    except ValidationError as exc:
        raise ProviderError(
            "schema_validation_error",
            "The assembled planning response did not match the required schema.",
            retryable=False,
            attempts=response.attempts,
        ) from exc

    return PlanBuildResult(
        content=content,
        status=initial_status(content),
        provider=response.provider,
        model=response.model,
        attempts=response.attempts,
    )


def _rebuild_sections_for_doc_type(
    content: DocumentPlanContent,
    spec: DocumentTypeSpec,
    config: PlanConfiguration,
) -> list[PlanSection]:
    old_by_id = {section.section_id: section for section in content.sections}
    required_ids = set(spec.required_section_ids())
    specs = spec.required_sections + [
        optional for optional in spec.optional_sections if optional.section_id in old_by_id
    ]
    sections: list[PlanSection] = []
    for spec_section in specs:
        section = _section_template(spec_section, spec_section.section_id in required_ids)
        old = old_by_id.get(spec_section.section_id)
        if old is not None:
            section = section.model_copy(
                update={
                    "source_references": _filter_valid_refs(
                        old.source_references, content.source_analysis
                    )
                }
            )
        sections.append(section)
    return _fill_missing_refs(sections, content.source_analysis)


def _refresh_document_content_missing(
    content: DocumentPlanContent,
    spec: DocumentTypeSpec,
) -> list[MissingInfoItem]:
    # Keep source/conflict/research/provider items; remove stale registry checks.
    preserved = [
        item
        for item in content.missing_information
        if item.category != "document_content"
        or not item.item_id.startswith("missing_")
        or item.item_id in {"missing_source_material", "missing_optional_sources"}
    ]
    evidence_parts = [item.statement for item in content.information_provenance.user_supplied]
    evidence_parts.append(evidence_text_from_analysis(content.source_analysis))
    evidence = "\n".join(evidence_parts)
    checks = detect_document_missing_information(spec, evidence)
    descriptions = {item.description.strip().casefold() for item in preserved}
    result = list(preserved)
    for item in checks:
        key = item.description.strip().casefold()
        if key in descriptions:
            continue
        descriptions.add(key)
        result.append(item)
    return result


def apply_config_update(
    content: DocumentPlanContent,
    update: PlanConfigUpdate,
    *,
    registry: DocumentTypeRegistry | None = None,
) -> DocumentPlanContent:
    registry = registry or get_document_type_registry()
    patch = update.model_dump(exclude_unset=True)
    if any(value is None for value in patch.values()):
        raise PlanningError(
            "invalid_configuration",
            "Configuration field values cannot be null.",
            status_code=422,
        )
    data = content.configuration.model_dump()
    data.update(patch)
    try:
        config = PlanConfiguration.model_validate(data)
    except ValidationError as exc:
        raise PlanningError(
            "invalid_configuration", "Plan configuration is invalid.", status_code=422
        ) from exc
    spec = registry.get(config.document_type)

    field_assumption_prefixes = {
        "audience": "Target audience defaulted",
        "detail_level": "Detail level defaulted",
        "tone": "Tone defaulted",
        "language": "Language defaulted",
    }
    replaced_prefixes = [
        prefix for field, prefix in field_assumption_prefixes.items() if field in patch
    ]
    assumptions = [
        item
        for item in content.assumptions
        if not (
            item.origin == "configuration_default"
            and any(item.statement.startswith(prefix) for prefix in replaced_prefixes)
        )
    ]
    doc_type_changed = config.document_type != content.document_type
    sections = content.sections
    diagrams = content.suggested_diagrams
    if doc_type_changed:
        sections = _rebuild_sections_for_doc_type(content, spec, config)
        diagrams = build_diagram_suggestions(spec, config, sections, content.source_analysis)
    elif {"diagram_preference", "requested_diagram_types"} & set(patch):
        diagrams = build_diagram_suggestions(spec, config, sections, content.source_analysis)

    missing = list(content.missing_information)
    if doc_type_changed:
        missing = _refresh_document_content_missing(content, spec)
    missing = _sync_external_research_missing(missing, config)
    validation_rules = _validation_rules(spec)
    classification = content.classification
    clarification_questions = list(content.clarification_questions)
    if doc_type_changed:
        classification = classification.model_copy(
            update={
                "document_type_reason": (
                    f"{classification.document_type_reason} Document type changed to "
                    f"{config.document_type} via plan configuration update."
                )
            }
        )
    if "document_type" in patch and content.classification.ambiguous:
        ambiguity_markers = (
            "multiple document types match",
            "which document type should be produced",
            "what type of document and scope",
        )
        clarification_questions = [
            question
            for question in clarification_questions
            if not any(marker in question.lower() for marker in ambiguity_markers)
        ]
        classification = classification.model_copy(update={"ambiguous": False})

    payload = content.model_dump()
    payload.update(
        {
            "document_type": config.document_type,
            "target_audience": config.audience,
            "detail_level": config.detail_level,
            "configuration": config.model_dump(),
            "sections": [section.model_dump() for section in sections],
            "suggested_diagrams": [diagram.model_dump() for diagram in diagrams],
            "expected_output_format": config.output_format,
            "missing_information": [item.model_dump() for item in missing],
            "assumptions": [item.model_dump() for item in assumptions],
            "validation_rules": [rule.model_dump() for rule in validation_rules],
            "clarification_questions": clarification_questions,
            "classification": classification.model_dump(),
        }
    )
    try:
        return DocumentPlanContent.model_validate(payload)
    except ValidationError as exc:
        raise PlanningError(
            "invalid_configuration",
            "The configuration update produced an invalid plan.",
            status_code=422,
        ) from exc


def apply_sections_update(
    content: DocumentPlanContent,
    update: PlanSectionsUpdate,
) -> DocumentPlanContent:
    payload = content.model_dump()
    payload["sections"] = [section.model_dump() for section in update.sections]
    if update.title is not None:
        payload["title"] = update.title
    if update.executive_summary is not None:
        payload["executive_summary"] = update.executive_summary
    if update.suggested_diagrams is not None:
        payload["suggested_diagrams"] = [
            diagram.model_dump() for diagram in update.suggested_diagrams
        ]
    try:
        return DocumentPlanContent.model_validate(payload)
    except ValidationError as exc:
        raise PlanningError(
            "invalid_plan_sections",
            "The section update produced an invalid plan.",
            status_code=422,
        ) from exc


def snapshot_from_content(
    *,
    plan_id: UUID,
    project_id: UUID,
    content: DocumentPlanContent,
    status: PlanStatus,
    current_revision: int,
    provider: str | None,
    model: str | None,
    created_at: Any,
    updated_at: Any,
) -> dict[str, Any]:
    payload = content.model_dump(mode="json")
    payload.update(
        {
            "plan_id": str(plan_id),
            "project_id": str(project_id),
            "status": status,
            "current_revision": current_revision,
            "provider": provider,
            "model": model,
            "created_at": created_at.isoformat()
            if hasattr(created_at, "isoformat")
            else created_at,
            "updated_at": updated_at.isoformat()
            if hasattr(updated_at, "isoformat")
            else updated_at,
        }
    )
    return payload
