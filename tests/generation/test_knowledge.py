from uuid import uuid4

from app.generation.knowledge import (
    EvidenceIndex,
    assign_items_to_sections,
    batch_prompt_payload,
    build_batches,
    citation_id_for,
    convert_provider_conflicts,
    convert_provider_items,
    detect_source_conflicts,
    heuristic_extract_batch,
    knowledge_item_id,
    link_conflicts,
    merge_conflicts,
    merge_knowledge_items,
    normalize_content,
    plan_knowledge_items,
    rank_items_for_section,
    source_analysis_conflicts,
)
from app.generation.schemas import (
    EvidenceReference,
    KnowledgeConflict,
    KnowledgeConflictStatement,
    ProviderConflictDraft,
    ProviderConflictStatementDraft,
    ProviderKnowledgeBatchDraft,
)
from app.planning.engine import build_plan
from app.planning.providers import HeuristicProvider
from app.planning.schemas import PlanCreateRequest


def _batch(source, **limits):
    defaults = {
        "max_batches": 20,
        "max_blocks_per_batch": 12,
        "max_batch_chars": 20_000,
    }
    defaults.update(limits)
    return build_batches([source], **defaults)


def test_normalize_content_and_knowledge_item_id_are_stable_and_trim_punctuation():
    normalized = normalize_content("  The   API MUST Validate Tokens!  ")
    assert normalized == "the api must validate tokens"
    assert normalize_content("The API must validate tokens") == normalized
    first = knowledge_item_id("requirement", "source_fact", normalized)
    second = knowledge_item_id("requirement", "source_fact", normalized)
    assert first == second
    assert first.startswith("ki_") and len(first) == 19
    assert first != knowledge_item_id("fact", "source_fact", normalized)
    assert first != knowledge_item_id("requirement", "assumption", normalized)
    assert citation_id_for(uuid4(), uuid4()) != citation_id_for(uuid4(), uuid4())


def test_build_batches_bounds_blocks_chars_and_sources_and_preserves_context(
    make_block, make_source
):
    blocks = [
        make_block(
            f"Block {index} content about architecture.",
            order=index,
            heading_path=["Handbook", f"Section {index}"],
            block_type="heading" if index == 0 else "paragraph",
        )
        for index in range(5)
    ]
    source = make_source("Architecture PDF", blocks, source_type="pdf")
    result = build_batches(
        [source], max_batches=10, max_blocks_per_batch=2, max_batch_chars=80
    )
    assert result.source_block_count == 5
    assert result.processed_block_count + result.skipped_block_count == 5
    assert len(result.batches) <= 10
    assert all(len(batch.blocks) <= 2 for batch in result.batches)
    assert all(batch.char_count <= 80 for batch in result.batches)
    first = result.batches[0].blocks[0]
    assert first.source_id == source.source_id
    assert first.heading_path == ["Handbook", "Section 0"]
    assert first.display_name == "Architecture PDF"
    payload = batch_prompt_payload(result.batches[0])
    assert payload["batch_index"] == 0
    assert payload["blocks"][0]["source_id"] == str(source.source_id)
    assert payload["blocks"][0]["heading_path"] == ["Handbook", "Section 0"]

    capped = build_batches(
        [source], max_batches=1, max_blocks_per_batch=2, max_batch_chars=30
    )
    assert len(capped.batches) == 1
    assert capped.skipped_block_count > 0
    assert capped.truncated is True
    assert capped.total_chars_processed <= 30

    oversized = make_source("Long", [make_block("x" * 500, order=0)])
    truncated = build_batches(
        [oversized], max_batches=5, max_blocks_per_batch=5, max_batch_chars=100
    )
    assert truncated.truncated is True
    assert len(truncated.batches[0].blocks[0].content) == 100
    assert truncated.batches[0].blocks[0].truncated is True

    empty = build_batches(
        [], max_batches=5, max_blocks_per_batch=5, max_batch_chars=100
    )
    assert empty.batches == []
    assert empty.source_block_count == 0


def test_heuristic_extract_batch_classifies_item_and_claim_types(
    make_block, make_source
):
    block = make_block(
        "The system must support audit exports. "
        "GET /invoices returns invoices. "
        "CREATE TABLE invoices (id UUID PRIMARY KEY). "
        "The formula total = price * quantity. "
        "A ledger is defined as an append-only record. "
        "Timeout is 200 ms maximum. "
        "Redis is a single point of failure risk. "
        "We will use PostgreSQL for storage. "
        "For example, invoices are archived nightly. "
        "The gateway calls the billing service. "
        "The billing service processes invoices. "
        "The protocol uses TLS encryption. "
        "The invoice record stores totals. "
        "Deployment region is TBD. "
        "The service likely caches sessions. "
        "Assume one region per tenant.",
        order=0,
        heading_path=["Architecture"],
    )
    source = make_source("Architecture PDF", [block], source_type="pdf")
    batch = _batch(source).batches[0]
    draft = heuristic_extract_batch(batch)
    by_content = {item.content: item for item in draft.items}
    assert isinstance(draft, ProviderKnowledgeBatchDraft)
    assert draft.conflicts == []

    samples = {
        "The system must support audit exports.": (
            "requirement",
            "source_fact",
            "verified",
        ),
        "GET /invoices returns invoices.": ("api_endpoint", "source_fact", "verified"),
        "CREATE TABLE invoices (id UUID PRIMARY KEY).": (
            "database_entity",
            "source_fact",
            "verified",
        ),
        "The formula total = price * quantity.": ("formula", "source_fact", "verified"),
        "A ledger is defined as an append-only record.": (
            "definition",
            "source_fact",
            "verified",
        ),
        "Timeout is 200 ms maximum.": ("constraint", "source_fact", "verified"),
        "Redis is a single point of failure risk.": ("risk", "source_fact", "verified"),
        "We will use PostgreSQL for storage.": ("decision", "source_fact", "verified"),
        "For example, invoices are archived nightly.": (
            "example",
            "source_fact",
            "verified",
        ),
        "The gateway calls the billing service.": (
            "relationship",
            "source_fact",
            "verified",
        ),
        "The billing service processes invoices.": (
            "component",
            "source_fact",
            "verified",
        ),
        "The protocol uses TLS encryption.": (
            "technical_concept",
            "source_fact",
            "verified",
        ),
        "The invoice record stores totals.": ("entity", "source_fact", "verified"),
        "Deployment region is TBD.": (
            "fact",
            "unsupported_or_unresolved",
            "unsupported",
        ),
        "The service likely caches sessions.": ("component", "inference", "unverified"),
        "Assume one region per tenant.": ("assumption", "assumption", "assumed"),
    }
    for content, (item_type, claim_type, verification) in samples.items():
        item = by_content[content]
        assert item.item_type == item_type, content
        assert item.claim_type == claim_type, content
        assert item.source_ids == [source.source_id], content
        assert item.block_ids == [block.block_id], content
        assert item.metadata["extraction_method"] == "heuristic_lexical"
        assert item.metadata["heading_path"] == ["Architecture"]
        if verification == "verified":
            assert item.confidence >= 0.8
        elif verification == "assumed":
            assert item.confidence <= 0.6
        else:
            assert item.confidence <= 0.6


def test_heuristic_extract_batch_handles_code_blocks(make_block, make_source):
    block = make_block(
        "def handler(event):\n    return event",
        order=0,
        block_type="code",
        heading_path=["Implementation"],
    )
    source = make_source("Code sample", [block], source_type="text")
    draft = heuristic_extract_batch(_batch(source).batches[0])
    assert len(draft.items) == 1
    assert draft.items[0].item_type == "code_snippet"
    assert draft.items[0].metadata["block_type"] == "code"
    assert "def handler" in draft.items[0].content


def test_convert_provider_items_validates_batch_citations_and_policies(
    make_block, make_source, provider_item
):
    block = make_block(
        "The API uses FastAPI and requires JWT tokens.",
        order=0,
        heading_path=["Design"],
    )
    source = make_source("Design PDF", [block], source_type="pdf")
    batch = _batch(source).batches[0]
    index = EvidenceIndex.from_sources([source])

    valid = provider_item(
        "The API requires JWT tokens.",
        item_type="requirement",
        source_ids=[source.source_id],
        block_ids=[block.block_id],
    )
    items, issues = convert_provider_items(
        [valid], batch, index, allow_explanations=False
    )
    assert issues == []
    assert len(items) == 1
    item = items[0]
    assert item.claim_type == "source_fact"
    assert item.verification_status == "verified"
    assert len(item.evidence_refs) == 1
    assert item.evidence_refs[0].block_id == block.block_id
    assert item.evidence_refs[0].locator == "Design"
    assert item.metadata["provider_extracted"] is True
    assert item.metadata["batch_index"] == 0
    assert item.metadata["extraction_method"] == "provider"

    invalid = provider_item(
        "Fabricated claim.",
        item_type="fact",
        source_ids=[source.source_id],
        block_ids=[uuid4()],
        confidence=0.9,
    )
    items, issues = convert_provider_items(
        [invalid], batch, index, allow_explanations=False
    )
    assert len(items) == 1
    assert items[0].claim_type == "unsupported_or_unresolved"
    assert items[0].verification_status == "unsupported"
    assert items[0].confidence <= 0.3
    assert items[0].evidence_refs == []
    assert "block_not_in_batch" in items[0].metadata["invalid_evidence"]
    assert items[0].metadata["downgraded_from"] == "source_fact"
    assert issues[0].code == "provider_item_evidence_invalid"

    no_evidence = provider_item("No evidence claim.", item_type="fact")
    items, issues = convert_provider_items(
        [no_evidence], batch, index, allow_explanations=False
    )
    assert items[0].claim_type == "unsupported_or_unresolved"
    assert "missing_evidence" in items[0].metadata["invalid_evidence"]

    mismatched = provider_item(
        "Mismatched source claim.",
        source_ids=[uuid4()],
        block_ids=[block.block_id],
    )
    items, _ = convert_provider_items(
        [mismatched], batch, index, allow_explanations=False
    )
    invalid_reasons = set(items[0].metadata["invalid_evidence"])
    assert {"source_not_in_batch", "block_source_mismatch"} <= invalid_reasons

    explanation = provider_item(
        "Likely this design scales well.",
        item_type="technical_concept",
        claim_type="ai_explanation",
        source_ids=[source.source_id],
        block_ids=[block.block_id],
        confidence=0.7,
    )
    items, issues = convert_provider_items(
        [explanation], batch, index, allow_explanations=False
    )
    assert items == []
    assert issues[0].code == "explanation_disallowed"
    allowed_items, allowed_issues = convert_provider_items(
        [explanation], batch, index, allow_explanations=True
    )
    assert allowed_issues == []
    assert allowed_items[0].claim_type == "ai_explanation"
    assert allowed_items[0].verification_status == "unverified"
    assert allowed_items[0].evidence_refs

    unknown_user_fact = provider_item(
        "The customer requires SSO.",
        item_type="requirement",
        claim_type="user_provided_fact",
    )
    items, _ = convert_provider_items(
        [unknown_user_fact], batch, index, allow_explanations=False
    )
    assert items[0].claim_type == "unsupported_or_unresolved"
    assert "unverified_user_fact_origin" in items[0].metadata["invalid_evidence"]

    explicit_user_fact = provider_item(
        "The customer requires SSO.",
        item_type="requirement",
        claim_type="user_provided_fact",
        metadata={"origin": "plan_information_provenance"},
    )
    items, _ = convert_provider_items(
        [explicit_user_fact], batch, index, allow_explanations=False
    )
    assert items[0].claim_type == "user_provided_fact"
    assert items[0].verification_status == "verified"

    assumption = provider_item(
        "Assume a single region.",
        item_type="assumption",
        claim_type="assumption",
        source_ids=[source.source_id],
        block_ids=[block.block_id],
    )
    items, _ = convert_provider_items(
        [assumption], batch, index, allow_explanations=False
    )
    assert items[0].verification_status == "assumed"
    assert items[0].evidence_refs


def test_convert_provider_conflicts_requires_two_valid_batch_statements(
    make_block, make_source
):
    block = make_block("Service timeout is 5 seconds.", order=0)
    source = make_source("Notes", [block], source_type="pdf")
    batch = _batch(source).batches[0]
    index = EvidenceIndex.from_sources([source])

    invalid_draft = ProviderConflictDraft(
        attribute="timeout",
        conflict_type="numeric",
        description="Conflicting timeout values.",
        statements=[
            ProviderConflictStatementDraft(
                source_id=source.source_id,
                block_id=block.block_id,
                statement="Service timeout is 5 seconds.",
            ),
            ProviderConflictStatementDraft(
                source_id=source.source_id,
                block_id=uuid4(),
                statement="Service timeout is 30 seconds.",
            ),
        ],
    )
    conflicts, issues = convert_provider_conflicts([invalid_draft], batch, index)
    assert conflicts == []
    assert issues[0].code == "provider_conflict_evidence_invalid"

    valid_draft = ProviderConflictDraft(
        attribute="timeout",
        conflict_type="numeric",
        description="Conflicting timeout values.",
        statements=[
            ProviderConflictStatementDraft(
                source_id=source.source_id,
                block_id=block.block_id,
                statement="Service timeout is 5 seconds.",
            ),
            ProviderConflictStatementDraft(
                source_id=source.source_id,
                block_id=block.block_id,
                statement="Service timeout is 30 seconds.",
            ),
        ],
    )
    conflicts, issues = convert_provider_conflicts([valid_draft], batch, index)
    assert issues == []
    assert conflicts[0].conflict_id.startswith("conflict_provider_numeric_")
    assert conflicts[0].status == "unresolved"
    assert len(conflicts[0].statements) == 2


def test_merge_knowledge_items_deduplicates_and_merges_evidence_and_metadata(
    make_knowledge,
):
    ref_a = EvidenceReference(source_id=uuid4(), block_id=uuid4(), excerpt="short")
    ref_b = EvidenceReference(
        source_id=uuid4(), block_id=uuid4(), excerpt="longer excerpt"
    )
    first = make_knowledge(
        "The service MUST validate tokens.",
        item_type="requirement",
        evidence_refs=[ref_a],
        confidence=0.7,
        metadata={"extraction_method": "heuristic_lexical", "batch_index": 0},
    )
    duplicate = make_knowledge(
        "The service must validate tokens",
        item_type="requirement",
        evidence_refs=[ref_a, ref_b],
        confidence=0.9,
        metadata={"extraction_method": "provider", "batch_index": 1},
    )
    other = make_knowledge(
        "The database stores invoices.",
        item_type="fact",
        evidence_refs=[ref_a],
    )
    merged, truncated = merge_knowledge_items([first, other, duplicate], max_items=10)
    assert truncated == 0
    assert len(merged) == 2
    requirement = next(item for item in merged if item.item_type == "requirement")
    assert requirement.item_id == first.item_id
    assert requirement.confidence == 0.9
    assert len(requirement.evidence_refs) == 2
    assert {ref.block_id for ref in requirement.evidence_refs} == {
        ref_a.block_id,
        ref_b.block_id,
    }
    assert {ref.excerpt for ref in requirement.evidence_refs} == {
        "short",
        "longer excerpt",
    }
    assert len(requirement.source_ids) == 2
    assert len(requirement.block_ids) == 2
    assert requirement.metadata["batch_indices"] == [0, 1]
    assert requirement.metadata["provider_extracted"] is True
    assert requirement.metadata["extraction_methods"] == [
        "heuristic_lexical",
        "provider",
    ]

    capped, truncated = merge_knowledge_items([other, first], max_items=1)
    assert truncated == 1
    assert len(capped) == 1
    assert capped[0].item_type == "requirement"


def test_link_conflicts_marks_conflicting_items_and_links_ids(make_knowledge):
    item = make_knowledge("Service timeout is 5 seconds.", item_type="fact")
    conflict = KnowledgeConflict(
        conflict_id="conflict_timeout_1",
        conflict_type="numeric",
        attribute="timeout",
        description="Timeout differs.",
        statements=[
            KnowledgeConflictStatement(
                source_id=uuid4(),
                block_id=uuid4(),
                statement="Service timeout is 5 seconds.",
            ),
            KnowledgeConflictStatement(
                source_id=uuid4(),
                block_id=uuid4(),
                statement="Service timeout is 30 seconds.",
            ),
        ],
    )
    items, conflicts = link_conflicts([item], [conflict])
    assert items[0].verification_status == "conflicting"
    assert conflicts[0].related_item_ids == [item.item_id]

    assumed = make_knowledge(
        "Service timeout is 5 seconds.", item_type="fact", claim_type="assumption"
    )
    items, _ = link_conflicts([assumed], [conflict])
    assert items[0].verification_status == "assumed"


def test_merge_conflicts_deduplicates_and_combines_statements():
    ref_1 = KnowledgeConflictStatement(
        source_id=uuid4(), block_id=uuid4(), statement="A"
    )
    ref_2 = KnowledgeConflictStatement(
        source_id=uuid4(), block_id=uuid4(), statement="B"
    )
    ref_3 = KnowledgeConflictStatement(
        source_id=uuid4(), block_id=uuid4(), statement="C"
    )
    first = KnowledgeConflict(
        conflict_id="conflict_1",
        conflict_type="technology",
        attribute="database",
        description="Database differs between sources.",
        statements=[ref_1, ref_2],
        affected_section_ids=["scope"],
    )
    duplicate = KnowledgeConflict(
        conflict_id="conflict_1",
        conflict_type="technology",
        attribute="database",
        description="Database differs.",
        statements=[ref_2, ref_3],
        affected_section_ids=["architecture"],
    )
    merged = merge_conflicts([first], [duplicate])
    assert len(merged) == 1
    conflict = merged[0]
    assert conflict.description == "Database differs between sources."
    assert [statement.statement for statement in conflict.statements] == ["A", "B", "C"]
    assert conflict.affected_section_ids == ["scope", "architecture"]


def test_detect_source_conflicts_preserves_conflicting_statements(
    make_block, make_source
):
    source_a = make_source(
        "Service Notes A",
        [
            make_block(
                "Service timeout is 5 seconds. The service uses PostgreSQL.", order=0
            )
        ],
    )
    source_b = make_source(
        "Service Notes B",
        [make_block("Service timeout is 30 seconds. The service uses MySQL.", order=0)],
    )
    conflicts = detect_source_conflicts([source_a, source_b])
    assert conflicts
    attributes = {conflict.attribute for conflict in conflicts}
    assert "timeout" in attributes
    assert any(conflict.conflict_type == "technology" for conflict in conflicts)
    for conflict in conflicts:
        assert conflict.status == "unresolved"
        assert len(conflict.statements) >= 2
        assert {statement.source_id for statement in conflict.statements} == {
            source_a.source_id,
            source_b.source_id,
        }


async def test_source_analysis_conflicts_maps_plan_conflicts(make_block, make_source):
    sources = [
        make_source(
            "Service Notes A",
            [
                make_block(
                    "Service timeout is 5 seconds. The service uses PostgreSQL.",
                    order=0,
                )
            ],
        ),
        make_source(
            "Service Notes B",
            [
                make_block(
                    "Service timeout is 30 seconds. The service uses MySQL.", order=0
                )
            ],
        ),
    ]
    plan = (
        await build_plan(
            PlanCreateRequest(
                request_text="Create a technical design document from these sources.",
                source_ids=[source.source_id for source in sources],
            ),
            provider=HeuristicProvider(),
            source_snapshots=sources,
            selection_mode="explicit",
        )
    ).content
    assert plan.source_analysis.conflicts
    mapped = source_analysis_conflicts(plan)
    assert {item.conflict_id for item in mapped} == {
        item.conflict_id for item in plan.source_analysis.conflicts
    }
    assert all(len(item.statements) >= 2 for item in mapped)


async def test_plan_knowledge_items_labels_user_facts_assumptions_and_missing_info(
    make_block, make_source
):
    source = make_source(
        "Design PDF",
        [make_block("The API uses FastAPI.", order=0)],
        source_type="pdf",
    )
    plan = (
        await build_plan(
            PlanCreateRequest(
                request_text="Create a technical design document from these sources.",
                source_ids=[source.source_id],
            ),
            provider=HeuristicProvider(),
            source_snapshots=[source],
            selection_mode="explicit",
        )
    ).content
    items = plan_knowledge_items(plan)
    user_facts = [item for item in items if item.claim_type == "user_provided_fact"]
    assumptions = [item for item in items if item.claim_type == "assumption"]
    missing = [
        item
        for item in items
        if item.metadata.get("origin") == "plan_missing_information"
    ]
    assert user_facts
    assert all(item.verification_status == "verified" for item in user_facts)
    assert assumptions
    assert all(item.verification_status == "assumed" for item in assumptions)
    assert all(item.claim_type == "assumption" for item in assumptions)
    assert missing
    assert all(item.claim_type == "unsupported_or_unresolved" for item in missing)
    assert all(item.verification_status == "unsupported" for item in missing)
    assert all(item.confidence <= 0.3 for item in missing)


async def test_assign_items_to_sections_places_each_item_once_and_honors_related_sections(
    make_knowledge,
):
    plan = (
        await build_plan(
            PlanCreateRequest(
                request_text="Create a PRD for a mobile expense tracking app for small businesses."
            ),
            provider=HeuristicProvider(),
            selection_mode="none",
        )
    ).content
    items = [
        make_knowledge(
            "Expense tracking success metrics must include monthly active businesses.",
            item_type="requirement",
        ),
        make_knowledge(
            "Deployment region is TBD and needs clarification.",
            item_type="risk",
            claim_type="unsupported_or_unresolved",
            metadata={"related_section_ids": ["scope"]},
        ),
        make_knowledge(
            "Expense tracking requirements apply to small business teams.",
            item_type="requirement",
        ),
    ]
    assignments = assign_items_to_sections(plan, items)
    assert set(assignments) == {section.section_id for section in plan.sections}
    assigned_ids = [item.item_id for values in assignments.values() for item in values]
    assert sorted(assigned_ids) == sorted(item.item_id for item in items)
    assert len(assigned_ids) == len(set(assigned_ids))
    assert items[1].item_id in {item.item_id for item in assignments["scope"]}

    fake_section = next(
        section
        for section in plan.sections
        if section.section_id == "functional_requirements"
    )
    selected = rank_items_for_section(
        fake_section,
        plan,
        items,
        limit=1,
        max_chars=1000,
    )
    assert len(selected) == 1
    none_when_used = rank_items_for_section(
        fake_section,
        plan,
        items,
        limit=5,
        max_chars=1000,
        used_normalized={item.normalized_content for item in items},
    )
    assert none_when_used == []


async def test_rank_items_for_section_respects_max_chars_limit_and_evidence(
    make_block, make_source, make_knowledge
):
    block = make_block("REST API endpoints require JWT authentication.", order=0)
    source = make_source("API Notes", [block], source_type="markdown")
    plan = (
        await build_plan(
            PlanCreateRequest(
                request_text="Create API documentation from the attached notes.",
                source_ids=[source.source_id],
            ),
            provider=HeuristicProvider(),
            source_snapshots=[source],
            selection_mode="explicit",
        )
    ).content
    section = plan.sections[0]
    ref = EvidenceReference(
        source_id=source.source_id,
        block_id=block.block_id,
        excerpt="REST API endpoints require JWT authentication.",
    )
    matching = make_knowledge(
        "REST API endpoints require JWT authentication.",
        item_type="api_endpoint",
        evidence_refs=[ref],
    )
    unrelated = make_knowledge(
        "Office snacks are available on Fridays.", item_type="fact"
    )
    selected = rank_items_for_section(
        section,
        plan,
        [unrelated, matching],
        limit=1,
        max_chars=2000,
    )
    assert [item.item_id for item in selected] == [matching.item_id]
    assert selected[0].evidence_refs

    tiny = rank_items_for_section(
        section,
        plan,
        [matching],
        limit=5,
        max_chars=10,
    )
    assert len(tiny) == 1
