"""Plan validation rules used before approval and via the validation API."""

from uuid import UUID

from app.planning.registry import DocumentTypeRegistry, get_document_type_registry
from app.planning.schemas import (
    DocumentPlanContent,
    ValidationIssue,
    ValidationResponse,
)


def _source_block_map(content: DocumentPlanContent) -> dict[UUID, set[UUID]]:
    mapping: dict[UUID, set[UUID]] = {}
    for source in content.source_analysis.selected_sources:
        mapping[source.source_id] = {section.block_id for section in source.relevant_sections}
    return mapping


def _ref_is_valid(source_id: UUID, block_id: UUID | None, allowed: dict[UUID, set[UUID]]) -> bool:
    if source_id not in allowed:
        return False
    if block_id is None:
        return True
    return block_id in allowed[source_id]


def validate_plan_content(
    content: DocumentPlanContent,
    *,
    registry: DocumentTypeRegistry | None = None,
) -> list[ValidationIssue]:
    registry = registry or get_document_type_registry()
    issues: list[ValidationIssue] = []
    allowed = _source_block_map(content)

    spec = registry.get(content.document_type) if registry.has(content.document_type) else None
    if spec is None:
        issues.append(
            ValidationIssue(
                code="unknown_document_type",
                message=f"Document type {content.document_type!r} is not registered.",
                severity="error",
            )
        )

    seen: set[str] = set()
    for section in content.sections:
        if section.section_id in seen:
            issues.append(
                ValidationIssue(
                    code="duplicate_section_id",
                    message=f"Section identifier {section.section_id!r} is duplicated.",
                    severity="error",
                    section_id=section.section_id,
                )
            )
        seen.add(section.section_id)

    if spec is not None:
        section_by_id = {section.section_id: section for section in content.sections}
        for required_id in spec.required_section_ids():
            if required_id not in section_by_id:
                issues.append(
                    ValidationIssue(
                        code="missing_required_section",
                        message=(f"Required section {required_id!r} is missing from the plan."),
                        severity="error",
                        section_id=required_id,
                    )
                )

    # Section and diagram source reference integrity.
    for section in content.sections:
        valid_ref_count = 0
        for reference in section.source_references:
            if _ref_is_valid(reference.source_id, reference.block_id, allowed):
                valid_ref_count += 1
            else:
                issues.append(
                    ValidationIssue(
                        code="invalid_source_reference",
                        message=(
                            f"Section {section.section_id!r} references a source or block "
                            "that is not in the selected source context."
                        ),
                        severity="error",
                        section_id=section.section_id,
                        source_id=reference.source_id,
                    )
                )
        if (
            content.configuration.source_grounding_required
            and spec is not None
            and section.section_id in set(spec.required_section_ids())
            and any(allowed.values())
            and valid_ref_count == 0
        ):
            issues.append(
                ValidationIssue(
                    code="missing_section_source_references",
                    message=(
                        f"Required section {section.section_id!r} has no valid source "
                        "references while source grounding is required."
                    ),
                    severity="error",
                    section_id=section.section_id,
                )
            )

    for diagram in content.suggested_diagrams:
        if diagram.section_id not in seen:
            issues.append(
                ValidationIssue(
                    code="invalid_diagram_section",
                    message=(
                        f"Diagram {diagram.title!r} targets unknown section {diagram.section_id!r}."
                    ),
                    severity="error",
                    section_id=diagram.section_id,
                )
            )
        for reference in diagram.required_source_references:
            if not _ref_is_valid(reference.source_id, reference.block_id, allowed):
                issues.append(
                    ValidationIssue(
                        code="invalid_diagram_source_reference",
                        message=(
                            f"Diagram {diagram.title!r} references a source or block "
                            "that is not in the selected source context."
                        ),
                        severity="error",
                        section_id=diagram.section_id,
                        source_id=reference.source_id,
                    )
                )

    if content.configuration.diagram_preference == "none" and content.suggested_diagrams:
        issues.append(
            ValidationIssue(
                code="diagrams_disabled_but_present",
                message="Diagram preference is 'none' but diagram suggestions are present.",
                severity="warning",
            )
        )

    # Missing/blocking information and conflicts are reported as warnings unless
    # essential source material is absent, which blocks approval.
    for item in content.missing_information:
        if item.category == "source" and item.blocking:
            issues.append(
                ValidationIssue(
                    code="source_material_required",
                    message=item.description,
                    severity="error",
                )
            )
        else:
            issues.append(
                ValidationIssue(
                    code="missing_information",
                    message=item.description,
                    severity="warning",
                )
            )

    for conflict in content.source_analysis.conflicts:
        issues.append(
            ValidationIssue(
                code="source_conflict",
                message=conflict.description,
                severity="warning",
            )
        )

    if content.configuration.external_research_enabled:
        issues.append(
            ValidationIssue(
                code="external_research_not_implemented",
                message=(
                    "External research is enabled in the plan configuration, but Phase 3 "
                    "does not perform external research calls."
                ),
                severity="warning",
            )
        )

    if content.clarification_questions:
        issues.append(
            ValidationIssue(
                code="clarification_required",
                message=(
                    "The plan contains unresolved clarification questions that should be "
                    "reviewed before or during approval."
                ),
                severity="warning",
            )
        )

    return issues


def validate_plan(
    plan_id: UUID,
    content: DocumentPlanContent,
    *,
    registry: DocumentTypeRegistry | None = None,
) -> ValidationResponse:
    issues = validate_plan_content(content, registry=registry)
    errors = [issue for issue in issues if issue.severity == "error"]
    warnings = [issue for issue in issues if issue.severity == "warning"]
    return ValidationResponse(
        plan_id=plan_id,
        valid=not errors,
        errors=errors,
        warnings=warnings,
    )
