from datetime import UTC, datetime
from uuid import UUID

import pytest
from app.generation.schemas import (
    BulletListBlock,
    CalloutBlock,
    CanonicalDocument,
    Citation,
    CitationReferenceBlock,
    CodeBlock,
    DiagramPlaceholderBlock,
    DocumentMetadata,
    DocumentSection,
    DocumentValidationSummary,
    EvidenceReference,
    FormulaBlock,
    GenerationEffectiveOptions,
    GenerationMetadata,
    HeadingBlock,
    KnowledgeItem,
    NumberedListBlock,
    ParagraphBlock,
    ProviderBulletListDraft,
    ProviderCalloutDraft,
    ProviderCodeBlockDraft,
    ProviderDiagramPlaceholderDraft,
    ProviderEvidenceRef,
    ProviderFormulaDraft,
    ProviderHeadingDraft,
    ProviderKnowledgeBatchDraft,
    ProviderKnowledgeItemDraft,
    ProviderNumberedListDraft,
    ProviderParagraphDraft,
    ProviderQuoteDraft,
    ProviderSectionDraft,
    ProviderTableDraft,
    QuoteBlock,
    SectionGenerationMetadata,
    SectionValidation,
    TableBlock,
    TokenUsage,
    resolve_allow_explanations,
)
from app.planning.engine import build_plan
from app.planning.providers import HeuristicProvider
from app.planning.schemas import PlanCreateRequest
from pydantic import ValidationError

PLAN_ID = UUID(int=1)
SOURCE_ID = UUID(int=2)
BLOCK_ID = UUID(int=3)


def _options(**overrides) -> GenerationEffectiveOptions:
    values = {
        "audience": "Engineering leadership",
        "detail_level": "standard",
        "tone": "professional",
        "language": "en",
        "document_type": "technical_design_document",
        "allow_explanations": False,
    }
    values.update(overrides)
    return GenerationEffectiveOptions(**values)


def _section(section_id: str = "overview", order: int = 0) -> DocumentSection:
    return DocumentSection(
        section_id=section_id,
        title="Overview",
        section_type="overview",
        order=order,
        blocks=[
            ParagraphBlock(
                block_id="blk_0123456789abcdef",
                order=0,
                text="Grounded overview paragraph with a concrete statement.",
            )
        ],
        validation=SectionValidation(valid=True),
        metadata=SectionGenerationMetadata(
            provider="heuristic", model="deterministic-v2"
        ),
    )


def _document(**overrides) -> CanonicalDocument:
    values = {
        "metadata": DocumentMetadata(
            plan_id=PLAN_ID,
            document_type="technical_design_document",
            task_type="generate_from_sources",
            title="Technical Design",
            audience="Engineering leadership",
            detail_level="standard",
            tone="professional",
            language="en",
            source_ids=[SOURCE_ID],
            generated_at=datetime(2026, 12, 23, tzinfo=UTC),
        ),
        "document_type": "technical_design_document",
        "title": "Technical Design",
        "executive_summary": "Summary of the generated design.",
        "sections": [_section()],
        "validation": DocumentValidationSummary(valid=True),
        "generation_metadata": GenerationMetadata(
            provider="heuristic",
            model="deterministic-v2",
            options=_options(),
        ),
    }
    values.update(overrides)
    return CanonicalDocument(**values)


def test_token_usage_add_combines_counts_estimate_flag_and_costs():
    base = TokenUsage(
        input_tokens=10, output_tokens=5, total_tokens=15, cost_usd=0.5, calls=1
    )
    addition = TokenUsage(
        input_tokens=4,
        output_tokens=2,
        total_tokens=6,
        estimated=True,
        cost_usd=0.25,
        calls=1,
    )
    combined = base.add(addition)
    assert combined.input_tokens == 14
    assert combined.output_tokens == 7
    assert combined.total_tokens == 21
    assert combined.estimated is True
    assert combined.cost_usd == 0.75
    assert combined.calls == 2

    unpriced = TokenUsage(cost_usd=None).add(TokenUsage(cost_usd=None))
    assert unpriced.cost_usd is None
    estimated_only = TokenUsage(cost_usd=None).add(TokenUsage(cost_usd=0.0))
    assert estimated_only.cost_usd == 0.0


def test_evidence_reference_and_citation_identifier_formats():
    ref = EvidenceReference(
        source_id=SOURCE_ID, block_id=BLOCK_ID, locator="Spec > API", excerpt="ex"
    )
    assert ref.locator == "Spec > API"
    citation = Citation(
        citation_id="cite_0123456789abcdef",
        source_id=SOURCE_ID,
        block_id=BLOCK_ID,
        label="Spec",
    )
    assert citation.citation_id.startswith("cite_")
    with pytest.raises(ValidationError):
        Citation(
            citation_id="wrong-id",
            source_id=SOURCE_ID,
            block_id=BLOCK_ID,
            label="Spec",
        )
    with pytest.raises(ValidationError):
        EvidenceReference(source_id=SOURCE_ID, block_id=BLOCK_ID, excerpt="x" * 601)


def test_structured_content_blocks_validate_union_roundtrip():
    shared = {
        "block_id": "blk_0123456789abcdef",
        "order": 0,
        "evidence_refs": [
            EvidenceReference(source_id=SOURCE_ID, block_id=BLOCK_ID, excerpt="excerpt")
        ],
        "citation_ids": ["cite_0123456789abcdef"],
    }
    blocks = [
        ParagraphBlock(text="Paragraph", **shared),
        HeadingBlock(text="Heading", level=2, **shared),
        BulletListBlock(items=["first", "second"], **shared),
        NumberedListBlock(items=["one", "two"], **shared),
        TableBlock(headers=["A", "B"], rows=[["1", "2"]], caption="Table", **shared),
        CodeBlock(code="print('hi')", language="python", **shared),
        QuoteBlock(text="Quoted text", attribution="Source", **shared),
        FormulaBlock(expression="a = b + c", explanation="Sum", **shared),
        CalloutBlock(style="warning", title="Careful", text="Callout body", **shared),
        CitationReferenceBlock(label="Ref", **shared),
        DiagramPlaceholderBlock(
            diagram_type="architecture",
            title="Architecture diagram",
            description="Diagram deferred",
            concepts=["API", "DB"],
            **shared,
        ),
    ]
    document = _document(
        sections=[
            DocumentSection(
                section_id="overview",
                title="Overview",
                order=0,
                blocks=blocks,
                validation=SectionValidation(valid=True),
                metadata=SectionGenerationMetadata(),
            )
        ]
    )
    encoded = document.model_dump(mode="json")
    assert [item["block_type"] for item in encoded["sections"][0]["blocks"]] == [
        "paragraph",
        "heading",
        "bullet_list",
        "numbered_list",
        "table",
        "code_block",
        "quote",
        "formula",
        "callout",
        "citation_reference",
        "diagram_placeholder",
    ]
    roundtrip = CanonicalDocument.model_validate(encoded)
    assert roundtrip.model_dump(mode="json") == encoded


def test_table_rows_must_match_header_width():
    with pytest.raises(ValidationError, match="same number of cells"):
        TableBlock(
            block_id="blk_0123456789abcdef",
            order=0,
            headers=["A", "B"],
            rows=[["only-one"]],
        )
    with pytest.raises(ValidationError, match="match the header cell count"):
        ProviderTableDraft(
            headers=["A", "B"],
            rows=[["only-one"]],
        )


def test_document_section_rejects_unbounded_depth_and_duplicate_citations():
    deep = _section("level_five")
    for index in range(4):
        deep = DocumentSection(
            section_id=f"level_{index}",
            title=f"Level {index}",
            order=0,
            subsections=[deep],
            validation=SectionValidation(valid=True),
            metadata=SectionGenerationMetadata(),
        )
    assert deep.depth() == 5
    with pytest.raises(ValidationError, match="five levels"):
        DocumentSection(
            section_id="root",
            title="Root",
            order=0,
            subsections=[deep],
            validation=SectionValidation(valid=True),
            metadata=SectionGenerationMetadata(),
        )
    citation = Citation(
        citation_id="cite_0123456789abcdef",
        source_id=SOURCE_ID,
        block_id=BLOCK_ID,
        label="Spec",
    )
    with pytest.raises(ValidationError, match="Citation identifiers must be unique"):
        _document(citations=[citation, citation])


def test_provider_knowledge_batch_draft_supports_all_item_types_and_forbids_extra():
    valid_item = ProviderKnowledgeItemDraft(
        item_type="requirement",
        claim_type="source_fact",
        content="The API must validate tokens.",
        source_ids=[SOURCE_ID],
        block_ids=[BLOCK_ID],
    )
    assert (
        ProviderKnowledgeBatchDraft(items=[valid_item]).items[0].claim_type
        == "source_fact"
    )
    with pytest.raises(ValidationError):
        ProviderKnowledgeItemDraft(
            item_type="requirement",
            content="Missing evidence fields are allowed at draft stage, but extra fields are not.",
            block_ids=[BLOCK_ID],
            block_id=BLOCK_ID,  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        ProviderKnowledgeItemDraft(item_type="unknown", content="x")


def test_provider_content_block_drafts_cover_supported_block_types():
    ref = ProviderEvidenceRef(source_id=SOURCE_ID, block_id=BLOCK_ID)
    drafts = [
        ProviderParagraphDraft(text="Paragraph", evidence_refs=[ref]),
        ProviderHeadingDraft(text="Heading"),
        ProviderBulletListDraft(items=["item"]),
        ProviderNumberedListDraft(items=["item"]),
        ProviderTableDraft(headers=["A"], rows=[["1"]]),
        ProviderCodeBlockDraft(code="x = 1", language="python"),
        ProviderQuoteDraft(text="Quote"),
        ProviderFormulaDraft(expression="x = 1"),
        ProviderCalloutDraft(style="unresolved", text="Unresolved issue"),
        ProviderDiagramPlaceholderDraft(
            diagram_type="sequence",
            title="Sequence",
            description="Deferred",
        ),
    ]
    section = ProviderSectionDraft(title="Overview", blocks=drafts)
    assert len(section.blocks) == 10
    assert section.blocks[0].evidence_refs[0].block_id == BLOCK_ID
    with pytest.raises(ValidationError):
        ProviderParagraphDraft(text="", provenance_kind="unknown")  # type: ignore[arg-type]


def test_provider_section_draft_rejects_more_than_three_nested_levels():
    leaf = ProviderSectionDraft(
        title="Leaf", blocks=[ProviderParagraphDraft(text="Leaf")]
    )
    level_two = ProviderSectionDraft(title="Level 2", subsections=[leaf])
    level_three = ProviderSectionDraft(title="Level 3", subsections=[level_two])
    assert level_three.depth() == 3
    with pytest.raises(ValidationError, match="three levels"):
        ProviderSectionDraft(title="Root", subsections=[level_three])


def test_canonical_document_roundtrip_and_strict_extra_forbid():
    document = _document()
    encoded = document.model_dump(mode="json")
    assert CanonicalDocument.model_validate(encoded).model_dump(mode="json") == encoded
    assert document.schema_version == "1.0"
    assert document.metadata.schema_version == "1.0"
    encoded["unexpected"] = True
    with pytest.raises(ValidationError):
        CanonicalDocument.model_validate(encoded)
    with pytest.raises(ValidationError):
        ParagraphBlock(
            block_id="blk_0123456789abcdef",
            order=0,
            text="ok",
            unknown="nope",  # type: ignore[call-arg]
        )


def test_knowledge_item_requires_stable_identifier_and_minimum_content():
    item = KnowledgeItem(
        item_id="ki_0123456789abcdef",
        item_type="fact",
        claim_type="source_fact",
        content="The service uses PostgreSQL.",
        normalized_content="the service uses postgresql",
        confidence=0.9,
        verification_status="verified",
    )
    assert item.item_id.startswith("ki_")
    with pytest.raises(ValidationError):
        KnowledgeItem(
            item_id="item-1",
            item_type="fact",
            claim_type="source_fact",
            content="The service uses PostgreSQL.",
            normalized_content="the service uses postgresql",
            confidence=0.9,
            verification_status="verified",
        )
    with pytest.raises(ValidationError):
        KnowledgeItem(
            item_id="ki_0123456789abcdef",
            item_type="fact",
            claim_type="source_fact",
            content="x",
            normalized_content="x",
            confidence=1.5,
            verification_status="verified",
        )


async def _plan_with_sources(make_block, make_source, *, text="The API uses FastAPI."):
    source = make_source(
        "Design PDF",
        [make_block(text, heading_path=["Design"])],
        source_type="pdf",
    )
    result = await build_plan(
        PlanCreateRequest(
            request_text="Create a technical design document from these sources.",
            source_ids=[source.source_id],
        ),
        provider=HeuristicProvider(),
        source_snapshots=[source],
        selection_mode="explicit",
    )
    return result.content


async def test_resolve_allow_explanations_follows_request_and_grounding_policy(
    make_block, make_source
):
    prompt_plan = (
        await build_plan(
            PlanCreateRequest(
                request_text="Create a PRD for a mobile expense tracking app for small businesses."
            ),
            provider=HeuristicProvider(),
            selection_mode="none",
        )
    ).content
    assert resolve_allow_explanations(None, prompt_plan) is True
    assert resolve_allow_explanations(False, prompt_plan) is False
    assert resolve_allow_explanations(True, prompt_plan) is True

    grounded_plan = await _plan_with_sources(make_block, make_source)
    assert resolve_allow_explanations(None, grounded_plan) is False
    assert resolve_allow_explanations(True, grounded_plan) is True

    ungrounded = grounded_plan.model_copy(
        update={
            "configuration": grounded_plan.configuration.model_copy(
                update={"source_grounding_required": False}
            )
        }
    )
    assert resolve_allow_explanations(None, ungrounded) is True
