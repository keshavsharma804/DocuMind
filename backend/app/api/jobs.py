"""Authenticated, project-scoped background job management API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_project_owner
from app.auth.models import User
from app.core.config import Settings
from app.db import get_session
from app.jobs import service
from app.jobs.schemas import (
    JobListResponse,
    JobReconcileResponse,
    JobResponse,
    JobResultResponse,
    JobSubmitRequest,
)

router = APIRouter(
    prefix="/projects/{project_id}/jobs",
    tags=["jobs"],
    dependencies=[Depends(require_project_owner)],
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("", response_model=JobResponse)
async def submit_job(
    project_id: UUID,
    payload: JobSubmitRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobResponse:
    job, created = await service.submit_job(
        session,
        project_id=project_id,
        owner=current_user,
        request=payload,
        settings=_settings(request),
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return job


@router.get("", response_model=JobListResponse)
async def list_jobs(
    project_id: UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    job_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobListResponse:
    return await service.list_jobs(
        session,
        project_id=project_id,
        owner=current_user,
        status_filter=status_filter,
        job_type=job_type,
        limit=limit,
        offset=offset,
    )


@router.post("/reconcile", response_model=JobReconcileResponse)
async def reconcile_stale_jobs(
    project_id: UUID,
    request: Request,
    stale_timeout_seconds: int | None = Query(default=None, ge=10, le=86400),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobReconcileResponse:
    timeout = stale_timeout_seconds or _settings(request).job_stale_timeout_seconds
    return await service.reconcile_stale_jobs(
        session,
        project_id=project_id,
        owner=current_user,
        stale_timeout_seconds=timeout,
    )


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    project_id: UUID,
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobResponse:
    return await service.get_job(session, project_id=project_id, owner=current_user, job_id=job_id)


@router.get("/{job_id}/result", response_model=JobResultResponse)
async def get_job_result(
    project_id: UUID,
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobResultResponse:
    return await service.get_job_result(
        session, project_id=project_id, owner=current_user, job_id=job_id
    )


@router.post("/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(
    project_id: UUID,
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobResponse:
    return await service.cancel_job(
        session, project_id=project_id, owner=current_user, job_id=job_id
    )


@router.post("/{job_id}/retry", response_model=JobResponse)
async def retry_job(
    project_id: UUID,
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobResponse:
    return await service.retry_job(
        session, project_id=project_id, owner=current_user, job_id=job_id
    )
