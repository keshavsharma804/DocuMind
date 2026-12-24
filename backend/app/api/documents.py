"""Project-scoped Milestone C routes for section-level editing and document exports."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.documents import service as doc_service
from app.documents.schemas import (
    DocumentSectionDetail,
    DocumentSectionListResponse,
    ExportArtifactResponse,
    ExportFormat,
    SectionEditRequest,
    SectionEditResponse,
    SectionRevisionListResponse,
)
from app.exports import service as export_service

router = APIRouter(
    tags=["documents"],
    dependencies=[Depends(require_project_owner)],
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get(
    "/projects/{project_id}/documents/{document_id}/sections",
    response_model=DocumentSectionListResponse,
)
async def list_document_sections(
    project_id: UUID,
    document_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> DocumentSectionListResponse:
    return await doc_service.get_document_sections(session, project_id, document_id)


@router.get(
    "/projects/{project_id}/documents/{document_id}/sections/{section_id}",
    response_model=DocumentSectionDetail,
)
async def get_document_section(
    project_id: UUID,
    document_id: UUID,
    section_id: str,
    session: AsyncSession = Depends(get_session),
) -> DocumentSectionDetail:
    return await doc_service.get_document_section(session, project_id, document_id, section_id)


@router.patch(
    "/projects/{project_id}/documents/{document_id}/sections/{section_id}",
    response_model=SectionEditResponse,
)
async def edit_document_section(
    project_id: UUID,
    document_id: UUID,
    section_id: str,
    payload: SectionEditRequest,
    session: AsyncSession = Depends(get_session),
) -> SectionEditResponse:
    return await doc_service.edit_document_section(
        session, project_id, document_id, section_id, payload
    )


@router.get(
    "/projects/{project_id}/documents/{document_id}/sections/{section_id}/revisions",
    response_model=SectionRevisionListResponse,
)
async def list_section_revisions(
    project_id: UUID,
    document_id: UUID,
    section_id: str,
    session: AsyncSession = Depends(get_session),
) -> SectionRevisionListResponse:
    return await doc_service.get_section_revisions(session, project_id, document_id, section_id)


@router.post(
    "/projects/{project_id}/documents/{document_id}/export",
    response_model=ExportArtifactResponse,
)
async def create_document_export(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    fmt: ExportFormat = Query(default="md", alias="format"),
    session: AsyncSession = Depends(get_session),
) -> ExportArtifactResponse:
    artifact, _bytes = await export_service.export_document_version(
        session,
        project_id=project_id,
        document_id=document_id,
        fmt=fmt,
        settings=_settings(request),
    )
    return artifact


@router.get("/projects/{project_id}/documents/{document_id}/export")
async def download_document_export(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    fmt: ExportFormat = Query(default="md", alias="format"),
    session: AsyncSession = Depends(get_session),
) -> Response:
    artifact, content = await export_service.export_document_version(
        session,
        project_id=project_id,
        document_id=document_id,
        fmt=fmt,
        settings=_settings(request),
    )
    return Response(
        content=content,
        media_type=artifact.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
            "X-Document-Version": str(artifact.document_version),
            "X-Export-Id": artifact.export_id,
            "X-Export-SHA256": artifact.sha256,
        },
    )


@router.get("/projects/{project_id}/exports/{export_id}/download")
async def download_persisted_export(
    project_id: UUID,
    export_id: str,
    request: Request,
) -> Response:
    meta, content = export_service.get_persisted_export(
        _settings(request), project_id=project_id, export_id=export_id
    )
    return Response(
        content=content,
        media_type=str(meta.get("media_type", "application/octet-stream")),
        headers={
            "Content-Disposition": f'attachment; filename="{meta.get("filename", "export")}"',
            "X-Document-Version": str(meta.get("document_version", "")),
            "X-Export-SHA256": str(meta.get("sha256", "")),
        },
    )
