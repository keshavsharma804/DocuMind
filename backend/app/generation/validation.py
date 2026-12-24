"""Knowledge, section and canonical-document validation and metrics."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from app.generation.knowledge import (
    EvidenceIndex,
    citation_id_for,
    normalize_content,
)
from app.generation.schemas import (
    BulletListBlock,
    CalloutBlock,
    CanonicalDocument,
    CitationReferenceBlock,
    CodeBlock,
    ContentBlock,
    DiagramPlaceholderBlock,
    DocumentSection,
    DocumentValidationSummary,
    FormulaBlock,
    GenerationEffectiveOptions,
    GenerationValidationIssue,
    HeadingBlock,
    KnowledgeItem,
    NumberedListBlock,
    ParagraphBlock,
    PlanSection,
    QuoteBlock,
    SectionValidation,
    TableBlock,
    TokenUsage,
)
from app.planning.schemas import DocumentPlanContent
from app.planning.sources import _tokens

_DUPLICATE_MIN_CHARS = 40
_CITATION_ID_RE = re.compile(r"^cite_[a-f0-9]{16}$")


def iter_sections(sections: list[DocumentSection]) -> Iterator[DocumentSection]:
    for section in sections:
        yield section
        yield from iter_sections(section.subsections)


def section_blocks(section: DocumentSection) -> Iterator[ContentBlock]:
    yield from section.blocks
    for child in section.subsections:
        yield from section_blocks(child)


def block_text(block: ContentBlock) -> str:
    if isinstance(block, (ParagraphBlock, HeadingBlock, QuoteBlock)):
        return block.text
    if isinstance(block, (BulletListBlock, NumberedListBlock)):
        return "\n".join(block.items)
    if isinstance(block, TableBlock):
        rows = [" | ".join(block.headers)]
        rows.extend(" | ".join(row) for row in block.rows)
        return "\n".join(rows)
    if isinstance(block, CodeBlock):
        return block.code
    if isinstance(block, FormulaBlock):
        return " ".join(part for part in (block.expression, block.explanation) if part)
    if isinstance(block, CalloutBlock):
        return " ".join(part for part in (block.title, block.text) if part)
    if isinstance(block, CitationReferenceBlock):
        return block.label or " ".join(block.citation_ids)
    if isinstance(block, DiagramPlaceholderBlock):
        return " ".join([block.title, block.description, *block.concepts])
    return ""


def normalize_block_text(block: ContentBlock) -> str:
    return normalize_content(block_text(block))


def _add(
    issues: list[GenerationValidationIssue],
    code: str,
    message: str,
    *,
    severity: str = "error",
    section_id: str | None = None,
    block_id: str | None = None,
    item_id: str | None = None,
) -> None:
    issues.append(
        GenerationValidationIssue(
            code=code,
            message=message,
            severity=severity,  # type: ignore[arg-type]
            section_id=section_id,
            block_id=block_id,
            item_id=item_id,
        )
    )


def validate_knowledge_items(
    items: list[KnowledgeItem], index: EvidenceIndex
) -> list[GenerationValidationIssue]:
    """Verify final merged knowledge items keep valid evidence and provenance labels."""
    issues: list[GenerationValidationIssue] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for item in items:
        key = (item.item_type, item.claim_type, item.normalized_content)
        if key in seen_keys:
            _add(
                issues,
                "duplicate_knowledge_item",
                "Merged knowledge contains a duplicate typed claim.",
                item_id=item.item_id,
            )
        seen_keys.add(key)
        for ref in item.evidence_refs:
            if not index.has(ref.source_id, ref.block_id):
                _add(
                    issues,
                    "invalid_evidence_reference",
                    "Knowledge item references a source block outside the loaded sources.",
                    item_id=item.item_id,
                )
        if item.claim_type == "source_fact":
            if not item.evidence_refs:
                _add(
                    issues,
                    "unsupported_knowledge_item",
                    "A source fact has no supporting evidence reference.",
                    item_id=item.item_id,
                )
            elif item.verification_status not in {"verified", "conflicting"}:
                _add(
                    issues,
                    "invalid_verification_status",
                    "A source-backed fact has a non-source verification status.",
                    item_id=item.item_id,
                    severity="warning",
                )
        if item.claim_type == "assumption" and item.verification_status != "assumed":
            _add(
                issues,
                "assumption_promoted",
                "An assumption must remain marked as assumed.",
                item_id=item.item_id,
            )
        if (
            item.claim_type == "unsupported_or_unresolved"
            and item.verification_status != "unsupported"
        ):
            _add(
                issues,
                "unresolved_item_promoted",
                "Unsupported or unresolved knowledge must keep its unsupported status.",
                item_id=item.item_id,
            )
    return issues


def _validate_refs(
    refs: list[Any],
    index: EvidenceIndex,
    *,
    issues: list[GenerationValidationIssue],
    section_id: str,
    block_id: str | None = None,
    field_name: str = "evidence_refs",
) -> bool:
    valid = True
    for ref in refs:
        if not index.has(ref.source_id, ref.block_id):
            valid = False
            _add(
                issues,
                "invalid_evidence_reference",
                f"{field_name} cites a source block outside the loaded source context.",
                section_id=section_id,
                block_id=block_id,
            )
    return valid


def validate_section(
    section: DocumentSection,
    *,
    plan_section: PlanSection,
    options: GenerationEffectiveOptions,
    index: EvidenceIndex,
    previous_block_texts: set[str],
    has_sources: bool,
) -> SectionValidation:
    """Validate one canonical section against grounding, policy and structure rules."""
    errors: list[GenerationValidationIssue] = []
    warnings: list[GenerationValidationIssue] = []

    def walk(current: DocumentSection) -> None:
        blocks = current.blocks
        if not blocks and not current.subsections:
            _add(
                errors,
                "empty_section",
                "Section contains no content blocks.",
                section_id=current.section_id,
            )
        seen_block_ids: set[str] = set()
        seen_texts: set[str] = set()
        for position, block in enumerate(blocks):
            if block.block_id in seen_block_ids:
                _add(
                    errors,
                    "duplicate_block_id",
                    "Block identifier is duplicated within the section.",
                    section_id=current.section_id,
                    block_id=block.block_id,
                )
            seen_block_ids.add(block.block_id)
            if block.order != position:
                _add(
                    errors,
                    "invalid_block_order",
                    "Block order values must be contiguous and match list order.",
                    section_id=current.section_id,
                    block_id=block.block_id,
                )
            refs_valid = _validate_refs(
                block.evidence_refs,
                index,
                issues=errors,
                section_id=current.section_id,
                block_id=block.block_id,
            )
            expected_citations = {
                citation_id_for(ref.source_id, ref.block_id) for ref in block.evidence_refs
            }
            for citation_id in block.citation_ids:
                if not _CITATION_ID_RE.match(citation_id):
                    _add(
                        errors,
                        "invalid_citation_reference",
                        "Block citation identifier has an invalid format.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
                elif citation_id not in expected_citations:
                    _add(
                        errors,
                        "invalid_citation_reference",
                        "Block citation identifier does not match its evidence references.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            if block.provenance_kind == "source_excerpt":
                if not block.evidence_refs or not refs_valid:
                    _add(
                        errors,
                        "unsupported_factual_claim",
                        "Source-excerpt content requires valid supporting evidence references.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
                elif options.citation_required and has_sources and not block.citation_ids:
                    _add(
                        errors,
                        "missing_citation",
                        "Source-backed content requires citations when citation_required is set.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            elif block.provenance_kind == "user_input":
                if not refs_valid:
                    _add(
                        errors,
                        "invalid_evidence_reference",
                        "A user-provided block has invalid optional evidence references.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            elif block.provenance_kind in {"ai_explanation", "inference"}:
                if not options.allow_explanations:
                    _add(
                        errors,
                        "explanation_not_allowed",
                        "Explanatory or inferential content is not permitted for this request.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
                if not (isinstance(block, CalloutBlock) and block.style == "explanation"):
                    _add(
                        errors,
                        "explanation_not_labeled",
                        "Explanatory content must be a labeled explanation callout.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            elif block.provenance_kind == "assumption":
                if not (isinstance(block, CalloutBlock) and block.style == "assumption"):
                    _add(
                        errors,
                        "assumption_not_labeled",
                        "Assumption content must be labeled as an assumption callout.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            elif block.provenance_kind == "unresolved":
                if isinstance(block, DiagramPlaceholderBlock):
                    pass
                elif not (
                    isinstance(block, CalloutBlock)
                    and block.style in {"unresolved", "conflict", "warning"}
                ):
                    _add(
                        errors,
                        "unresolved_not_labeled",
                        "Unresolved or conflicting content must be labeled as a callout.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            if isinstance(block, CitationReferenceBlock):
                for citation_id in block.citation_ids:
                    if not _CITATION_ID_RE.match(citation_id):
                        _add(
                            errors,
                            "invalid_citation_reference",
                            "Citation reference block has an invalid citation identifier.",
                            section_id=current.section_id,
                            block_id=block.block_id,
                        )
                if block.evidence_refs:
                    _validate_refs(
                        block.evidence_refs,
                        index,
                        issues=errors,
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
            if isinstance(block, DiagramPlaceholderBlock) and options.diagram_preference == "none":
                _add(
                    warnings,
                    "diagram_placeholder_disallowed",
                    "Diagram placeholder included while diagram preference is 'none'.",
                    section_id=current.section_id,
                    block_id=block.block_id,
                    severity="warning",
                )
            normalized = normalize_block_text(block)
            if len(normalized) >= _DUPLICATE_MIN_CHARS:
                if normalized in seen_texts:
                    _add(
                        errors,
                        "duplicate_content",
                        "Section repeats identical block content.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
                elif normalized in previous_block_texts:
                    _add(
                        errors,
                        "duplicate_content",
                        "Section repeats content already emitted in an earlier section.",
                        section_id=current.section_id,
                        block_id=block.block_id,
                    )
                seen_texts.add(normalized)

        _validate_refs(
            current.evidence_refs,
            index,
            issues=errors,
            section_id=current.section_id,
            field_name="section evidence_refs",
        )
        for child in current.subsections:
            walk(child)

    walk(section)
    combined_text = " ".join(block_text(block) for block in section_blocks(section))
    lowered = combined_text.casefold()
    section_tokens = _tokens(combined_text)
    for required in plan_section.required_content:
        phrase = required.strip()
        if not phrase:
            continue
        phrase_tokens = _tokens(phrase)
        covered = phrase.casefold() in lowered or (
            bool(phrase_tokens) and bool(section_tokens & phrase_tokens)
        )
        if not covered:
            _add(
                warnings,
                "required_content_not_covered",
                f"Required content hint '{phrase[:120]}' was not clearly covered.",
                section_id=section.section_id,
                severity="warning",
            )
    return SectionValidation(valid=not errors, errors=errors, warnings=warnings)


def _all_block_refs(doc: CanonicalDocument) -> list[Any]:
    refs = []
    for section in iter_sections(doc.sections):
        for block in section_blocks(section):
            refs.extend(block.evidence_refs)
    return refs


def validate_canonical_document(
    doc: CanonicalDocument,
    *,
    plan: DocumentPlanContent,
    options: GenerationEffectiveOptions,
    index: EvidenceIndex,
    failed_section_ids: list[str],
    selected_source_ids: list[Any],
) -> DocumentValidationSummary:
    """Validate required coverage, grounding, citations, structure and preservation."""
    errors: list[GenerationValidationIssue] = []
    warnings: list[GenerationValidationIssue] = []

    # Include section-level validation issues.
    for section in iter_sections(doc.sections):
        errors.extend(section.validation.errors)
        warnings.extend(section.validation.warnings)

    required_ids = [section.section_id for section in plan.sections if section.required]
    all_plan_ids = {section.section_id for section in plan.sections}
    present_ids = {section.section_id for section in doc.sections}
    generated_required = [sid for sid in required_ids if sid in present_ids]
    required_coverage = len(generated_required) / len(required_ids) if required_ids else 1.0
    for section_id in required_ids:
        if section_id not in present_ids:
            _add(
                errors,
                "missing_required_section",
                f"Required plan section '{section_id}' is missing from the generated document.",
                section_id=section_id,
            )
    for section_id in failed_section_ids:
        _add(
            errors,
            "section_generation_failed",
            f"Section '{section_id}' failed generation after bounded retries.",
            section_id=section_id,
        )
    for section in doc.sections:
        if section.section_id not in all_plan_ids:
            _add(
                errors,
                "unexpected_section",
                f"Generated section '{section.section_id}' is not part of the approved plan.",
                section_id=section.section_id,
            )

    # Structural validity: top-level order, block order/IDs, non-empty content.
    structural_issues: list[str] = []
    if [section.order for section in doc.sections] != list(range(len(doc.sections))):
        structural_issues.append("Top-level section order must be contiguous from zero.")
    seen_section_ids: set[str] = set()
    seen_block_ids: set[str] = set()
    for section in iter_sections(doc.sections):
        if section.section_id in seen_section_ids:
            structural_issues.append(f"Duplicate section id '{section.section_id}'.")
        seen_section_ids.add(section.section_id)
        all_blocks = list(section_blocks(section))
        if not all_blocks:
            structural_issues.append(f"Section '{section.section_id}' has no blocks.")
        for position, block in enumerate(section.blocks):
            if block.order != position:
                structural_issues.append(
                    f"Block order is not contiguous in section '{section.section_id}'."
                )
            if block.block_id in seen_block_ids:
                structural_issues.append(f"Duplicate block id '{block.block_id}'.")
            seen_block_ids.add(block.block_id)
    if structural_issues:
        for message in structural_issues:
            _add(errors, "structural_validation_failed", message)
    structural_valid = not structural_issues

    # Citation catalog correctness and block citation references.
    catalog: dict[str, Any] = {}
    citation_checks = 0
    citation_passes = 0
    for citation in doc.citations:
        citation_checks += 1
        if citation.citation_id in catalog:
            _add(
                errors,
                "duplicate_citation",
                f"Citation '{citation.citation_id}' is duplicated in the catalog.",
            )
        catalog[citation.citation_id] = citation
        expected_id = citation_id_for(citation.source_id, citation.block_id)
        if citation.citation_id != expected_id or not index.has(
            citation.source_id, citation.block_id
        ):
            _add(
                errors,
                "invalid_citation_reference",
                f"Citation '{citation.citation_id}' does not map to a loaded source block.",
            )
        else:
            citation_passes += 1
    for section in iter_sections(doc.sections):
        for block in section_blocks(section):
            for citation_id in block.citation_ids:
                citation_checks += 1
                citation = catalog.get(citation_id)
                if citation is None or not index.has(citation.source_id, citation.block_id):
                    _add(
                        errors,
                        "invalid_citation_reference",
                        "Block references a citation missing from the document catalog.",
                        section_id=section.section_id,
                        block_id=block.block_id,
                    )
                else:
                    citation_passes += 1
    citation_correctness = citation_passes / citation_checks if citation_checks else 1.0

    # Factual support and unsupported-claim rate across all blocks.
    blocks = [block for section in iter_sections(doc.sections) for block in section_blocks(section)]
    factual_blocks = [b for b in blocks if b.provenance_kind == "source_excerpt"]
    supported_factual = 0
    for block in factual_blocks:
        refs_valid = bool(block.evidence_refs) and all(
            index.has(ref.source_id, ref.block_id) for ref in block.evidence_refs
        )
        if refs_valid:
            supported_factual += 1
    factual_count = len(factual_blocks)
    factual_support_rate = supported_factual / factual_count if factual_count else 1.0
    unsupported_claim_rate = (
        (factual_count - supported_factual) / factual_count if factual_count else 0.0
    )
    # Also count unresolved blocks as unsupported when grounding is required and sources exist.
    if options.source_grounding_required and selected_source_ids:
        unresolved = [b for b in blocks if b.provenance_kind == "unresolved"]
        if unsupported_claim_rate == 0.0 and unresolved:
            unsupported_claim_rate = len(unresolved) / max(1, len(blocks))

    # Source coverage: selected sources with at least one valid block evidence reference.
    cited_sources: set[Any] = set()
    for ref in _all_block_refs(doc):
        if index.has(ref.source_id, ref.block_id):
            cited_sources.add(ref.source_id)
    if selected_source_ids:
        covered = len(set(selected_source_ids) & cited_sources)
        source_coverage = covered / len(set(selected_source_ids))
        if source_coverage < 1.0:
            missing_sources = sorted(
                str(source_id) for source_id in set(selected_source_ids) - cited_sources
            )
            _add(
                warnings,
                "source_coverage_incomplete",
                "Selected source(s) have no cited evidence in the generated document: "
                + ", ".join(missing_sources[:10]),
                severity="warning",
            )
    else:
        source_coverage = 1.0

    # Duplicate content rate across the whole document.
    seen_texts: set[str] = set()
    duplicate_blocks = 0
    for block in blocks:
        normalized = normalize_block_text(block)
        if len(normalized) < _DUPLICATE_MIN_CHARS:
            continue
        if normalized in seen_texts:
            duplicate_blocks += 1
        seen_texts.add(normalized)
    duplicate_content_rate = duplicate_blocks / len(blocks) if blocks else 0.0

    # Preservation checks for conflicts, assumptions and missing information.
    plan_conflict_ids = {conflict.conflict_id for conflict in plan.source_analysis.conflicts}
    doc_conflict_ids = {conflict.conflict_id for conflict in doc.conflicts}
    for conflict_id in sorted(plan_conflict_ids - doc_conflict_ids):
        _add(
            errors,
            "conflict_not_preserved",
            f"Plan conflict '{conflict_id}' was not preserved in the generated document.",
        )
    doc_missing_ids = {item.item_id for item in doc.missing_information}
    for item in plan.missing_information:
        if item.item_id not in doc_missing_ids:
            _add(
                errors,
                "missing_information_not_preserved",
                f"Plan missing-information item '{item.item_id}' was not preserved.",
            )
    plan_assumptions = {assumption.statement for assumption in plan.assumptions}
    doc_assumptions = {assumption.statement for assumption in doc.assumptions}
    if not plan_assumptions.issubset(doc_assumptions):
        _add(
            errors,
            "assumptions_not_preserved",
            "One or more plan assumptions were not preserved in the document.",
        )

    # Canonical schema round-trip check.
    schema_valid = True
    try:
        roundtrip = CanonicalDocument.model_validate(doc.model_dump(mode="json"))
        if roundtrip.model_dump(mode="json") != doc.model_dump(mode="json"):
            schema_valid = False
    except Exception:
        schema_valid = False
    if not schema_valid:
        _add(
            errors,
            "schema_validation_failed",
            "Canonical document failed schema validation or round-trip stability.",
        )

    valid = not errors and required_coverage == 1.0 and structural_valid and schema_valid
    return DocumentValidationSummary(
        valid=valid,
        structural_valid=structural_valid,
        schema_valid=schema_valid,
        errors=errors,
        warnings=warnings,
        required_section_coverage=round(required_coverage, 6),
        factual_support_rate=round(factual_support_rate, 6),
        citation_correctness=round(citation_correctness, 6),
        unsupported_claim_rate=round(unsupported_claim_rate, 6),
        source_coverage=round(source_coverage, 6),
        duplicate_content_rate=round(duplicate_content_rate, 6),
        preserved_conflicts=len(doc.conflicts),
        required_section_count=len(required_ids),
        required_sections_generated=len(generated_required),
    )


def usage_summary_text(usage: TokenUsage) -> str:
    return (
        f"calls={usage.calls}, input_tokens={usage.input_tokens}, "
        f"output_tokens={usage.output_tokens}, total_tokens={usage.total_tokens}, "
        f"estimated={usage.estimated}, cost_usd={usage.cost_usd}"
    )


__all__ = [
    "block_text",
    "iter_sections",
    "normalize_block_text",
    "section_blocks",
    "usage_summary_text",
    "validate_canonical_document",
    "validate_knowledge_items",
    "validate_section",
]
