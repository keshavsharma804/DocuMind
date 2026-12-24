"""Replaceable reranker interface with deterministic offline implementation and safe fallback."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from app.retrieval.lexical import extract_technical_tokens
from app.retrieval.schemas import RetrievalHit


class RerankerProvider(ABC):
    name: str

    @abstractmethod
    async def rerank(self, query: str, candidates: list[RetrievalHit]) -> list[RetrievalHit]:
        """Score and reorder candidates while preserving original scores/ranks/provenance."""


class DeterministicOverlapReranker(RerankerProvider):
    """Lightweight offline reranker scoring exact identifier, phrase, and heading overlap.

    Avoids mandatory cross-encoder downloads during normal tests and offline runs.
    """

    name = "deterministic_overlap"

    def rerank_sync(self, query: str, candidates: list[RetrievalHit]) -> list[RetrievalHit]:
        if not candidates:
            return []
        q_tokens = extract_technical_tokens(query, include_stopwords=False)
        q_set = set(q_tokens)
        q_lower = query.lower().strip()
        scored: list[tuple[float, int, RetrievalHit]] = []
        for idx, hit in enumerate(candidates):
            body_text = hit.content.lower()
            heading_text = " ".join(hit.heading_path).lower()
            body_tokens = set(extract_technical_tokens(body_text, include_stopwords=False))
            heading_tokens = set(extract_technical_tokens(heading_text, include_stopwords=False))

            if q_set:
                body_cov = len(q_set & body_tokens) / len(q_set)
                heading_cov = len(q_set & heading_tokens) / len(q_set)
            else:
                body_cov = 0.0
                heading_cov = 0.0

            # Bonus for exact substring / technical identifier match (e.g. POST /api/v1/...)
            exact_hits = sum(
                1 for tok in q_set if len(tok) >= 3 and (tok in body_text or tok in heading_text)
            )
            exact_ratio = (exact_hits / len(q_set)) if q_set else 0.0
            phrase_bonus = 0.15 if (len(q_lower) >= 6 and q_lower in body_text) else 0.0
            rrf_prior = hit.rrf_score if hit.rrf_score is not None else hit.score

            score = (
                0.45 * body_cov
                + 0.20 * heading_cov
                + 0.20 * exact_ratio
                + phrase_bonus
                + 0.15 * min(1.0, rrf_prior * 25.0)
            )
            scored.append((round(score, 6), idx, hit))

        scored.sort(key=lambda item: (-item[0], item[1]))
        result: list[RetrievalHit] = []
        for rank, (r_score, _orig_idx, hit) in enumerate(scored, start=1):
            result.append(
                hit.model_copy(
                    update={
                        "score": r_score,
                        "rerank_score": r_score,
                        "rerank_rank": rank,
                    }
                )
            )
        return result

    async def rerank(self, query: str, candidates: list[RetrievalHit]) -> list[RetrievalHit]:
        return self.rerank_sync(query, candidates)


async def apply_reranker_safely(
    reranker: RerankerProvider | None,
    query: str,
    candidates: list[RetrievalHit],
    *,
    max_candidates: int = 24,
    timeout_seconds: float = 5.0,
) -> tuple[list[RetrievalHit], str | None, bool]:
    """Run reranking over a bounded prefix with timeout and safe fallback.

    Returns ``(hits, reranker_name, fallback_used)``. On error or timeout,
    the original hybrid ranking is preserved without discarding candidates.
    """
    if reranker is None or not candidates:
        return list(candidates), None, False
    bounded = list(candidates[:max_candidates])
    remainder = list(candidates[max_candidates:])
    try:
        reranked = await asyncio.wait_for(reranker.rerank(query, bounded), timeout=timeout_seconds)
        # Preserve any candidate omitted by a buggy reranker implementation.
        seen = {h.chunk_id for h in reranked}
        for orig in bounded:
            if orig.chunk_id not in seen:
                reranked.append(orig)
        return [*reranked, *remainder], reranker.name, False
    except Exception:
        return list(candidates), reranker.name, True
