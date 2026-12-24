from uuid import UUID

from app.planning.registry import get_document_type_registry
from app.planning.sources import (
    BlockSnapshot,
    analyze_sources,
    detect_document_missing_information,
    evidence_text_from_analysis,
    rank_sources,
)


def test_rank_sources_uses_metadata_deterministically_and_excludes_unusable(
    make_source,
):
    spec = get_document_type_registry().get("technical_design_document")
    sources = [
        make_source("Payment API Contract", source_id=UUID(int=1)),
        make_source("Billing Schema Notes", source_id=UUID(int=2)),
        make_source("Unrelated HR Handbook", source_id=UUID(int=3)),
        make_source(
            "Failed Payment API Source",
            source_id=UUID(int=4),
            extraction_status="failed",
        ),
        make_source(
            "Pending Payment API Source",
            source_id=UUID(int=5),
            extraction_status="pending",
        ),
    ]
    selected, excluded = rank_sources(
        "Create a technical design document for the payment API schema.",
        spec,
        sources,
        limit=2,
    )
    assert [source.source_id for source in selected] == [UUID(int=1), UUID(int=2)]
    assert excluded == [UUID(int=4), UUID(int=5), UUID(int=3)]
    # Ranking is repeatable for the same input ordering.
    selected_again, excluded_again = rank_sources(
        "Create a technical design document for the payment API schema.",
        spec,
        sources,
        limit=2,
    )
    assert [s.source_id for s in selected_again] == [s.source_id for s in selected]
    assert excluded_again == excluded


def test_analyze_sources_selects_relevant_blocks_preserves_ids_and_bounds_context(
    make_source,
):
    spec = get_document_type_registry().get("api_documentation")
    irrelevant = [
        BlockSnapshot(
            block_id=UUID(int=100 + index),
            block_type="paragraph",
            content=f"HR policy section {index} with " + ("z" * 200),
            order_index=index,
        )
        for index in range(15)
    ]
    relevant = BlockSnapshot(
        block_id=UUID(int=999),
        block_type="paragraph",
        content="Authentication endpoint details with " + ("a" * 200),
        order_index=20,
        heading_path=["API", "Authentication"],
    )
    source = make_source(
        "API reference",
        [*irrelevant, relevant],
        source_id=UUID(int=10),
    )

    analysis = analyze_sources(
        "Document the authentication endpoint",
        spec,
        [source],
        max_blocks_per_source=3,
        max_block_chars=80,
        max_context_chars=100,
        excluded_source_ids=[UUID(int=77)],
    )
    summary = analysis.selected_sources[0]
    assert summary.source_id == UUID(int=10)
    assert summary.total_blocks == 16
    assert 1 <= len(summary.relevant_sections) <= 3
    selected_ids = {section.block_id for section in summary.relevant_sections}
    assert all(
        block_id in {block.block_id for block in source.blocks}
        for block_id in selected_ids
    )
    assert UUID(int=999) in selected_ids
    assert all(len(section.excerpt) <= 81 for section in summary.relevant_sections)
    assert analysis.context_chars_used <= 100
    assert analysis.context_truncated is True
    assert analysis.excluded_source_ids == [UUID(int=77)]
    assert analysis.source_types == ["pdf"]
    assert "Authentication endpoint" in evidence_text_from_analysis(analysis)
    assert analysis.model_dump(mode="json")["selected_sources"][0]["source_id"] == str(
        UUID(int=10)
    )


def test_analyze_sources_round_robin_represents_multiple_sources_under_context_cap(
    make_source,
):
    spec = get_document_type_registry().get("technical_design_document")
    first = make_source(
        "First source",
        [
            BlockSnapshot(
                block_id=UUID(int=201),
                block_type="paragraph",
                content="Design context " + "a" * 80,
                order_index=0,
            )
        ],
        source_id=UUID(int=21),
    )
    second = make_source(
        "Second source",
        [
            BlockSnapshot(
                block_id=UUID(int=202),
                block_type="paragraph",
                content="Interface contract " + "b" * 80,
                order_index=0,
            )
        ],
        source_id=UUID(int=22),
    )
    analysis = analyze_sources(
        "Create a technical design document with context and interface",
        spec,
        [first, second],
        max_blocks_per_source=2,
        max_block_chars=40,
        max_context_chars=40,
    )
    represented = {
        summary.source_id
        for summary in analysis.selected_sources
        if summary.relevant_sections
    }
    assert represented == {UUID(int=21), UUID(int=22)}
    assert analysis.context_chars_used <= 40


def test_detect_conflicts_for_numeric_opposite_state_and_technology(make_source):
    spec = get_document_type_registry().get("technical_design_document")
    first = make_source(
        "Source A",
        [
            BlockSnapshot(
                block_id=UUID(int=301),
                block_type="paragraph",
                content="Service timeout is 5 seconds.",
                order_index=0,
            ),
            BlockSnapshot(
                block_id=UUID(int=302),
                block_type="paragraph",
                content="The service uses PostgreSQL.",
                order_index=1,
            ),
            BlockSnapshot(
                block_id=UUID(int=303),
                block_type="paragraph",
                content="Two-factor authentication is required.",
                order_index=2,
            ),
        ],
        source_id=UUID(int=31),
    )
    second = make_source(
        "Source B",
        [
            BlockSnapshot(
                block_id=UUID(int=401),
                block_type="paragraph",
                content="Service timeout is 30 seconds.",
                order_index=0,
            ),
            BlockSnapshot(
                block_id=UUID(int=402),
                block_type="paragraph",
                content="The service uses MySQL.",
                order_index=1,
            ),
            BlockSnapshot(
                block_id=UUID(int=403),
                block_type="paragraph",
                content="Two-factor authentication is disabled.",
                order_index=2,
            ),
        ],
        source_id=UUID(int=32),
    )
    analysis = analyze_sources(
        "Create a technical design document for the service.",
        spec,
        [first, second],
        max_blocks_per_source=10,
        max_block_chars=500,
        max_context_chars=5000,
    )
    conflicts = {conflict.conflict_id: conflict for conflict in analysis.conflicts}
    assert set(conflicts) == {
        "conflict_numeric_timeout",
        "conflict_opposite_two_factor_authentication",
        "conflict_technology_primary_database",
    }
    assert conflicts["conflict_numeric_timeout"].conflict_type == "numeric"
    assert "5s" in conflicts["conflict_numeric_timeout"].description
    assert "30s" in conflicts["conflict_numeric_timeout"].description
    assert {
        statement.block_id
        for statement in conflicts["conflict_numeric_timeout"].statements
    } == {UUID(int=301), UUID(int=401)}
    assert conflicts["conflict_opposite_two_factor_authentication"].conflict_type == (
        "opposite_state"
    )
    assert conflicts["conflict_technology_primary_database"].conflict_type == (
        "technology"
    )
    assert "MySQL" in conflicts["conflict_technology_primary_database"].description
    assert "PostgreSQL" in conflicts["conflict_technology_primary_database"].description


def test_detect_conflicts_does_not_flag_consistent_statements(make_source):
    spec = get_document_type_registry().get("technical_design_document")
    source = make_source(
        "Consistent source",
        [
            BlockSnapshot(
                block_id=UUID(int=501),
                block_type="paragraph",
                content="Service timeout is 5 seconds. The service uses PostgreSQL.",
                order_index=0,
            ),
            BlockSnapshot(
                block_id=UUID(int=502),
                block_type="paragraph",
                content="Service timeout is 5000 ms. The service uses PostgreSQL.",
                order_index=1,
            ),
        ],
        source_id=UUID(int=41),
    )
    analysis = analyze_sources(
        "Create a technical design document.",
        spec,
        [source],
        max_blocks_per_source=5,
        max_block_chars=500,
        max_context_chars=5000,
    )
    assert analysis.conflicts == []


def test_detect_document_missing_information_for_prd():
    spec = get_document_type_registry().get("product_requirements_document")
    sparse = detect_document_missing_information(spec, "We want a mobile app.")
    sparse_ids = {item.item_id for item in sparse}
    assert sparse_ids == {
        "missing_objectives",
        "missing_success_metrics",
        "missing_scope_boundaries",
        "missing_constraints",
    }
    assert all(item.blocking is False for item in sparse)
    assert any(item.clarification_question for item in sparse)

    complete = detect_document_missing_information(
        spec,
        (
            "Goals and problem statement: reduce manual expense entry. "
            "Success metrics: 80 percent weekly active adoption. "
            "Scope: MVP in scope, mobile web out of scope. "
            "Constraints: compliance deadline and dependency on accounting API."
        ),
    )
    assert complete == []
