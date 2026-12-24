from datetime import UTC, datetime

from app.generation.knowledge import EvidenceIndex, citation_id_for
from app.generation.schemas import (
    CalloutBlock,
    CanonicalDocument,
    CitationReferenceBlock,
    CodeBlock,
    DiagramPlaceholderBlock,
    DocumentAssumption,
    DocumentMetadata,
    DocumentMissingInfo,
    DocumentSection,
    DocumentValidationSummary,
    EvidenceReference,
    GenerationMetadata,
    ParagraphBlock,
    SectionGenerationMetadata,
    SectionValidation,
)
from app.generation.validation import (
    block_text,
    iter_sections,
    normalize_block_text,
    section_blocks,
    validate_canonical_document,
    validate_knowledge_items,
    validate_section,
)
from app.planning.engine import build_plan
from app.planning.providers import HeuristicProvider
from app.planning.schemas import PlanCreateRequest, PlanSection


def _evidence(source, block, excerpt=None):
    return EvidenceReference(
        source_id=source.source_id,
        block_id=block.block_id,
        excerpt=excerpt or block.content[:100],
    )


def _document_section(section_id="scope", *, blocks=None, subsections=None):
    return DocumentSection(
        section_id=section_id,
        title="Scope",
        section_type="requirements",
        order=0,
        blocks=blocks or [],
        subsections=subsections or [],
        validation=SectionValidation(valid=True),
        metadata=SectionGenerationMetadata(),
    )


def _plan_section(**overrides):
    values = {
        "section_id": "scope",
        "title": "Scope",
        "description": "Document scope.",
        "required_content": [],
    }
    values.update(overrides)
    return PlanSection(**values)


def test_validate_knowledge_items_flags_invalid_evidence_and_promotions(
    make_block, make_source, make_knowledge
):
    block = make_block("The service uses PostgreSQL.", order=0)
    source = make_source("Design", [block])
    index = EvidenceIndex.from_sources([source])
    ref = _evidence(source, block)
    missing_ref = EvidenceReference(
        source_id=source.source_id, block_id=__import__("uuid").uuid4()
    )

    valid_items = [
        make_knowledge("The service uses PostgreSQL.", evidence_refs=[ref]),
        make_knowledge("Assume single region.", claim_type="assumption"),
        make_knowledge("Region is TBD.", claim_type="unsupported_or_unresolved"),
    ]
    assert validate_knowledge_items(valid_items, index) == []

    bad = [
        make_knowledge("Fact without evidence.", evidence_refs=[]),
        make_knowledge("Fact with foreign block.", evidence_refs=[missing_ref]),
        make_knowledge(
            "Assumption promoted to verified.",
            claim_type="assumption",
            verification_status="verified",
        ),
        make_knowledge(
            "Unresolved promoted to verified.",
            claim_type="unsupported_or_unresolved",
            verification_status="verified",
        ),
        make_knowledge(
            "Verified fact downgraded to assumed.",
            evidence_refs=[ref],
            verification_status="assumed",
        ),
    ]
    issues = validate_knowledge_items(bad, index)
    codes = {issue.code for issue in issues}
    assert {
        "unsupported_knowledge_item",
        "invalid_evidence_reference",
        "assumption_promoted",
        "unresolved_item_promoted",
        "invalid_verification_status",
    } <= codes

    duplicate = make_knowledge("Duplicate typed claim.", evidence_refs=[ref])
    duplicate_issues = validate_knowledge_items([duplicate, duplicate], index)
    assert any(issue.code == "duplicate_knowledge_item" for issue in duplicate_issues)

    stale_index = EvidenceIndex({})
    assert (
        validate_knowledge_items(
            [make_knowledge("Grounded.", evidence_refs=[ref])], stale_index
        )[0].code
        == "invalid_evidence_reference"
    )


def test_validate_section_accepts_grounded_blocks_and_labeled_callouts(
    make_block, make_source, make_options
):
    block = make_block("REST API endpoints require JWT authentication.", order=0)
    source = make_source("API Notes", [block])
    index = EvidenceIndex.from_sources([source])
    ref = _evidence(source, block)
    citation_id = citation_id_for(source.source_id, block.block_id)
    plan_section = _plan_section(required_content=["JWT authentication"])

    section = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="REST API endpoints require JWT authentication.",
                provenance_kind="source_excerpt",
                evidence_refs=[ref],
                citation_ids=[citation_id],
            ),
            CalloutBlock(
                block_id="blk_1111111111111111",
                order=1,
                style="assumption",
                text="Single region deployment assumed.",
                provenance_kind="assumption",
            ),
            CalloutBlock(
                block_id="blk_2222222222222222",
                order=2,
                style="unresolved",
                text="Retention duration is unresolved.",
                provenance_kind="unresolved",
            ),
            CalloutBlock(
                block_id="blk_3333333333333333",
                order=3,
                style="explanation",
                title="AI explanation",
                text="This choice probably reduces failover complexity.",
                provenance_kind="inference",
            ),
        ]
    )
    explanation_options = make_options(citation_required=True, allow_explanations=True)
    validation = validate_section(
        section,
        plan_section=plan_section,
        options=explanation_options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert validation.valid is True, validation.errors
    assert validation.errors == []


def test_validate_section_rejects_unlabeled_assumptions_explanations_and_unresolved(
    make_options, make_source, make_block
):
    source = make_source("Notes", [make_block("Fact text.", order=0)])
    index = EvidenceIndex.from_sources([source])
    options = make_options(allow_explanations=False)
    plan_section = _plan_section()

    unlabeled = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="The system assumes single-region deployment.",
                provenance_kind="assumption",
            )
        ]
    )
    validation = validate_section(
        unlabeled,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert not validation.valid
    assert [error.code for error in validation.errors] == ["assumption_not_labeled"]

    explanation = _document_section(
        blocks=[
            CalloutBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                style="note",
                text="Probably scales well.",
                provenance_kind="ai_explanation",
            )
        ]
    )
    validation = validate_section(
        explanation,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert {error.code for error in validation.errors} == {
        "explanation_not_allowed",
        "explanation_not_labeled",
    }

    allowed_options = make_options(allow_explanations=True)
    validation = validate_section(
        explanation,
        plan_section=plan_section,
        options=allowed_options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert {error.code for error in validation.errors} == {"explanation_not_labeled"}

    unresolved = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Retention is unknown.",
                provenance_kind="unresolved",
            )
        ]
    )
    validation = validate_section(
        unresolved,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert [error.code for error in validation.errors] == ["unresolved_not_labeled"]


def test_validate_section_enforces_source_grounding_citations_and_block_order(
    make_block, make_source, make_options
):
    block = make_block("The API requires JWT tokens.", order=0)
    source = make_source("Design", [block])
    index = EvidenceIndex.from_sources([source])
    ref = _evidence(source, block)
    plan_section = _plan_section()
    options = make_options(citation_required=True)

    missing_ref = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Unsupported factual claim without evidence.",
                provenance_kind="source_excerpt",
            )
        ]
    )
    validation = validate_section(
        missing_ref,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert "unsupported_factual_claim" in {error.code for error in validation.errors}

    missing_citation = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Grounded claim without citation.",
                provenance_kind="source_excerpt",
                evidence_refs=[ref],
            )
        ]
    )
    validation = validate_section(
        missing_citation,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert [error.code for error in validation.errors] == ["missing_citation"]

    invalid_citation = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Grounded claim with wrong citation id.",
                provenance_kind="source_excerpt",
                evidence_refs=[ref],
                citation_ids=["cite_ffffffffffffffff"],
            )
        ]
    )
    validation = validate_section(
        invalid_citation,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert {error.code for error in validation.errors} == {"invalid_citation_reference"}

    bad_ref = EvidenceReference(source_id=source.source_id, block_id=block.block_id)
    foreign_ref = EvidenceReference(
        source_id=source.source_id, block_id=__import__("uuid").uuid4()
    )
    invalid_evidence = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Claim with invalid evidence block.",
                provenance_kind="source_excerpt",
                evidence_refs=[bad_ref, foreign_ref],
            )
        ]
    )
    validation = validate_section(
        invalid_evidence,
        plan_section=plan_section,
        options=make_options(),
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert {error.code for error in validation.errors} == {
        "invalid_evidence_reference",
        "unsupported_factual_claim",
    }

    unordered = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=5,
                text="User supplied scope statement that is long enough.",
                provenance_kind="user_input",
            )
        ]
    )
    validation = validate_section(
        unordered,
        plan_section=plan_section,
        options=make_options(),
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert [error.code for error in validation.errors] == ["invalid_block_order"]

    citation_block = _document_section(
        blocks=[
            CitationReferenceBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                citation_ids=[citation_id_for(source.source_id, block.block_id)],
                evidence_refs=[ref],
            )
        ]
    )
    validation = validate_section(
        citation_block,
        plan_section=plan_section,
        options=make_options(),
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    )
    assert validation.valid is True

    code_only = _document_section(
        blocks=[
            CodeBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                code="x = 1",
                provenance_kind="user_input",
            )
        ]
    )
    assert validate_section(
        code_only,
        plan_section=plan_section,
        options=make_options(),
        index=index,
        previous_block_texts=set(),
        has_sources=True,
    ).valid


def test_validate_section_detects_duplicate_content_and_empty_sections(make_options):
    index = EvidenceIndex({})
    options = make_options()
    plan_section = _plan_section()
    empty = _document_section(blocks=[])
    validation = validate_section(
        empty,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=False,
    )
    assert [error.code for error in validation.errors] == ["empty_section"]

    repeated_text = "This repeated section text is long enough to be detected reliably."
    first = ParagraphBlock(
        block_id="blk_0123456789abcdef",
        order=0,
        text=repeated_text,
        provenance_kind="user_input",
    )
    second = ParagraphBlock(
        block_id="blk_1111111111111111",
        order=1,
        text=repeated_text,
        provenance_kind="user_input",
    )
    duplicate = _document_section(blocks=[first, second])
    validation = validate_section(
        duplicate,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=False,
    )
    assert [error.code for error in validation.errors] == ["duplicate_content"]

    later = _document_section(blocks=[first])
    validation = validate_section(
        later,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts={normalize_block_text(first)},
        has_sources=False,
    )
    assert [error.code for error in validation.errors] == ["duplicate_content"]
    assert normalize_block_text(first) == repeated_text.casefold().rstrip(" .,;:!?")


def test_validate_section_warns_about_uncovered_required_content_and_diagram_none(
    make_options,
):
    index = EvidenceIndex({})
    options = make_options(diagram_preference="none")
    plan_section = _plan_section(required_content=["quantum encryption"])
    section = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Scope covers billing exports only.",
                provenance_kind="user_input",
            ),
            DiagramPlaceholderBlock(
                block_id="blk_1111111111111111",
                order=1,
                diagram_type="architecture",
                title="Architecture",
                description="Deferred architecture diagram.",
                provenance_kind="unresolved",
            ),
        ]
    )
    validation = validate_section(
        section,
        plan_section=plan_section,
        options=options,
        index=index,
        previous_block_texts=set(),
        has_sources=False,
    )
    assert validation.valid is True
    assert {warning.code for warning in validation.warnings} == {
        "required_content_not_covered",
        "diagram_placeholder_disallowed",
    }

    covered = _document_section(
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="We require quantum encryption for exports.",
                provenance_kind="user_input",
            )
        ]
    )
    validation = validate_section(
        covered,
        plan_section=plan_section,
        options=make_options(),
        index=index,
        previous_block_texts=set(),
        has_sources=False,
    )
    assert validation.warnings == []


async def _prompt_plan():
    return (
        await build_plan(
            PlanCreateRequest(
                request_text="Create a PRD for a mobile expense tracking app for small businesses."
            ),
            provider=HeuristicProvider(),
            selection_mode="none",
        )
    ).content


def _canonical_document(plan, sections, options, **overrides):
    metadata = DocumentMetadata(
        plan_id=__import__("uuid").uuid4(),
        document_type=plan.document_type,
        task_type=plan.task_type,
        title=plan.title,
        audience=plan.target_audience,
        detail_level=plan.detail_level,
        tone=plan.configuration.tone,
        language=plan.configuration.language,
        generated_at=datetime(2026, 12, 23, tzinfo=UTC),
    )
    generation_metadata = GenerationMetadata(
        provider="heuristic",
        model="deterministic-v2",
        options=options,
    )
    values = {
        "metadata": metadata,
        "document_type": plan.document_type,
        "title": plan.title,
        "executive_summary": plan.executive_summary,
        "sections": sections,
        "assumptions": [
            DocumentAssumption(
                statement=assumption.statement,
                rationale=assumption.rationale,
                origin=assumption.origin,
            )
            for assumption in plan.assumptions
        ],
        "missing_information": [
            DocumentMissingInfo(
                item_id=item.item_id,
                description=item.description,
                category=item.category,
                impact=item.impact,
                blocking=item.blocking,
                clarification_question=item.clarification_question,
                related_section_ids=list(item.related_section_ids),
            )
            for item in plan.missing_information
        ],
        "validation": DocumentValidationSummary(valid=True),
        "generation_metadata": generation_metadata,
    }
    values.update(overrides)
    return CanonicalDocument(**values)


async def test_validate_canonical_document_checks_coverage_structure_preservation_and_roundtrip(
    make_options,
):
    plan = await _prompt_plan()
    options = make_options()
    index = EvidenceIndex({})
    sections = []
    for order, plan_section in enumerate(plan.sections):
        paragraph = ParagraphBlock(
            block_id=f"blk_{order + 1:016x}",
            order=0,
            text=f"Generated content for {plan_section.title}.",
            provenance_kind="user_input",
        )
        validation = validate_section(
            _document_section(plan_section.section_id, blocks=[paragraph]),
            plan_section=plan_section,
            options=options,
            index=index,
            previous_block_texts=set(),
            has_sources=False,
        )
        sections.append(
            DocumentSection(
                section_id=plan_section.section_id,
                title=plan_section.title,
                section_type="overview",
                order=order,
                blocks=[paragraph],
                validation=validation,
                metadata=SectionGenerationMetadata(),
            )
        )
    document = _canonical_document(plan, sections, options)
    validation = validate_canonical_document(
        document,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=[],
        selected_source_ids=[],
    )
    assert validation.valid is True, validation.errors
    assert validation.required_section_coverage == 1.0
    assert validation.factual_support_rate == 1.0
    assert validation.citation_correctness == 1.0
    assert validation.unsupported_claim_rate == 0.0
    assert validation.source_coverage == 1.0
    assert validation.duplicate_content_rate == 0.0
    assert validation.structural_valid is True
    assert validation.schema_valid is True
    assert validation.required_section_count == len(plan.sections)
    assert validation.required_sections_generated == len(plan.sections)

    missing_section = _canonical_document(
        plan,
        [section for section in sections if section.section_id != "scope"],
        options,
    )
    issues = validate_canonical_document(
        missing_section,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=[],
        selected_source_ids=[],
    )
    assert issues.valid is False
    assert issues.required_section_coverage < 1.0
    assert any(error.code == "missing_required_section" for error in issues.errors)

    lost_metadata = _canonical_document(
        plan, sections, options, assumptions=[], missing_information=[]
    )
    issues = validate_canonical_document(
        lost_metadata,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=[],
        selected_source_ids=[],
    )
    codes = {error.code for error in issues.errors}
    assert {"assumptions_not_preserved", "missing_information_not_preserved"} <= codes

    bad_structure = _canonical_document(
        plan,
        [
            sections[0].model_copy(
                update={
                    "order": 1,
                    "blocks": [
                        ParagraphBlock(
                            block_id="blk_ffffffffffffffff",
                            order=5,
                            text="Misordered block content.",
                            provenance_kind="user_input",
                        )
                    ],
                }
            )
        ],
        options,
    )
    issues = validate_canonical_document(
        bad_structure,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=[],
        selected_source_ids=[],
    )
    assert issues.structural_valid is False
    assert any(error.code == "structural_validation_failed" for error in issues.errors)

    failed_structure = _canonical_document(plan, sections, options)
    issues = validate_canonical_document(
        failed_structure,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=["scope"],
        selected_source_ids=[],
    )
    assert any(error.code == "section_generation_failed" for error in issues.errors)


def test_iter_sections_and_block_text_helpers_cover_nested_subsections(make_options):
    child = DocumentSection(
        section_id="scope_details",
        title="Scope details",
        order=0,
        blocks=[
            ParagraphBlock(
                block_id="blk_2222222222222222",
                order=0,
                text="Nested detail paragraph.",
                provenance_kind="user_input",
            )
        ],
        validation=SectionValidation(valid=True),
        metadata=SectionGenerationMetadata(),
    )
    parent = DocumentSection(
        section_id="scope",
        title="Scope",
        order=0,
        blocks=[
            DiagramPlaceholderBlock(
                block_id="blk_1111111111111111",
                order=0,
                diagram_type="architecture",
                title="Diagram",
                description="Concept diagram",
                concepts=["API"],
                provenance_kind="unresolved",
            )
        ],
        subsections=[child],
        validation=SectionValidation(valid=True),
        metadata=SectionGenerationMetadata(),
    )
    ids = [section.section_id for section in iter_sections([parent])]
    assert ids == ["scope", "scope_details"]
    texts = [block_text(block) for block in section_blocks(parent)]
    assert "Diagram" in texts[0]
    assert "Nested detail paragraph." in texts[1]
