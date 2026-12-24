from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.generation import service
from app.generation.providers import GenerationProvider
from app.generation.schemas import (
    GeneratedDocumentListResponse,
    GeneratedDocumentResponse,
    GeneratedSectionListResponse,
    GeneratedSectionResponse,
    GenerationErrorListResponse,
    GenerationJobResponse,
    GenerationListResponse,
    GenerationStartRequest,
    KnowledgeExtractionResponse,
)

router = APIRouter(
    tags=["generation"],
    dependencies=[Depends(require_project_owner)],
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return str(value) if value else None


def _provider(request: Request) -> GenerationProvider | None:
    return getattr(request.app.state, "generation_provider", None)


def _embedder(request: Request):
    return getattr(request.app.state, "embedding_provider", None)


def _reranker(request: Request):
    return getattr(request.app.state, "reranker_provider", None)


@router.post(
    "/projects/{project_id}/plans/{plan_id}/generations",
    response_model=GenerationJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_generation(
    project_id: UUID,
    plan_id: UUID,
    request: Request,
    payload: GenerationStartRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobResponse:
    return await service.start_generation(
        session,
        project_id=project_id,
        plan_id=plan_id,
        request=payload,
        settings=_settings(request),
        provider=_provider(request),
        embedder=_embedder(request),
        reranker=_reranker(request),
        request_id=_request_id(request),
    )


@router.get(
    "/projects/{project_id}/generations",
    response_model=GenerationListResponse,
)
async def list_generations(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> GenerationListResponse:
    return await service.list_generations(session, project_id, limit=limit, offset=offset)


@router.get(
    "/projects/{project_id}/generations/{generation_id}",
    response_model=GenerationJobResponse,
)
async def get_generation(
    project_id: UUID,
    generation_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> GenerationJobResponse:
    return await service.get_generation(session, project_id, generation_id)


@router.get(
    "/projects/{project_id}/generations/{generation_id}/sections",
    response_model=GeneratedSectionListResponse,
)
async def list_generation_sections(
    project_id: UUID,
    generation_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> GeneratedSectionListResponse:
    return await service.list_generation_sections(session, project_id, generation_id)


@router.get(
    "/projects/{project_id}/generations/{generation_id}/sections/{section_id}",
    response_model=GeneratedSectionResponse,
)
async def get_generation_section(
    project_id: UUID,
    generation_id: UUID,
    section_id: str,
    session: AsyncSession = Depends(get_session),
) -> GeneratedSectionResponse:
    return await service.get_generation_section(session, project_id, generation_id, section_id)


@router.get(
    "/projects/{project_id}/generations/{generation_id}/knowledge",
    response_model=KnowledgeExtractionResponse,
)
async def get_generation_knowledge(
    project_id: UUID,
    generation_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeExtractionResponse:
    return await service.get_generation_knowledge(session, project_id, generation_id)


@router.get(
    "/projects/{project_id}/generations/{generation_id}/errors",
    response_model=GenerationErrorListResponse,
)
async def get_generation_errors(
    project_id: UUID,
    generation_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> GenerationErrorListResponse:
    return await service.get_generation_errors(session, project_id, generation_id)


@router.post(
    "/projects/{project_id}/generations/{generation_id}/cancel",
    response_model=GenerationJobResponse,
)
async def cancel_generation(
    project_id: UUID,
    generation_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> GenerationJobResponse:
    return await service.cancel_generation(
        session,
        project_id,
        generation_id,
    )


@router.get(
    "/projects/{project_id}/documents",
    response_model=GeneratedDocumentListResponse,
)
async def list_documents(
    project_id: UUID,
    plan_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> GeneratedDocumentListResponse:
    return await service.list_documents(
        session,
        project_id,
        plan_id=plan_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/projects/{project_id}/documents/{document_id}",
    response_model=GeneratedDocumentResponse,
)
async def get_document(
    project_id: UUID,
    document_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> GeneratedDocumentResponse:
    return await service.get_document(session, project_id, document_id)
