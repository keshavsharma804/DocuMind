"""Unit tests for Phase 5 parent-child chunking and tokenizer labeling."""

from uuid import UUID

from app.planning.sources import BlockSnapshot, SourceSnapshot
from app.retrieval.chunking import chunk_source, config_hash
from app.retrieval.schemas import ChunkingConfig
from app.retrieval.tokenizer import count_tokens


def _make_source(
    blocks: list[BlockSnapshot], source_type: str = "markdown"
) -> SourceSnapshot:
    return SourceSnapshot(
        source_id=UUID(int=101),
        source_type=source_type,
        display_name="Test Source",
        extraction_status="completed",
        original_filename="test.md",
        blocks=blocks,
    )


def test_tokenizer_labels_method_explicitly():
    tc = count_tokens("POST /api/v1/projects/{project_id}/invoices user_id PostgreSQL")
    assert tc.count >= 5
    assert tc.method in {"tiktoken", "heuristic_word_estimate"}
    assert count_tokens("").count == 0


def test_chunk_short_and_empty_document():
    project_id = UUID(int=1)
    assert chunk_source(project_id, _make_source([])) == []

    src = _make_source(
        [
            BlockSnapshot(
                block_id=UUID(int=10),
                block_type="paragraph",
                content="Short technical specification sentence.",
                order_index=0,
                heading_path=["Overview"],
                metadata={"page": 1},
            )
        ]
    )
    chunks = chunk_source(project_id, src)
    parents = [c for c in chunks if c.level == "parent"]
    children = [c for c in chunks if c.level == "child"]
    assert len(parents) == 1
    assert len(children) == 1
    assert children[0].parent_chunk_id == parents[0].chunk_id
    assert children[0].source_block_ids == [UUID(int=10)]
    assert children[0].page_start == 1
    assert children[0].page_end == 1
    assert children[0].heading_path == ["Overview"]


def test_chunk_long_document_creates_multiple_children_with_overlap():
    project_id = UUID(int=1)
    long_text = " ".join(
        f"Sentence {i} describes PostgreSQL transaction isolation and replica failover SLA."
        for i in range(40)
    )
    src = _make_source(
        [
            BlockSnapshot(
                block_id=UUID(int=20),
                block_type="paragraph",
                content=long_text,
                order_index=0,
                heading_path=["Reliability", "Failover"],
                metadata={"page": 4},
            )
        ],
        source_type="pdf",
    )
    cfg = ChunkingConfig(
        child_target_tokens=80, parent_target_tokens=400, overlap_ratio=0.15
    )
    chunks = chunk_source(project_id, src, config=cfg)
    parents = [c for c in chunks if c.level == "parent"]
    children = [c for c in chunks if c.level == "child"]
    assert len(parents) >= 1
    assert len(children) >= 3
    for child in children:
        assert child.parent_chunk_id == parents[0].chunk_id
        assert child.source_block_ids == [UUID(int=20)]
        assert child.page_start == 4
        assert child.token_count_method in {"tiktoken", "heuristic_word_estimate"}


def test_chunk_preserves_technical_structures_sql_code_table_api():
    project_id = UUID(int=2)
    src = _make_source(
        [
            BlockSnapshot(
                block_id=UUID(int=31),
                block_type="sql",
                content=(
                    "CREATE TABLE invoices (id UUID PRIMARY KEY, "
                    "project_id UUID NOT NULL, total_cents INTEGER NOT NULL);"
                ),
                order_index=0,
                heading_path=["Database", "invoices"],
            ),
            BlockSnapshot(
                block_id=UUID(int=32),
                block_type="code",
                content="POST /api/v1/projects/{project_id}/invoices\nContent-Type: application/json",
                order_index=1,
                heading_path=["API", "Create"],
            ),
            BlockSnapshot(
                block_id=UUID(int=33),
                block_type="table",
                content="| Column | Type |\n| --- | --- |\n| id | UUID |",
                order_index=2,
                heading_path=["Schema", "Summary"],
            ),
        ]
    )
    chunks = chunk_source(project_id, src)
    children = [c for c in chunks if c.level == "child"]
    by_block = {c.source_block_ids[0]: c for c in children}
    assert by_block[UUID(int=31)].chunk_type == "sql"
    assert by_block[UUID(int=32)].chunk_type == "api_spec"
    assert by_block[UUID(int=33)].chunk_type == "table"


def test_chunk_ids_are_deterministic_and_sensitive_to_config():
    project_id = UUID(int=3)
    src = _make_source(
        [
            BlockSnapshot(
                block_id=UUID(int=40),
                block_type="paragraph",
                content="Deterministic chunking preserves provenance across reprocessing runs.",
                order_index=0,
                heading_path=["Design"],
                metadata={"timestamp_start": "00:01:00", "timestamp_end": "00:01:15"},
            )
        ],
        source_type="transcript",
    )
    cfg_a = ChunkingConfig(child_target_tokens=300, parent_target_tokens=900)
    cfg_b = ChunkingConfig(child_target_tokens=450, parent_target_tokens=1200)
    assert config_hash(cfg_a) != config_hash(cfg_b)

    first = chunk_source(project_id, src, config=cfg_a)
    second = chunk_source(project_id, src, config=cfg_a)
    other = chunk_source(project_id, src, config=cfg_b)

    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert [c.chunk_id for c in first] != [c.chunk_id for c in other]
    child = next(c for c in first if c.level == "child")
    assert child.timestamp_start == "00:01:00"
    assert child.timestamp_end == "00:01:15"
    assert child.chunk_type == "transcript"
