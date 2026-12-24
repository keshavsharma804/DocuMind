"""Dense, sparse, hybrid RRF, reranking, and bounded corrective retrieval engine."""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from time import perf_counter
from uuid import UUID

from app.retrieval.embeddings import (
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
    cosine_similarity,
)
from app.retrieval.lexical import build_search_text, extract_technical_tokens
from app.retrieval.reranker import RerankerProvider, apply_reranker_safely
from app.retrieval.schemas import (
    CorrectiveAttempt,
    DocumentChunkRecord,
    EvidenceSufficiency,
    RetrievalFilter,
    RetrievalHit,
    RetrievalMode,
    RetrievalQueryResponse,
)

# Conservative domain synonym expansions for bounded corrective query reformulation.
_QUERY_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "renew": ("expire", "refresh", "token", "ttl"),
    "credentials": ("token", "jwt", "authentication", "bearer"),
    "logged-in": ("authentication", "session", "access", "token"),
    "flooding": ("rate", "limit", "429", "throttle", "sliding"),
    "customer": ("tenant", "client", "project"),
    "timeout": ("deadline", "seconds", "backoff", "webhook"),
    "retention": ("purge", "years", "days", "compliance"),
    "failover": ("standby", "replica", "rpo", "rto"),
    "cascade": ("foreign", "key", "delete", "references"),
    "speed": ("index", "query", "performance"),
}


def matches_filter(
    chunk: DocumentChunkRecord,
    *,
    project_id: UUID,
    filters: RetrievalFilter | None,
) -> bool:
    if chunk.project_id != project_id:
        return False
    if filters is None:
        return True
    if filters.project_id is not None and chunk.project_id != filters.project_id:
        return False
    if filters.source_ids is not None and chunk.source_id not in filters.source_ids:
        return False
    if filters.source_types is not None and chunk.source_type not in filters.source_types:
        return False
    if filters.chunk_types is not None and chunk.chunk_type not in filters.chunk_types:
        return False
    if filters.heading_prefix:
        joined = " > ".join(chunk.heading_path).lower()
        if not joined.startswith(filters.heading_prefix.lower()):
            return False
    if filters.page_min is not None:
        if chunk.page_end is None or chunk.page_end < filters.page_min:
            return False
    if filters.page_max is not None:
        if chunk.page_start is None or chunk.page_start > filters.page_max:
            return False
    if filters.timestamp_min is not None:
        if chunk.timestamp_end is None or chunk.timestamp_end < filters.timestamp_min:
            return False
    if filters.timestamp_max is not None:
        if chunk.timestamp_start is None or chunk.timestamp_start > filters.timestamp_max:
            return False
    return True


def reciprocal_rank_fusion(
    dense_hits: list[RetrievalHit],
    sparse_hits: list[RetrievalHit],
    *,
    rrf_k: int = 60,
    top_n: int = 24,
) -> list[RetrievalHit]:
    """Combine independent dense and sparse rankings using Reciprocal Rank Fusion."""
    merged: dict[UUID, RetrievalHit] = {}
    rrf_scores: dict[UUID, float] = {}

    for rank, hit in enumerate(dense_hits, start=1):
        cid = hit.chunk_id
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
        merged[cid] = hit.model_copy(
            update={
                "dense_rank": rank,
                "dense_score": hit.dense_score if hit.dense_score is not None else hit.score,
            }
        )

    for rank, hit in enumerate(sparse_hits, start=1):
        cid = hit.chunk_id
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
        if cid in merged:
            merged[cid] = merged[cid].model_copy(
                update={
                    "sparse_rank": rank,
                    "sparse_score": hit.sparse_score if hit.sparse_score is not None else hit.score,
                }
            )
        else:
            merged[cid] = hit.model_copy(
                update={
                    "sparse_rank": rank,
                    "sparse_score": hit.sparse_score if hit.sparse_score is not None else hit.score,
                }
            )

    ranked = sorted(
        merged.values(),
        key=lambda h: (
            -rrf_scores[h.chunk_id],
            h.dense_rank or 999999,
            h.sparse_rank or 999999,
            str(h.chunk_id),
        ),
    )
    results: list[RetrievalHit] = []
    for hit in ranked[:top_n]:
        r_score = round(rrf_scores[hit.chunk_id], 6)
        results.append(hit.model_copy(update={"score": r_score, "rrf_score": r_score}))
    return results


def assess_evidence_confidence(
    query: str,
    hits: list[RetrievalHit],
) -> tuple[float, EvidenceSufficiency]:
    """Compute explicit, measurable retrieval confidence signals.

    This score reflects lexical/rank coverage only and does NOT prove factual correctness.
    """
    if not hits:
        return 0.0, "insufficient_evidence"
    q_tokens = set(extract_technical_tokens(query, include_stopwords=False))
    if not q_tokens:
        return 0.0, "insufficient_evidence"

    top_hits = hits[:3]
    combined_tokens: set[str] = set()
    for hit in top_hits:
        combined_tokens.update(
            extract_technical_tokens(
                f"{' '.join(hit.heading_path)} {hit.content}", include_stopwords=False
            )
        )
    token_coverage = len(q_tokens & combined_tokens) / len(q_tokens)
    best_dense = max((h.dense_score or 0.0) for h in top_hits)
    best_sparse = max((h.sparse_score or 0.0) for h in top_hits)
    dual_match = (
        1.0
        if any(h.dense_rank is not None and h.sparse_rank is not None for h in top_hits)
        else 0.0
    )

    # Combine coverage with normalized dense/sparse agreement signals.
    sparse_norm = min(1.0, best_sparse / 1.5) if best_sparse > 0 else 0.0
    confidence = max(
        0.0,
        min(
            1.0,
            0.50 * token_coverage
            + 0.25 * max(0.0, best_dense)
            + 0.15 * sparse_norm
            + 0.10 * dual_match,
        ),
    )
    confidence = round(confidence, 4)

    if token_coverage == 0.0 and best_dense < 0.25 and best_sparse == 0.0:
        return confidence, "insufficient_evidence"
    if confidence >= 0.45 and (token_coverage >= 0.35 or best_dense >= 0.45):
        return confidence, "sufficient"
    if confidence >= 0.18:
        return confidence, "partial"
    return confidence, "insufficient_evidence"


def expand_query_bounded(query: str, *, max_added_terms: int = 8) -> tuple[str, list[str]]:
    """Expand a weak query with bounded conservative technical synonyms."""
    q_tokens = extract_technical_tokens(query, include_stopwords=False)
    existing = set(q_tokens)
    added: list[str] = []
    for token in q_tokens:
        for syn in _QUERY_EXPANSIONS.get(token, ()):
            if syn not in existing and syn not in added:
                added.append(syn)
            if len(added) >= max_added_terms:
                break
        if len(added) >= max_added_terms:
            break
    if not added:
        return query, []
    return f"{query} {' '.join(added)}", added


@dataclass(slots=True)
class InMemoryRetrievalIndex:
    """In-memory index mirroring PostgreSQL chunks + embeddings for deterministic offline eval."""

    chunks: list[DocumentChunkRecord] = field(default_factory=list)
    embeddings: dict[UUID, list[float]] = field(default_factory=dict)
    source_names: dict[UUID, str] = field(default_factory=dict)
    _parents: dict[UUID, DocumentChunkRecord] = field(init=False, default_factory=dict)
    _children: list[DocumentChunkRecord] = field(init=False, default_factory=list)
    _token_cache: dict[UUID, list[str]] = field(init=False, default_factory=dict)
    _df: dict[str, int] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self._parents = {c.chunk_id: c for c in self.chunks if c.level == "parent"}
        self._children = [c for c in self.chunks if c.level == "child"]
        for c in self._children:
            toks = extract_technical_tokens(
                build_search_text(c.content, c.heading_path), include_stopwords=False
            )
            self._token_cache[c.chunk_id] = toks
            for tok in set(toks):
                self._df[tok] = self._df.get(tok, 0) + 1

    def _to_hit(
        self,
        chunk: DocumentChunkRecord,
        *,
        score: float,
        dense_score: float | None = None,
        sparse_score: float | None = None,
        include_parent: bool = True,
    ) -> RetrievalHit:
        parent_content: str | None = None
        if include_parent and chunk.parent_chunk_id is not None:
            parent = self._parents.get(chunk.parent_chunk_id)
            if parent is not None:
                parent_content = parent.content
        return RetrievalHit(
            chunk_id=chunk.chunk_id,
            parent_chunk_id=chunk.parent_chunk_id,
            source_id=chunk.source_id,
            source_type=chunk.source_type,
            display_name=self.source_names.get(chunk.source_id, ""),
            chunk_type=chunk.chunk_type,
            content=chunk.content,
            parent_content=parent_content,
            heading_path=list(chunk.heading_path),
            source_block_ids=list(chunk.source_block_ids),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            timestamp_start=chunk.timestamp_start,
            timestamp_end=chunk.timestamp_end,
            provenance=dict(chunk.provenance),
            score=round(score, 6),
            dense_score=round(dense_score, 6) if dense_score is not None else None,
            sparse_score=round(sparse_score, 6) if sparse_score is not None else None,
        )

    def search_dense(
        self,
        *,
        project_id: UUID,
        query_vector: list[float],
        limit: int,
        filters: RetrievalFilter | None = None,
        include_parent: bool = True,
        min_similarity: float = 0.05,
    ) -> list[RetrievalHit]:
        scored: list[tuple[float, DocumentChunkRecord]] = []
        for chunk in self._children:
            if not matches_filter(chunk, project_id=project_id, filters=filters):
                continue
            vec = self.embeddings.get(chunk.chunk_id)
            if vec is None:
                continue
            sim = cosine_similarity(query_vector, vec)
            if sim < min_similarity:
                continue
            scored.append((sim, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].source_id, item[1].order_index))
        return [
            self._to_hit(c, score=s, dense_score=s, include_parent=include_parent)
            for s, c in scored[:limit]
        ]

    def search_sparse(
        self,
        *,
        project_id: UUID,
        query: str,
        limit: int,
        filters: RetrievalFilter | None = None,
        include_parent: bool = True,
    ) -> list[RetrievalHit]:
        q_tokens = extract_technical_tokens(query, include_stopwords=False)
        if not q_tokens:
            return []
        n_docs = max(1, len(self._children))
        scored: list[tuple[float, DocumentChunkRecord]] = []
        for chunk in self._children:
            if not matches_filter(chunk, project_id=project_id, filters=filters):
                continue
            doc_tokens = self._token_cache.get(chunk.chunk_id, [])
            if not doc_tokens:
                continue
            doc_set = set(doc_tokens)
            # IDF-weighted technical-token BM25-like score for deterministic offline parity.
            score = 0.0
            for qt in q_tokens:
                if qt in doc_set:
                    tf = doc_tokens.count(qt)
                    df = self._df.get(qt, 1)
                    idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
                    score += idf * (1.0 + math.log(1.0 + tf))
            if score <= 0.0:
                continue
            scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].source_id, item[1].order_index))
        return [
            self._to_hit(c, score=s, sparse_score=s, include_parent=include_parent)
            for s, c in scored[:limit]
        ]


class RetrievalEngine:
    """Orchestrates dense, sparse, hybrid RRF, reranking and bounded corrective retrieval."""

    def __init__(
        self,
        *,
        embedder: EmbeddingProvider | None = None,
        reranker: RerankerProvider | None = None,
        rrf_k: int = 60,
        rerank_timeout_seconds: float = 5.0,
    ) -> None:
        self.embedder = embedder or DeterministicHashEmbeddingProvider()
        self.reranker = reranker
        self.rrf_k = rrf_k
        self.rerank_timeout_seconds = rerank_timeout_seconds

    def query_in_memory_sync(
        self,
        *,
        project_id: UUID,
        index: InMemoryRetrievalIndex,
        query: str,
        mode: RetrievalMode = "hybrid",
        top_k: int = 8,
        candidate_limit: int = 24,
        filters: RetrievalFilter | None = None,
        include_parent_context: bool = True,
        enable_rerank: bool = False,
        enable_corrective: bool = False,
        max_corrective_attempts: int = 2,
    ) -> RetrievalQueryResponse:
        started = perf_counter()
        warnings: list[str] = []
        attempts: list[CorrectiveAttempt] = []

        def run_once(q: str) -> tuple[list[RetrievalHit], int]:
            dense_hits: list[RetrievalHit] = []
            sparse_hits: list[RetrievalHit] = []
            if mode in {"dense", "hybrid", "hybrid_rerank", "hybrid_corrective"}:
                if isinstance(self.embedder, DeterministicHashEmbeddingProvider):
                    qvec = self.embedder.embed_batch_sync([q])[0]
                else:
                    qvec = asyncio.run(self.embedder.embed_text(q))
                dense_hits = index.search_dense(
                    project_id=project_id,
                    query_vector=qvec,
                    limit=candidate_limit,
                    filters=filters,
                    include_parent=include_parent_context,
                )
            if mode in {"sparse", "hybrid", "hybrid_rerank", "hybrid_corrective"}:
                sparse_hits = index.search_sparse(
                    project_id=project_id,
                    query=q,
                    limit=candidate_limit,
                    filters=filters,
                    include_parent=include_parent_context,
                )
            if mode == "dense":
                return dense_hits, len(dense_hits)
            if mode == "sparse":
                return sparse_hits, len(sparse_hits)
            fused = reciprocal_rank_fusion(
                dense_hits, sparse_hits, rrf_k=self.rrf_k, top_n=candidate_limit
            )
            return fused, len(fused)

        hits, total_candidates = run_once(query)
        confidence, sufficiency = assess_evidence_confidence(query, hits)

        # Bounded corrective retrieval loop when enabled and initial confidence is weak.
        if (enable_corrective or mode == "hybrid_corrective") and sufficiency != "sufficient":
            attempts.append(
                CorrectiveAttempt(
                    attempt=1,
                    query=query,
                    reason=f"initial_{sufficiency}",
                    candidate_count=len(hits),
                    new_candidates=len(hits),
                    confidence=confidence,
                )
            )
            seen_ids = {h.chunk_id for h in hits}
            current_query = query
            for attempt_num in range(2, max_corrective_attempts + 1):
                expanded, added = expand_query_bounded(current_query)
                if not added:
                    break
                more_hits, _ = run_once(expanded)
                new_hits = [h for h in more_hits if h.chunk_id not in seen_ids]
                for h in new_hits:
                    seen_ids.add(h.chunk_id)
                if new_hits:
                    hits = reciprocal_rank_fusion(
                        hits, new_hits, rrf_k=self.rrf_k, top_n=candidate_limit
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
        if (enable_rerank or mode == "hybrid_rerank") and self.reranker is not None and hits:
            try:
                reranked = self.reranker.rerank_sync(query, hits[:candidate_limit])  # type: ignore[attr-defined]
                hits = reranked
                reranker_used = self.reranker.name
            except Exception:
                reranker_used = self.reranker.name
                reranker_fallback = True
                warnings.append("Reranker failed; preserved original hybrid ranking.")

        elapsed_ms = (perf_counter() - started) * 1000
        return RetrievalQueryResponse(
            project_id=project_id,
            query=query,
            mode=mode,
            sufficiency=sufficiency,
            confidence=confidence,
            hits=hits[:top_k],
            candidate_count=total_candidates,
            latency_ms=round(elapsed_ms, 4),
            reranker_used=reranker_used,
            reranker_fallback=reranker_fallback,
            embedding_provider=self.embedder.provider_name if mode != "sparse" else None,
            embedding_model=self.embedder.model if mode != "sparse" else None,
            embedding_dimensions=self.embedder.dimensions if mode != "sparse" else None,
            corrective_attempts=attempts,
            warnings=warnings,
        )

    async def rerank_async(
        self,
        query: str,
        hits: list[RetrievalHit],
        *,
        candidate_limit: int = 24,
    ) -> tuple[list[RetrievalHit], str | None, bool]:
        return await apply_reranker_safely(
            self.reranker,
            query,
            hits,
            max_candidates=candidate_limit,
            timeout_seconds=self.rerank_timeout_seconds,
        )
