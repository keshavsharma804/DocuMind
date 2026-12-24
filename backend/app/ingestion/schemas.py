from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.models import Source, SourceBlock, SourceExtractionJob
from app.ingestion.normalizer import NormalizedBlock

ExtractionStatus = Literal["pending", "processing", "completed", "partial", "failed"]
TranscriptFormat = Literal["auto", "srt", "vtt", "text"]


class SourceError(BaseModel):
    code: str
    message: str


class SourceResponse(BaseModel):
    source_id: UUID
    project_id: UUID
    source_type: str
    original_filename: str | None
    source_url: str | None
    display_name: str
    extraction_status: ExtractionStatus
    extracted_at: datetime | None
    metadata: dict[str, Any]
    extraction_warnings: list[str]
    extraction_errors: list[SourceError]
    content_hash: str | None
    size_bytes: int | None
    created_at: datetime
    updated_at: datetime


class SourceBlockResponse(BaseModel):
    block_id: UUID
    source_id: UUID
    block_type: str
    content: str
    order_index: int
    heading_path: list[str]
    metadata: dict[str, Any]
    provenance: dict[str, Any]


class SourceContentResponse(BaseModel):
    source: SourceResponse
    blocks: list[SourceBlockResponse]


class SourceListResponse(BaseModel):
    items: list[SourceResponse]
    total: int


class ExtractionJobResponse(BaseModel):
    job_id: UUID
    source_id: UUID
    status: str
    error_code: str | None
    error_message: str | None
    warnings: list[str]
    duration_ms: int | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class ExtractionStatusResponse(BaseModel):
    source_id: UUID
    extraction_status: ExtractionStatus
    extracted_at: datetime | None
    extraction_warnings: list[str]
    extraction_errors: list[SourceError]
    jobs: list[ExtractionJobResponse]


class YouTubeSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=5, max_length=2048)
    display_name: str | None = Field(default=None, min_length=1, max_length=500)
    language: str | None = Field(
        default=None,
        min_length=2,
        max_length=20,
        pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$",
    )


class WebpageSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=5, max_length=2048)
    display_name: str | None = Field(default=None, min_length=1, max_length=500)


class TranscriptSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=2_000_000)
    format: TranscriptFormat = "auto"
    display_name: str | None = Field(default=None, min_length=1, max_length=500)


def source_to_schema(source: Source) -> SourceResponse:
    return SourceResponse(
        source_id=source.id,
        project_id=source.project_id,
        source_type=source.source_type,
        original_filename=source.original_filename,
        source_url=source.source_url,
        display_name=source.display_name,
        extraction_status=source.extraction_status,  # type: ignore[arg-type]
        extracted_at=source.extracted_at,
        metadata=source.source_metadata or {},
        extraction_warnings=list(source.extraction_warnings or []),
        extraction_errors=[SourceError(**item) for item in (source.extraction_errors or [])],
        content_hash=source.content_hash,
        size_bytes=source.size_bytes,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


def block_to_schema(block: NormalizedBlock | SourceBlock) -> SourceBlockResponse:
    if isinstance(block, NormalizedBlock):
        return SourceBlockResponse(
            block_id=block.block_id,
            source_id=block.source_id,
            block_type=block.block_type,
            content=block.content,
            order_index=block.order_index,
            heading_path=block.heading_path,
            metadata=block.metadata,
            provenance=block.provenance,
        )
    return SourceBlockResponse(
        block_id=block.id,
        source_id=block.source_id,
        block_type=block.block_type,
        content=block.content,
        order_index=block.order_index,
        heading_path=list(block.heading_path or []),
        metadata=block.block_metadata or {},
        provenance=block.provenance or {},
    )


def job_to_schema(job: SourceExtractionJob) -> ExtractionJobResponse:
    return ExtractionJobResponse(
        job_id=job.id,
        source_id=job.source_id,
        status=job.status,
        error_code=job.error_code,
        error_message=job.error_message,
        warnings=list(job.warnings or []),
        duration_ms=job.duration_ms,
        started_at=job.started_at,
        finished_at=job.finished_at,
        created_at=job.created_at,
    )
