from typing import get_args
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.planning import service
from app.planning.providers import PlanningProvider
from app.planning.registry import DocumentTypeSpec, get_document_type_registry
from app.planning.schemas import (
    PlanConfigUpdate,
    PlanCreateRequest,
    PlanListResponse,
    PlanResponse,
    PlanRevisionListResponse,
    PlanSectionsUpdate,
    TaskType,
    ValidationResponse,
)

router = APIRouter(tags=["planning"])


class DocumentTypeListResponse(BaseModel):
    items: list[DocumentTypeSpec]
    total: int
    task_types: list[str]


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return str(value) if value else None


def _provider(request: Request) -> PlanningProvider | None:
    return getattr(request.app.state, "planning_provider", None)


@router.get("/document-types", response_model=DocumentTypeListResponse)
async def list_document_types() -> DocumentTypeListResponse:
    items = get_document_type_registry().list()
    return DocumentTypeListResponse(
        items=items,
        total=len(items),
        task_types=list(get_args(TaskType)),
    )


@router.get("/document-types/{document_type}", response_model=DocumentTypeSpec)
async def get_document_type(document_type: str) -> DocumentTypeSpec:
    return get_document_type_registry().get(document_type)


@router.post(
    "/projects/{project_id}/plans",
    response_model=PlanResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_project_owner)],
)
async def create_plan(
    project_id: UUID,
    payload: PlanCreateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> PlanResponse:
    return await service.create_plan(
        session,
        project_id=project_id,
        request=payload,
        settings=_settings(request),
        provider=_provider(request),
        request_id=_request_id(request),
    )


@router.get(
    "/projects/{project_id}/plans",
    response_model=PlanListResponse,
    dependencies=[Depends(require_project_owner)],
)
async def list_plans(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> PlanListResponse:
    return await service.list_plans(session, project_id, limit=limit, offset=offset)


@router.get(
    "/projects/{project_id}/plans/{plan_id}",
    response_model=PlanResponse,
    dependencies=[Depends(require_project_owner)],
)
async def get_plan(
    project_id: UUID,
    plan_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> PlanResponse:
    return await service.get_plan(session, project_id, plan_id)


@router.patch(
    "/projects/{project_id}/plans/{plan_id}/config",
    response_model=PlanResponse,
    dependencies=[Depends(require_project_owner)],
)
async def update_plan_config(
    project_id: UUID,
    plan_id: UUID,
    payload: PlanConfigUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> PlanResponse:
    return await service.update_plan_config(
        session,
        project_id=project_id,
        plan_id=plan_id,
        update=payload,
        request_id=_request_id(request),
    )


@router.patch(
    "/projects/{project_id}/plans/{plan_id}/sections",
    response_model=PlanResponse,
    dependencies=[Depends(require_project_owner)],
)
async def update_plan_sections(
    project_id: UUID,
    plan_id: UUID,
    payload: PlanSectionsUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> PlanResponse:
    return await service.update_plan_sections(
        session,
        project_id=project_id,
        plan_id=plan_id,
        update=payload,
        request_id=_request_id(request),
    )


@router.post(
    "/projects/{project_id}/plans/{plan_id}/approve",
    response_model=PlanResponse,
    dependencies=[Depends(require_project_owner)],
)
async def approve_plan(
    project_id: UUID,
    plan_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> PlanResponse:
    return await service.approve_plan(
        session,
        project_id=project_id,
        plan_id=plan_id,
        request_id=_request_id(request),
    )


@router.get(
    "/projects/{project_id}/plans/{plan_id}/validation",
    response_model=ValidationResponse,
    dependencies=[Depends(require_project_owner)],
)
async def get_plan_validation(
    project_id: UUID,
    plan_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> ValidationResponse:
    return await service.get_plan_validation(session, project_id, plan_id)


@router.get(
    "/projects/{project_id}/plans/{plan_id}/revisions",
    response_model=PlanRevisionListResponse,
    dependencies=[Depends(require_project_owner)],
)
async def list_plan_revisions(
    project_id: UUID,
    plan_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> PlanRevisionListResponse:
    items = await service.list_plan_revisions(session, project_id, plan_id)
    return PlanRevisionListResponse(items=items, total=len(items))
