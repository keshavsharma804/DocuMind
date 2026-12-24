"""Unit tests for dense, sparse, hybrid RRF, filtering, reranking and corrective retrieval."""

from uuid import UUID

from app.retrieval.chunking import chunk_source
from app.retrieval.embeddings import DeterministicHashEmbeddingProvider
from app.retrieval.evaluation import (
    build_eval_cases,
    build_eval_sources,
    evaluate_all_modes,
    evaluate_baseline_only,
)
from app.retrieval.lexical import build_pg_tsquery, extract_technical_tokens
from app.retrieval.reranker import (
    DeterministicOverlapReranker,
    RerankerProvider,
    apply_reranker_safely,
)
from app.retrieval.schemas import ChunkingConfig, RetrievalFilter, RetrievalHit
from app.retrieval.search import (
    InMemoryRetrievalIndex,
    RetrievalEngine,
    expand_query_bounded,
    reciprocal_rank_fusion,
)


def _setup_index() -> tuple[
    UUID, InMemoryRetrievalIndex, DeterministicHashEmbeddingProvider
]:
    project_id = UUID(int=999)
    sources = build_eval_sources()
    cfg = ChunkingConfig(
        child_target_tokens=160, parent_target_tokens=480, min_chunk_tokens=10
    )
    chunks = []
    for src in sources:
        chunks.extend(chunk_source(project_id, src, config=cfg))
    embedder = DeterministicHashEmbeddingProvider(dimensions=128)
    children = [c for c in chunks if c.level == "child"]
    vecs = embedder.embed_batch_sync([c.content for c in children])
    index = InMemoryRetrievalIndex(
        chunks=chunks,
        embeddings={c.chunk_id: v for c, v in zip(children, vecs, strict=True)},
        source_names={s.source_id: s.display_name for s in sources},
    )
    return project_id, index, embedder


def test_technical_tokenization_preserves_identifiers():
    toks = extract_technical_tokens("POST /api/v1/projects user_id PostgreSQL JWT")
    assert "post" in toks
    assert "/api/v1/projects" in toks
    assert "user_id" in toks
    assert "postgresql" in toks
    assert "jwt" in toks

    tsq = build_pg_tsquery("POST /api/v1/projects user_id PostgreSQL JWT")
    assert "user_id" in tsq
    assert "postgresql" in tsq
    assert "jwt" in tsq


def test_rrf_merges_and_deduplicates_preserving_scores():
    c1, c2, c3 = UUID(int=1), UUID(int=2), UUID(int=3)
    src = UUID(int=10)
    d = [
        RetrievalHit(
            chunk_id=c1,
            source_id=src,
            source_type="pdf",
            chunk_type="paragraph",
            content="a",
            score=0.9,
            dense_score=0.9,
        ),
        RetrievalHit(
            chunk_id=c2,
            source_id=src,
            source_type="pdf",
            chunk_type="paragraph",
            content="b",
            score=0.7,
            dense_score=0.7,
        ),
    ]
    s = [
        RetrievalHit(
            chunk_id=c2,
            source_id=src,
            source_type="pdf",
            chunk_type="paragraph",
            content="b",
            score=2.1,
            sparse_score=2.1,
        ),
        RetrievalHit(
            chunk_id=c3,
            source_id=src,
            source_type="pdf",
            chunk_type="paragraph",
            content="c",
            score=1.5,
            sparse_score=1.5,
        ),
    ]
    fused = reciprocal_rank_fusion(d, s, rrf_k=60, top_n=10)
    assert len(fused) == 3
    # c2 appears in both lists so it must win RRF.
    assert fused[0].chunk_id == c2
    assert fused[0].dense_rank == 2
    assert fused[0].sparse_rank == 1
    assert fused[0].rrf_score is not None


def test_project_isolation_and_metadata_filtering():
    project_id, index, embedder = _setup_index()
    engine = RetrievalEngine(embedder=embedder, reranker=DeterministicOverlapReranker())

    # Different project returns empty results strictly.
    other = engine.query_in_memory_sync(
        project_id=UUID(int=88888),
        index=index,
        query="POST /api/v1/projects invoices",
        mode="hybrid",
    )
    assert other.hits == []
    assert other.sufficiency == "insufficient_evidence"

    # Source type & chunk type filter restricts before ranking.
    sql_only = engine.query_in_memory_sync(
        project_id=project_id,
        index=index,
        query="invoices",
        mode="hybrid",
        filters=RetrievalFilter(source_types=["sql"], chunk_types=["sql"]),
    )
    assert sql_only.hits
    assert all(h.source_type == "sql" and h.chunk_type == "sql" for h in sql_only.hits)

    # Page range filter pinpoints buried page 12 SLA.
    page12 = engine.query_in_memory_sync(
        project_id=project_id,
        index=index,
        query="failover RPO RTO",
        mode="hybrid",
        filters=RetrievalFilter(source_types=["pdf"], page_min=12, page_max=12),
    )
    assert page12.hits
    assert all(h.page_start == 12 for h in page12.hits)
    assert page12.hits[0].parent_content is not None


class _FailingReranker(RerankerProvider):
    name = "failing_test_reranker"

    async def rerank(
        self, query: str, candidates: list[RetrievalHit]
    ) -> list[RetrievalHit]:
        raise RuntimeError("boom")


async def test_reranker_failure_preserves_original_hybrid_order():
    hits = [
        RetrievalHit(
            chunk_id=UUID(int=1),
            source_id=UUID(int=10),
            source_type="md",
            chunk_type="paragraph",
            content="first",
            score=0.8,
        ),
        RetrievalHit(
            chunk_id=UUID(int=2),
            source_id=UUID(int=10),
            source_type="md",
            chunk_type="paragraph",
            content="second",
            score=0.6,
        ),
    ]
    out, name, fallback = await apply_reranker_safely(_FailingReranker(), "q", hits)
    assert name == "failing_test_reranker"
    assert fallback is True
    assert [h.chunk_id for h in out] == [UUID(int=1), UUID(int=2)]


def test_corrective_retrieval_bounded_and_absent_query_insufficient():
    project_id, index, embedder = _setup_index()
    engine = RetrievalEngine(embedder=embedder, reranker=DeterministicOverlapReranker())

    expanded, added = expand_query_bounded(
        "How long before client must renew credentials?"
    )
    assert added
    assert "token" in expanded or "expire" in expanded

    res = engine.query_in_memory_sync(
        project_id=project_id,
        index=index,
        query="GraphQL subscription endpoint for Kubernetes GPU autoscaling",
        mode="hybrid_corrective",
        enable_corrective=True,
        max_corrective_attempts=2,
    )
    assert len(res.corrective_attempts) <= 2
    assert res.sufficiency == "insufficient_evidence"


def test_missing_embeddings_gracefully_returns_sparse_only_in_hybrid():
    project_id, index, embedder = _setup_index()
    # Remove all embeddings to simulate unembedded chunks.
    index.embeddings.clear()
    engine = RetrievalEngine(embedder=embedder)
    res = engine.query_in_memory_sync(
        project_id=project_id,
        index=index,
        query="RS256 JWT bearer token expiration",
        mode="hybrid",
    )
    assert res.hits
    assert all(h.dense_score is None for h in res.hits)
    assert any(h.sparse_score is not None for h in res.hits)


def test_evaluation_dataset_and_all_six_modes():
    cases = build_eval_cases()
    assert len(cases) == 18
    assert all(not c.human_reviewed for c in cases)

    baseline = evaluate_baseline_only(top_k=5)
    assert "lexical_baseline" in baseline.modes

    report = evaluate_all_modes(top_k=5)
    assert set(report.modes.keys()) == {
        "lexical_baseline",
        "dense",
        "sparse",
        "hybrid",
        "hybrid_rerank",
        "hybrid_corrective",
    }
    assert report.human_reviewed_cases == 0
    for mode_report in report.modes.values():
        assert mode_report.case_count == 18
        assert len(mode_report.cases) == 18
        assert mode_report.failure_rate == 0.0
