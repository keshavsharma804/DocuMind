"""Database-backed Phase 5 indexing and PostgreSQL pgvector + FTS retrieval service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ingestion.models import Source, SourceBlock
from app.planning.sources import BlockSnapshot, SourceSnapshot
from app.retrieval.chunking import chunk_source, config_hash
from app.retrieval.embeddings import EmbeddingProvider, build_embedding_provider
from app.retrieval.errors import RetrievalError
from app.retrieval.lexical import build_pg_tsquery, build_search_text
from app.retrieval.models import (
    ChunkEmbedding,
    DocumentChunk,
    RetrievalConfigVersion,
    SourceIndexingJob,
    format_vector_literal,
)
from app.retrieval.reranker import (
    DeterministicOverlapReranker,
    RerankerProvider,
    apply_reranker_safely,
)
from app.retrieval.schemas import (
    ChunkingConfig,
    ChunkListResponse,
    ChunkSummaryResponse,
    CorrectiveAttempt,
    IndexingJobResponse,
    RetrievalFilter,
    RetrievalHit,
    RetrievalQueryRequest,
    RetrievalQueryResponse,
)
from app.retrieval.search import (
    assess_evidence_confidence,
    expand_query_bounded,
    reciprocal_rank_fusion,
)

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _chunking_config_from_settings(settings: Settings) -> ChunkingConfig:
    return ChunkingConfig(
        version="1.0",
        child_target_tokens=settings.retrieval_child_target_tokens,
        parent_target_tokens=settings.retrieval_parent_target_tokens,
        overlap_ratio=settings.retrieval_overlap_ratio,
        min_chunk_tokens=settings.retrieval_min_chunk_tokens,
    )


def _source_snapshot(source: Source, blocks: list[SourceBlock]) -> SourceSnapshot:
    return SourceSnapshot(
        source_id=source.id,
        source_type=source.source_type,
        display_name=source.display_name,
        extraction_status=source.extraction_status,
        original_filename=source.original_filename,
        source_url=source.source_url,
        blocks=[
            BlockSnapshot(
                block_id=b.id,
                block_type=b.block_type,
                content=b.content,
                order_index=b.order_index,
                heading_path=list(b.heading_path or []),
                metadata={**(b.block_metadata or {}), **(b.provenance or {})},
            )
            for b in blocks
        ],
    )


def _job_response(job: SourceIndexingJob) -> IndexingJobResponse:
    return IndexingJobResponse(
        job_id=job.id,
        project_id=job.project_id,
        source_id=job.source_id,
        status=job.status,  # type: ignore[arg-type]
        config_hash=job.config_hash,
        chunk_count=job.chunk_count,
        parent_chunk_count=job.parent_chunk_count,
        child_chunk_count=job.child_chunk_count,
        embedding_count=job.embedding_count,
        provider=job.provider,
        model=job.model,
        dimensions=job.dimensions,
        error_code=job.error_code,
        error_message=job.error_message,
        duration_ms=job.duration_ms,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


async def _ensure_config_row(
    session: AsyncSession,
    *,
    cfg: ChunkingConfig,
    cfg_h: str,
    embedder: EmbeddingProvider,
    rrf_k: int,
) -> None:
    existing = await session.scalar(
        select(RetrievalConfigVersion.id).where(RetrievalConfigVersion.config_hash == cfg_h)
    )
    if existing is None:
        session.add(
            RetrievalConfigVersion(
                id=uuid4(),
                config_hash=cfg_h,
                version=cfg.version,
                chunking_config=cfg.model_dump(mode="json"),
                embedding_provider=embedder.provider_name,
                embedding_model=embedder.model,
                embedding_dimensions=embedder.dimensions,
                rrf_k=rrf_k,
            )
        )


async def index_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    source_id: UUID,
    settings: Settings,
    embedder: EmbeddingProvider | None = None,
    chunking_config: ChunkingConfig | None = None,
    force_reindex: bool = False,
) -> IndexingJobResponse:
    """Chunk, store FTS vectors, and embed one project-scoped source deterministically."""
    started = perf_counter()
    source = (
        await session.execute(
            select(Source).where(Source.id == source_id, Source.project_id == project_id)
        )
    ).scalar_one_or_none()
    if source is None:
        raise RetrievalError("source_not_found", "Source not found in this project.", 404)

    cfg = chunking_config or _chunking_config_from_settings(settings)
    cfg_h = config_hash(cfg)
    provider = embedder or build_embedding_provider(settings)

    job = SourceIndexingJob(
        id=uuid4(),
        project_id=project_id,
        source_id=source_id,
        status="running",
        config_hash=cfg_h,
        chunking_config=cfg.model_dump(mode="json"),
        provider=provider.provider_name,
        model=provider.model,
        dimensions=provider.dimensions,
        created_at=_now(),
    )
    session.add(job)
    await session.flush()

    try:
        blocks = (
            (
                await session.execute(
                    select(SourceBlock)
                    .where(SourceBlock.source_id == source_id)
                    .order_by(SourceBlock.order_index.asc())
                )
            )
            .scalars()
            .all()
        )
        snapshot = _source_snapshot(source, list(blocks))
        chunks = chunk_source(project_id, snapshot, config=cfg, model=provider.model)
        await _ensure_config_row(
            session, cfg=cfg, cfg_h=cfg_h, embedder=provider, rrf_k=settings.retrieval_rrf_k
        )

        # Deterministic reindexing: delete stale chunks when force_reindex or config changed.
        if force_reindex:
            await session.execute(
                delete(DocumentChunk).where(
                    DocumentChunk.project_id == project_id,
                    DocumentChunk.source_id == source_id,
                )
            )
            await session.flush()
        else:
            existing_ids = set(
                (
                    await session.scalars(
                        select(DocumentChunk.id).where(
                            DocumentChunk.project_id == project_id,
                            DocumentChunk.source_id == source_id,
                        )
                    )
                ).all()
            )
            new_ids = {c.chunk_id for c in chunks}
            stale_ids = existing_ids - new_ids
            if stale_ids:
                await session.execute(delete(DocumentChunk).where(DocumentChunk.id.in_(stale_ids)))
                await session.flush()

        # Insert parent chunks before child chunks to satisfy self-FK.
        parents = [c for c in chunks if c.level == "parent"]
        children = [c for c in chunks if c.level == "child"]

        existing_chunk_ids = set(
            (
                await session.scalars(
                    select(DocumentChunk.id).where(
                        DocumentChunk.project_id == project_id,
                        DocumentChunk.source_id == source_id,
                    )
                )
            ).all()
        )

        for rec in [*parents, *children]:
            if rec.chunk_id in existing_chunk_ids:
                continue
            search_text = build_search_text(rec.content, rec.heading_path)
            chunk_row = DocumentChunk(
                id=rec.chunk_id,
                project_id=rec.project_id,
                source_id=rec.source_id,
                parent_chunk_id=rec.parent_chunk_id,
                level=rec.level,
                chunk_type=rec.chunk_type,
                order_index=rec.order_index,
                content=rec.content,
                content_hash=rec.content_hash,
                token_count=rec.token_count,
                token_count_method=rec.token_count_method,
                source_type=rec.source_type,
                heading_path=rec.heading_path,
                source_block_ids=[str(bid) for bid in rec.source_block_ids],
                page_start=rec.page_start,
                page_end=rec.page_end,
                timestamp_start=rec.timestamp_start,
                timestamp_end=rec.timestamp_end,
                provenance=rec.provenance,
                chunk_metadata=rec.metadata,
                search_vector=func.to_tsvector("simple", search_text),
            )
            session.add(chunk_row)
        await session.flush()

        # Avoid unnecessary duplicate embeddings: skip child chunks already embedded
        # for the same (provider, model, dimensions, content_hash).
        existing_embs = {
            (row[0], row[1])
            for row in (
                await session.execute(
                    select(ChunkEmbedding.chunk_id, ChunkEmbedding.content_hash).where(
                        ChunkEmbedding.project_id == project_id,
                        ChunkEmbedding.source_id == source_id,
                        ChunkEmbedding.provider == provider.provider_name,
                        ChunkEmbedding.model == provider.model,
                        ChunkEmbedding.dimensions == provider.dimensions,
                    )
                )
            ).all()
        }
        to_embed = [c for c in children if (c.chunk_id, c.content_hash) not in existing_embs]

        embedding_count = 0
        if to_embed:
            batch_size = max(1, settings.embedding_max_batch_size)
            for start in range(0, len(to_embed), batch_size):
                batch = to_embed[start : start + batch_size]
                emb_result = await provider.embed_batch([c.content for c in batch])
                if len(emb_result.vectors) != len(batch):
                    raise RetrievalError(
                        "invalid_embedding_response",
                        "Embedding batch size mismatch.",
                        502,
                    )
                for rec, vec in zip(batch, emb_result.vectors, strict=True):
                    if len(vec) != provider.dimensions:
                        raise RetrievalError(
                            "embedding_dimension_mismatch",
                            f"Expected {provider.dimensions} dimensions, got {len(vec)}.",
                            502,
                        )
                    vec_lit = format_vector_literal(vec)
                    await session.execute(
                        text(
                            "INSERT INTO chunk_embeddings "
                            "(id, chunk_id, project_id, source_id, provider, model, "
                            "dimensions, content_hash, embedding) "
                            "VALUES (:id, :chunk_id, :project_id, :source_id, :provider, :model, "
                            ":dimensions, :content_hash, CAST(:embedding AS vector)) "
                            "ON CONFLICT (chunk_id, provider, model, dimensions) DO NOTHING"
                        ),
                        {
                            "id": uuid4(),
                            "chunk_id": rec.chunk_id,
                            "project_id": project_id,
                            "source_id": source_id,
                            "provider": provider.provider_name,
                            "model": provider.model,
                            "dimensions": provider.dimensions,
                            "content_hash": rec.content_hash,
                            "embedding": vec_lit,
                        },
                    )
                    embedding_count += 1

        total_emb = int(
            (
                await session.scalar(
                    select(func.count(ChunkEmbedding.id)).where(
                        ChunkEmbedding.project_id == project_id,
                        ChunkEmbedding.source_id == source_id,
                        ChunkEmbedding.provider == provider.provider_name,
                        ChunkEmbedding.model == provider.model,
                        ChunkEmbedding.dimensions == provider.dimensions,
                    )
                )
            )
            or 0
        )

        job.status = "completed"
        job.chunk_count = len(chunks)
        job.parent_chunk_count = len(parents)
        job.child_chunk_count = len(children)
        job.embedding_count = total_emb
        job.duration_ms = max(0, int((perf_counter() - started) * 1000))
        job.finished_at = _now()
        await session.commit()
        await session.refresh(job)
        logger.info(
            "source_indexed",
            extra={
                "project_id": str(project_id),
                "source_id": str(source_id),
                "job_id": str(job.id),
                "provider": provider.provider_name,
                "duration_ms": job.duration_ms,
                "block_count": len(blocks),
            },
        )
        return _job_response(job)
    except RetrievalError as exc:
        job.status = "failed"
        job.error_code = exc.code
        job.error_message = exc.message[:1000]
        job.duration_ms = max(0, int((perf_counter() - started) * 1000))
        job.finished_at = _now()
        await session.commit()
        raise
    except Exception as exc:
        job.status = "failed"
        job.error_code = "indexing_failed"
        job.error_message = "Source indexing failed unexpectedly."
        job.duration_ms = max(0, int((perf_counter() - started) * 1000))
        job.finished_at = _now()
        await session.commit()
        logger.error(
            "source_indexing_failed",
            extra={
                "project_id": str(project_id),
                "source_id": str(source_id),
                "error_type": type(exc).__name__,
            },
        )
        raise RetrievalError("indexing_failed", "Source indexing failed.", 500) from exc


async def get_indexing_status(
    session: AsyncSession, project_id: UUID, source_id: UUID
) -> IndexingJobResponse:
    source = await session.scalar(
        select(Source.id).where(Source.id == source_id, Source.project_id == project_id)
    )
    if source is None:
        raise RetrievalError("source_not_found", "Source not found in this project.", 404)
    job = (
        await session.execute(
            select(SourceIndexingJob)
            .where(
                SourceIndexingJob.project_id == project_id,
                SourceIndexingJob.source_id == source_id,
            )
            .order_by(SourceIndexingJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if job is None:
        raise RetrievalError("indexing_job_not_found", "Source has not been indexed yet.", 404)
    return _job_response(job)


async def list_source_chunks(
    session: AsyncSession,
    project_id: UUID,
    source_id: UUID,
    *,
    level: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ChunkListResponse:
    source = await session.scalar(
        select(Source.id).where(Source.id == source_id, Source.project_id == project_id)
    )
    if source is None:
        raise RetrievalError("source_not_found", "Source not found in this project.", 404)
    filters = [
        DocumentChunk.project_id == project_id,
        DocumentChunk.source_id == source_id,
    ]
    if level in {"parent", "child"}:
        filters.append(DocumentChunk.level == level)
    total = int((await session.scalar(select(func.count(DocumentChunk.id)).where(*filters))) or 0)
    rows = (
        (
            await session.execute(
                select(DocumentChunk)
                .where(*filters)
                .order_by(DocumentChunk.level.desc(), DocumentChunk.order_index.asc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = [
        ChunkSummaryResponse(
            chunk_id=row.id,
            source_id=row.source_id,
            parent_chunk_id=row.parent_chunk_id,
            level=row.level,  # type: ignore[arg-type]
            chunk_type=row.chunk_type,  # type: ignore[arg-type]
            order_index=row.order_index,
            content=row.content,
            token_count=row.token_count,
            token_count_method=row.token_count_method,  # type: ignore[arg-type]
            heading_path=list(row.heading_path or []),
            source_block_ids=[UUID(bid) for bid in (row.source_block_ids or [])],
            page_start=row.page_start,
            page_end=row.page_end,
            timestamp_start=row.timestamp_start,
            timestamp_end=row.timestamp_end,
            provenance=dict(row.provenance or {}),
        )
        for row in rows
    ]
    return ChunkListResponse(items=items, total=total)


def _build_filter_clauses(
    project_id: UUID,
    filters: RetrievalFilter | None,
) -> tuple[list[str], dict[str, Any]]:
    clauses = ["c.project_id = :project_id", "c.level = 'child'"]
    params: dict[str, Any] = {"project_id": project_id}
    if filters is None:
        return clauses, params
    if filters.source_ids:
        clauses.append("c.source_id = ANY(:source_ids)")
        params["source_ids"] = list(filters.source_ids)
    if filters.source_types:
        clauses.append("c.source_type = ANY(:source_types)")
        params["source_types"] = list(filters.source_types)
    if filters.chunk_types:
        clauses.append("c.chunk_type = ANY(:chunk_types)")
        params["chunk_types"] = list(filters.chunk_types)
    if filters.page_min is not None:
        clauses.append("c.page_end >= :page_min")
        params["page_min"] = filters.page_min
    if filters.page_max is not None:
        clauses.append("c.page_start <= :page_max")
        params["page_max"] = filters.page_max
    if filters.timestamp_min is not None:
        clauses.append("c.timestamp_end >= :timestamp_min")
        params["timestamp_min"] = filters.timestamp_min
    if filters.timestamp_max is not None:
        clauses.append("c.timestamp_start <= :timestamp_max")
        params["timestamp_max"] = filters.timestamp_max
    if filters.heading_prefix:
        clauses.append(
            "lower(array_to_string(ARRAY(SELECT jsonb_array_elements_text("
            "c.heading_path)), ' > ')) LIKE :heading_prefix"
        )
        params["heading_prefix"] = f"{filters.heading_prefix.lower()}%"
    return clauses, params


def _row_to_hit(row: Any, *, score_field: str) -> RetrievalHit:
    score_val = float(row.score)
    return RetrievalHit(
        chunk_id=row.id,
        parent_chunk_id=row.parent_chunk_id,
        source_id=row.source_id,
        source_type=row.source_type,
        display_name=row.display_name or "",
        chunk_type=row.chunk_type,
        content=row.content,
        parent_content=row.parent_content,
        heading_path=list(row.heading_path or []),
        source_block_ids=[UUID(bid) for bid in (row.source_block_ids or [])],
        page_start=row.page_start,
        page_end=row.page_end,
        timestamp_start=row.timestamp_start,
        timestamp_end=row.timestamp_end,
        provenance=dict(row.provenance or {}),
        score=round(score_val, 6),
        dense_score=round(score_val, 6) if score_field == "dense" else None,
        sparse_score=round(score_val, 6) if score_field == "sparse" else None,
    )


async def _pg_dense_search(
    session: AsyncSession,
    *,
    project_id: UUID,
    query_vector: list[float],
    provider: str,
    model: str,
    dimensions: int,
    limit: int,
    filters: RetrievalFilter | None,
    include_parent: bool,
    min_similarity: float = 0.05,
) -> list[RetrievalHit]:
    clauses, params = _build_filter_clauses(project_id, filters)
    params.update(
        {
            "qvec": format_vector_literal(query_vector),
            "provider": provider,
            "model": model,
            "dimensions": dimensions,
            "limit": limit,
        }
    )
    parent_col = "p.content AS parent_content" if include_parent else "NULL::text AS parent_content"
    parent_join = (
        "LEFT JOIN document_chunks p ON p.id = c.parent_chunk_id" if include_parent else ""
    )
    where_sql = " AND ".join(clauses)
    sql = text(
        f"""
        SELECT c.id, c.parent_chunk_id, c.source_id, c.source_type, s.display_name,
               c.chunk_type, c.content, {parent_col}, c.heading_path, c.source_block_ids,
               c.page_start, c.page_end, c.timestamp_start, c.timestamp_end, c.provenance,
               (1.0 - (e.embedding <=> CAST(:qvec AS vector))) AS score
        FROM document_chunks c
        JOIN chunk_embeddings e ON e.chunk_id = c.id
        JOIN sources s ON s.id = c.source_id
        {parent_join}
        WHERE {where_sql}
          AND e.provider = :provider
          AND e.model = :model
          AND e.dimensions = :dimensions
        ORDER BY (e.embedding <=> CAST(:qvec AS vector)) ASC, c.source_id, c.order_index
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, params)).all()
    return [_row_to_hit(r, score_field="dense") for r in rows if float(r.score) >= min_similarity]


async def _pg_sparse_search(
    session: AsyncSession,
    *,
    project_id: UUID,
    query: str,
    limit: int,
    filters: RetrievalFilter | None,
    include_parent: bool,
) -> list[RetrievalHit]:
    tsq = build_pg_tsquery(query)
    if not tsq:
        return []
    clauses, params = _build_filter_clauses(project_id, filters)
    params.update({"tsq": tsq, "limit": limit})
    parent_col = "p.content AS parent_content" if include_parent else "NULL::text AS parent_content"
    parent_join = (
        "LEFT JOIN document_chunks p ON p.id = c.parent_chunk_id" if include_parent else ""
    )
    where_sql = " AND ".join(clauses)
    sql = text(
        f"""
        SELECT c.id, c.parent_chunk_id, c.source_id, c.source_type, s.display_name,
               c.chunk_type, c.content, {parent_col}, c.heading_path, c.source_block_ids,
               c.page_start, c.page_end, c.timestamp_start, c.timestamp_end, c.provenance,
               ts_rank_cd(c.search_vector, to_tsquery('simple', :tsq)) AS score
        FROM document_chunks c
        JOIN sources s ON s.id = c.source_id
        {parent_join}
        WHERE {where_sql}
          AND c.search_vector @@ to_tsquery('simple', :tsq)
        ORDER BY score DESC, c.source_id, c.order_index
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, params)).all()
    return [_row_to_hit(r, score_field="sparse") for r in rows]


async def query_project_chunks(
    session: AsyncSession,
    *,
    project_id: UUID,
    request: RetrievalQueryRequest,
    settings: Settings,
    embedder: EmbeddingProvider | None = None,
    reranker: RerankerProvider | None = None,
) -> RetrievalQueryResponse:
    """Execute dense, sparse, hybrid RRF, reranking, and corrective retrieval on PostgreSQL."""
    started = perf_counter()
    provider = embedder or build_embedding_provider(settings)
    active_reranker = reranker or (
        DeterministicOverlapReranker()
        if (request.enable_rerank or request.mode == "hybrid_rerank")
        else None
    )
    warnings: list[str] = []
    attempts: list[CorrectiveAttempt] = []
    mode = request.mode

    async def run_once(q: str) -> tuple[list[RetrievalHit], int]:
        dense_hits: list[RetrievalHit] = []
        sparse_hits: list[RetrievalHit] = []
        if mode in {"dense", "hybrid", "hybrid_rerank", "hybrid_corrective"}:
            qvec = await provider.embed_text(q)
            dense_hits = await _pg_dense_search(
                session,
                project_id=project_id,
                query_vector=qvec,
                provider=provider.provider_name,
                model=provider.model,
                dimensions=provider.dimensions,
                limit=request.candidate_limit,
                filters=request.filters,
                include_parent=request.include_parent_context,
            )
        if mode in {"sparse", "hybrid", "hybrid_rerank", "hybrid_corrective"}:
            sparse_hits = await _pg_sparse_search(
                session,
                project_id=project_id,
                query=q,
                limit=request.candidate_limit,
                filters=request.filters,
                include_parent=request.include_parent_context,
            )
        if mode == "dense":
            return dense_hits, len(dense_hits)
        if mode == "sparse":
            return sparse_hits, len(sparse_hits)
        fused = reciprocal_rank_fusion(
            dense_hits, sparse_hits, rrf_k=request.rrf_k, top_n=request.candidate_limit
        )
        return fused, len(fused)

    hits, total_candidates = await run_once(request.query)
    confidence, sufficiency = assess_evidence_confidence(request.query, hits)

    if (request.enable_corrective or mode == "hybrid_corrective") and sufficiency != "sufficient":
        attempts.append(
            CorrectiveAttempt(
                attempt=1,
                query=request.query,
                reason=f"initial_{sufficiency}",
                candidate_count=len(hits),
                new_candidates=len(hits),
                confidence=confidence,
            )
        )
        seen_ids = {h.chunk_id for h in hits}
        current_query = request.query
        for attempt_num in range(2, request.max_corrective_attempts + 1):
            expanded, added = expand_query_bounded(current_query)
            if not added:
                break
            more_hits, _ = await run_once(expanded)
            new_hits = [h for h in more_hits if h.chunk_id not in seen_ids]
            for h in new_hits:
                seen_ids.add(h.chunk_id)
            if new_hits:
                hits = reciprocal_rank_fusion(
                    hits, new_hits, rrf_k=request.rrf_k, top_n=request.candidate_limit
                )
            total_candidates = len(hits)
            confidence, sufficiency = assess_evidence_confidence(expanded, hits)
            attempts.append(
                CorrectiveAttempt(
                    attempt=attempt_num,
                    query=expanded,
                    reason=f"expanded_with_{len(added)}_terms",
                    candidate_count=len(hits),
                    new_candidates=len(new_hits),
                    confidence=confidence,
                )
            )
            current_query = expanded
            if sufficiency == "sufficient":
                break

    reranker_used: str | None = None
    reranker_fallback = False
    if (request.enable_rerank or mode == "hybrid_rerank") and hits:
        hits, reranker_used, reranker_fallback = await apply_reranker_safely(
            active_reranker,
            request.query,
            hits,
            max_candidates=request.candidate_limit,
            timeout_seconds=settings.retrieval_rerank_timeout_seconds,
        )
        if reranker_fallback:
            warnings.append("Reranker failed; preserved original hybrid ranking.")

    elapsed_ms = (perf_counter() - started) * 1000
    return RetrievalQueryResponse(
        project_id=project_id,
        query=request.query,
        mode=mode,
        sufficiency=sufficiency,
        confidence=confidence,
        hits=hits[: request.top_k],
        candidate_count=total_candidates,
        latency_ms=round(elapsed_ms, 4),
        reranker_used=reranker_used,
        reranker_fallback=reranker_fallback,
        embedding_provider=provider.provider_name if mode != "sparse" else None,
        embedding_model=provider.model if mode != "sparse" else None,
        embedding_dimensions=provider.dimensions if mode != "sparse" else None,
        corrective_attempts=attempts,
        warnings=warnings,
    )


async def project_has_indexed_sources(
    session: AsyncSession, project_id: UUID, source_ids: list[UUID]
) -> bool:
    if not source_ids:
        return False
    count = await session.scalar(
        select(func.count(func.distinct(DocumentChunk.source_id))).where(
            DocumentChunk.project_id == project_id,
            DocumentChunk.source_id.in_(source_ids),
            DocumentChunk.level == "child",
        )
    )
    return int(count or 0) > 0
