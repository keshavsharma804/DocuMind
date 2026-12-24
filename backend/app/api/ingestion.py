from typing import NoReturn
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.ingestion import service
from app.ingestion.extractors.base import ExtractionError
from app.ingestion.schemas import (
    ExtractionStatusResponse,
    SourceContentResponse,
    SourceError,
    SourceListResponse,
    SourceResponse,
    TranscriptSourceRequest,
    WebpageSourceRequest,
    YouTubeSourceRequest,
    block_to_schema,
    job_to_schema,
    source_to_schema,
)

router = APIRouter(
    prefix="/projects",
    tags=["sources"],
    dependencies=[Depends(require_project_owner)],
)


def _http_error(exc: ExtractionError) -> NoReturn:
    if exc.code == "too_large":
        code = 413
    elif exc.code == "unsupported_format":
        code = 415
    else:
        code = 422
    raise HTTPException(status_code=code, detail=exc.message)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found.")


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return str(value) if value else None


def _status_response(
    source: service.Source, jobs: list[service.SourceExtractionJob]
) -> ExtractionStatusResponse:
    return ExtractionStatusResponse(
        source_id=source.id,
        extraction_status=source.extraction_status,  # type: ignore[arg-type]
        extracted_at=source.extracted_at,
        extraction_warnings=list(source.extraction_warnings or []),
        extraction_errors=[SourceError(**item) for item in (source.extraction_errors or [])],
        jobs=[job_to_schema(job) for job in jobs],
    )


@router.post(
    "/{project_id}/sources/upload",
    response_model=SourceResponse,
)
async def upload_source(
    project_id: UUID,
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    display_name: str | None = Form(default=None, min_length=1, max_length=500),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
) -> SourceResponse:
    try:
        source, created = await service.create_upload_source(
            session,
            project_id=project_id,
            upload=file,
            display_name=display_name,
            idempotency_key=idempotency_key,
            settings=_settings(request),
            request_id=_request_id(request),
        )
    except ExtractionError as exc:
        _http_error(exc)
    finally:
        await file.close()
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return source_to_schema(source)


@router.post(
    "/{project_id}/sources/youtube",
    response_model=SourceResponse,
)
async def register_youtube_source(
    project_id: UUID,
    payload: YouTubeSourceRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
) -> SourceResponse:
    try:
        source, created = await service.create_youtube_source(
            session,
            project_id=project_id,
            url=payload.url,
            display_name=payload.display_name,
            language=payload.language,
            idempotency_key=idempotency_key,
            settings=_settings(request),
            request_id=_request_id(request),
        )
    except ExtractionError as exc:
        _http_error(exc)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return source_to_schema(source)


@router.post(
    "/{project_id}/sources/webpage",
    response_model=SourceResponse,
)
async def register_webpage_source(
    project_id: UUID,
    payload: WebpageSourceRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
) -> SourceResponse:
    try:
        source, created = await service.create_webpage_source(
            session,
            project_id=project_id,
            url=payload.url,
            display_name=payload.display_name,
            idempotency_key=idempotency_key,
            settings=_settings(request),
            request_id=_request_id(request),
        )
    except ExtractionError as exc:
        _http_error(exc)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return source_to_schema(source)


@router.post(
    "/{project_id}/sources/transcript",
    response_model=SourceResponse,
)
async def register_transcript_source(
    project_id: UUID,
    payload: TranscriptSourceRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
) -> SourceResponse:
    try:
        source, created = await service.create_transcript_source(
            session,
            project_id=project_id,
            content=payload.content,
            transcript_format=payload.format,
            display_name=payload.display_name,
            idempotency_key=idempotency_key,
            settings=_settings(request),
            request_id=_request_id(request),
        )
    except ExtractionError as exc:
        _http_error(exc)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return source_to_schema(source)


@router.get("/{project_id}/sources", response_model=SourceListResponse)
async def list_sources(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> SourceListResponse:
    items, total = await service.list_sources(session, project_id, limit=limit, offset=offset)
    return SourceListResponse(
        items=[source_to_schema(item) for item in items],
        total=total,
    )


@router.get("/{project_id}/sources/{source_id}", response_model=SourceResponse)
async def get_source(
    project_id: UUID,
    source_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> SourceResponse:
    try:
        source = await service.get_source(session, project_id, source_id)
    except service.SourceNotFoundError as exc:
        raise _not_found() from exc
    return source_to_schema(source)


@router.get(
    "/{project_id}/sources/{source_id}/status",
    response_model=ExtractionStatusResponse,
)
async def get_source_status(
    project_id: UUID,
    source_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> ExtractionStatusResponse:
    try:
        source, jobs = await service.get_source_status(session, project_id, source_id)
    except service.SourceNotFoundError as exc:
        raise _not_found() from exc
    return _status_response(source, jobs)


@router.get(
    "/{project_id}/sources/{source_id}/content",
    response_model=SourceContentResponse,
)
async def get_source_content(
    project_id: UUID,
    source_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> SourceContentResponse:
    try:
        source, blocks = await service.get_source_content(session, project_id, source_id)
    except service.SourceNotFoundError as exc:
        raise _not_found() from exc
    return SourceContentResponse(
        source=source_to_schema(source),
        blocks=[block_to_schema(block) for block in blocks],
    )


@router.delete(
    "/{project_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_source(
    project_id: UUID,
    source_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        await service.delete_source(session, project_id, source_id)
    except service.SourceNotFoundError as exc:
        raise _not_found() from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
