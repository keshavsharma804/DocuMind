"""Project-scoped Phase 5 retrieval and indexing API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.retrieval import service
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.evaluation import evaluate_all_modes
from app.retrieval.reranker import RerankerProvider
from app.retrieval.schemas import (
    ChunkingConfig,
    ChunkListResponse,
    IndexingJobResponse,
    RetrievalEvaluationReport,
    RetrievalQueryRequest,
    RetrievalQueryResponse,
)

router = APIRouter(
    tags=["retrieval"],
    dependencies=[Depends(require_project_owner)],
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _embedder(request: Request) -> EmbeddingProvider | None:
    return getattr(request.app.state, "embedding_provider", None)


def _reranker(request: Request) -> RerankerProvider | None:
    return getattr(request.app.state, "reranker_provider", None)


@router.post(
    "/projects/{project_id}/sources/{source_id}/index",
    response_model=IndexingJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def index_source(
    project_id: UUID,
    source_id: UUID,
    request: Request,
    payload: ChunkingConfig | None = None,
    session: AsyncSession = Depends(get_session),
) -> IndexingJobResponse:
    return await service.index_source(
        session,
        project_id=project_id,
        source_id=source_id,
        settings=_settings(request),
        embedder=_embedder(request),
        chunking_config=payload,
        force_reindex=False,
    )


@router.post(
    "/projects/{project_id}/sources/{source_id}/reindex",
    response_model=IndexingJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def reindex_source(
    project_id: UUID,
    source_id: UUID,
    request: Request,
    payload: ChunkingConfig | None = None,
    session: AsyncSession = Depends(get_session),
) -> IndexingJobResponse:
    return await service.index_source(
        session,
        project_id=project_id,
        source_id=source_id,
        settings=_settings(request),
        embedder=_embedder(request),
        chunking_config=payload,
        force_reindex=True,
    )


@router.get(
    "/projects/{project_id}/sources/{source_id}/indexing-status",
    response_model=IndexingJobResponse,
)
async def get_indexing_status(
    project_id: UUID,
    source_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> IndexingJobResponse:
    return await service.get_indexing_status(session, project_id, source_id)


@router.get(
    "/projects/{project_id}/sources/{source_id}/chunks",
    response_model=ChunkListResponse,
)
async def list_source_chunks(
    project_id: UUID,
    source_id: UUID,
    level: str | None = Query(default=None, pattern="^(parent|child)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> ChunkListResponse:
    return await service.list_source_chunks(
        session, project_id, source_id, level=level, limit=limit, offset=offset
    )


@router.post(
    "/projects/{project_id}/retrieval/query",
    response_model=RetrievalQueryResponse,
)
async def query_retrieval(
    project_id: UUID,
    payload: RetrievalQueryRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> RetrievalQueryResponse:
    return await service.query_project_chunks(
        session,
        project_id=project_id,
        request=payload,
        settings=_settings(request),
        embedder=_embedder(request),
        reranker=_reranker(request),
    )


@router.get(
    "/projects/{project_id}/retrieval/evaluation",
    response_model=RetrievalEvaluationReport,
)
async def get_retrieval_evaluation(
    project_id: UUID,
    top_k: int = Query(default=5, ge=1, le=20),
) -> RetrievalEvaluationReport:
    # Runs the deterministic offline synthetic evaluation harness (no network calls).
    return evaluate_all_modes(top_k=top_k)
