import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ingestion import registry
from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    IngestionLimits,
)
from app.ingestion.models import Source, SourceBlock, SourceExtractionJob
from app.ingestion.normalizer import normalize_blocks
from app.ingestion.security import (
    parse_youtube_url,
    sanitize_display_name,
    sanitize_filename,
    spool_upload,
    validate_public_url,
)

logger = logging.getLogger(__name__)

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_ERROR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,200}$")


class SourceNotFoundError(Exception):
    """Raised when a source does not exist inside the requested project."""


def limits_from_settings(settings: Settings) -> IngestionLimits:
    return IngestionLimits(
        max_upload_bytes=settings.ingestion_max_upload_bytes,
        max_url_bytes=settings.ingestion_max_url_bytes,
        max_archive_entries=settings.ingestion_max_archive_entries,
        max_archive_uncompressed_bytes=settings.ingestion_max_archive_uncompressed_bytes,
        max_archive_depth=settings.ingestion_max_archive_depth,
        max_spreadsheet_rows=settings.ingestion_max_spreadsheet_rows,
        max_url_redirects=settings.ingestion_max_url_redirects,
        max_text_chars=settings.ingestion_max_text_chars,
        url_timeout_seconds=settings.ingestion_url_timeout_seconds,
    )


def normalize_idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _IDEMPOTENCY_RE.fullmatch(cleaned):
        raise ExtractionError(
            "invalid_idempotency_key",
            "Idempotency-Key must be 1-200 URL-safe characters.",
        )
    return cleaned


def _now() -> datetime:
    return datetime.now(UTC)


def _sanitize_text(value: Any, *, max_length: int = 500) -> str:
    cleaned = _CONTROL_RE.sub(" ", str(value or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_length]


def _sanitize_warnings(warnings: list[str]) -> list[str]:
    sanitized: list[str] = []
    for warning in warnings[:100]:
        text = _sanitize_text(warning)
        if text:
            sanitized.append(text)
    return sanitized


def _sanitize_errors(errors: list[dict[str, str]]) -> list[dict[str, str]]:
    sanitized: list[dict[str, str]] = []
    for error in errors[:20]:
        code = str(error.get("code") or "extraction_error")
        if not _ERROR_CODE_RE.fullmatch(code):
            code = "extraction_error"
        message = _sanitize_text(error.get("message")) or "Extraction failed."
        sanitized.append({"code": code, "message": message})
    return sanitized


async def _find_by_idempotency(session: AsyncSession, project_id: UUID, key: str) -> Source | None:
    return await session.scalar(
        select(Source)
        .where(Source.project_id == project_id, Source.idempotency_key == key)
        .limit(1)
    )


async def _insert_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    source_type: str,
    original_filename: str | None,
    source_url: str | None,
    display_name: str,
    metadata: dict[str, Any],
    size_bytes: int | None,
    content_hash: str | None,
    idempotency_key: str | None,
) -> tuple[Source, SourceExtractionJob | None]:
    if idempotency_key is not None:
        existing = await _find_by_idempotency(session, project_id, idempotency_key)
        if existing is not None:
            return existing, None
    now = _now()
    source = Source(
        id=uuid4(),
        project_id=project_id,
        source_type=source_type,
        original_filename=original_filename,
        source_url=source_url,
        display_name=display_name,
        extraction_status="pending",
        extracted_at=None,
        source_metadata=dict(metadata),
        extraction_warnings=[],
        extraction_errors=[],
        content_hash=content_hash,
        size_bytes=size_bytes,
        idempotency_key=idempotency_key,
        created_at=now,
        updated_at=now,
    )
    job = SourceExtractionJob(
        id=uuid4(),
        source_id=source.id,
        status="pending",
        warnings=[],
        created_at=now,
    )
    session.add_all([source, job])
    try:
        await session.flush()
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if idempotency_key is not None:
            existing = await _find_by_idempotency(session, project_id, idempotency_key)
            if existing is not None:
                return existing, None
        raise
    await session.refresh(source)
    return source, job


async def _run_extraction(
    session: AsyncSession,
    source: Source,
    job: SourceExtractionJob,
    context: ExtractionContext,
    settings: Settings,
    request_id: str | None,
) -> Source:
    started_at = _now()
    source.extraction_status = "processing"
    source.updated_at = started_at
    job.status = "processing"
    job.started_at = started_at
    await session.commit()

    started = perf_counter()
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(registry.default_registry.extract, context),
            timeout=settings.ingestion_extraction_timeout_seconds,
        )
    except TimeoutError:
        result = ExtractionResult()
        result.add_error(
            "extraction_timeout",
            "Source extraction exceeded the configured timeout.",
        )
    except ExtractionError as exc:
        result = ExtractionResult()
        result.add_error(exc.code, exc.message)
    except Exception as exc:
        logger.error(
            "source_extraction_failed",
            extra={
                "request_id": request_id,
                "source_id": str(source.id),
                "project_id": str(source.project_id),
                "source_type": source.source_type,
                "error_type": type(exc).__name__,
            },
        )
        result = ExtractionResult()
        result.add_error(
            "internal_error",
            "An unexpected error occurred during extraction.",
        )
    result.finalize_status()

    blocks = normalize_blocks(source.id, result.blocks)
    if source.source_type in {"youtube", "transcript"} and blocks:
        from app.ingestion.transcript_normalizer import (
            RawTranscriptSegment,
            classify_transcript_error,
            normalize_transcript,
        )

        raw_segments = [
            RawTranscriptSegment(
                segment_id=str(blk.block_id),
                source_id=str(blk.source_id),
                text=blk.content,
                start_ms=(
                    blk.metadata.get("start_ms")
                    if isinstance(blk.metadata.get("start_ms"), int)
                    else None
                ),
                end_ms=(
                    blk.metadata.get("end_ms")
                    if isinstance(blk.metadata.get("end_ms"), int)
                    else None
                ),
                speaker=(
                    str(blk.metadata["speaker"])
                    if blk.metadata.get("speaker") is not None
                    else None
                ),
                order_index=blk.order_index,
                metadata=dict(blk.metadata),
            )
            for blk in blocks
        ]
        norm_result = normalize_transcript(raw_segments)
        for blk, seg in zip(blocks, norm_result.segments, strict=True):
            meta = dict(blk.metadata or {})
            meta["original_text"] = seg.original_text
            meta["timestamp_status"] = seg.timestamp_status
            blk.metadata = meta
            if seg.normalized_text:
                blk.content = seg.normalized_text
        if norm_result.warnings:
            for warn in norm_result.warnings:
                result.warnings.append(warn)
        if result.errors:
            result.metadata = dict(result.metadata or {})
            result.metadata["error_disposition"] = classify_transcript_error(
                str(result.errors[0].get("code") or "")
            )
        from app.ingestion.video_understanding import analyze_normalized_transcript

        video_bundle = analyze_normalized_transcript(norm_result.segments)
        result.metadata = dict(result.metadata or {})
        result.metadata["video_understanding"] = video_bundle.model_dump(mode="json")

        # Phase 10D: bounded frame extraction + vision analysis for locally
        # accessible video files. Transcript-only sources (YouTube without a
        # downloaded video, manual transcripts) have no video_path and skip
        # this block entirely, so ordinary ingestion is unaffected.
        video_path = context.video_path
        if (
            video_path is not None
            and video_path.is_file()
            and "video_understanding" in (result.metadata or {})
        ):
            try:
                from app.ingestion.frame_extraction import (
                    extract_frames_with_ffmpeg,
                    select_bounded_frames,
                )
                from app.ingestion.vision_analysis import analyze_extracted_frames

                plan = select_bounded_frames(
                    source_id=str(source.id),
                    missing_visuals=video_bundle.missing_visuals,
                    chapters=video_bundle.chapters,
                    source_duration_ms=None,
                )
                if plan.supported and plan.frames:
                    extracted_frames, frame_bytes, ffmpeg_warnings = await asyncio.to_thread(
                        extract_frames_with_ffmpeg,
                        video_path=video_path,
                        plan=plan,
                    )
                    for warning in ffmpeg_warnings:
                        result.warnings.append(warning)

                    vision_result = await analyze_extracted_frames(
                        settings=settings,
                        frames=extracted_frames,
                        frame_bytes=frame_bytes,
                        source_id=str(source.id),
                    )
                    for warning in vision_result.warnings:
                        result.warnings.append(warning)

                    bundle_dict = dict(result.metadata.get("video_understanding") or {})
                    existing_obs = list(bundle_dict.get("visual_observations") or [])
                    for observation in vision_result.observations:
                        existing_obs.append(observation.model_dump(mode="json"))
                    bundle_dict["visual_observations"] = existing_obs
                    bundle_dict["vision_provider"] = vision_result.provider_used
                    bundle_dict["vision_model"] = vision_result.model_used
                    bundle_dict["vision_requests"] = vision_result.total_requests
                    bundle_dict["vision_latency_ms"] = vision_result.total_latency_ms
                    if vision_result.total_cost_usd is not None:
                        bundle_dict["vision_cost_usd"] = vision_result.total_cost_usd
                    result.metadata["video_understanding"] = bundle_dict
            except Exception as exc:  # vision must never break ingestion
                logger.warning(
                    "vision_analysis_skipped",
                    extra={
                        "request_id": request_id,
                        "source_id": str(source.id),
                        "project_id": str(source.project_id),
                        "error": str(exc),
                    },
                )
                result.warnings.append(f"Vision analysis unavailable: {exc}")
    max_chars = context.limits.max_text_chars
    if sum(len(block.content) for block in blocks) > max_chars:
        oversized = ExtractionResult(metadata=dict(result.metadata), warnings=result.warnings)
        oversized.add_error(
            "too_large",
            f"Extracted content exceeds the maximum of {max_chars} characters.",
        )
        result = oversized
        blocks = []

    errors = _sanitize_errors(result.errors)
    warnings = _sanitize_warnings(result.warnings)
    status = result.status if result.errors else ("partial" if warnings else "completed")
    if result.errors:
        status = "failed"
    elif warnings:
        status = "partial"
    finished_at = _now()
    duration_ms = max(0, round((perf_counter() - started) * 1000))

    metadata = dict(source.source_metadata or {})
    metadata.update(result.metadata or {})
    result_bytes = result.metadata.get("bytes") if isinstance(result.metadata, dict) else None
    if isinstance(result_bytes, int) and result_bytes >= 0:
        source.size_bytes = result_bytes
    source.source_metadata = metadata
    source.extraction_status = status
    source.extracted_at = finished_at
    source.updated_at = finished_at
    source.extraction_warnings = warnings
    source.extraction_errors = errors

    await session.execute(delete(SourceBlock).where(SourceBlock.source_id == source.id))
    if blocks:
        session.add_all(
            [
                SourceBlock(
                    id=block.block_id,
                    source_id=block.source_id,
                    block_type=block.block_type,
                    content=block.content,
                    order_index=block.order_index,
                    heading_path=block.heading_path,
                    block_metadata=block.metadata,
                    provenance=block.provenance,
                )
                for block in blocks
            ]
        )
    job.status = status
    job.warnings = warnings
    job.error_code = errors[0]["code"] if errors else None
    job.error_message = errors[0]["message"] if errors else None
    job.duration_ms = duration_ms
    job.finished_at = finished_at
    await session.commit()
    await session.refresh(source)

    logger.info(
        "source_extracted",
        extra={
            "request_id": request_id,
            "source_id": str(source.id),
            "job_id": str(job.id),
            "project_id": str(source.project_id),
            "source_type": source.source_type,
            "extraction_status": status,
            "block_count": len(blocks),
            "duration_ms": duration_ms,
            "error_code": errors[0]["code"] if errors else None,
        },
    )
    return source


async def create_upload_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    upload: UploadFile,
    display_name: str | None,
    idempotency_key: str | None,
    settings: Settings,
    request_id: str | None = None,
) -> tuple[Source, bool]:
    key = normalize_idempotency_key(idempotency_key)
    if key is not None:
        existing = await _find_by_idempotency(session, project_id, key)
        if existing is not None:
            return existing, False
    filename = sanitize_filename(upload.filename)
    if not filename:
        raise ExtractionError("invalid_file", "Provide a file with a filename.")
    limits = limits_from_settings(settings)
    async with spool_upload(upload, limits.max_upload_bytes) as spooled:
        data = spooled.read_bytes()
        try:
            detection = await asyncio.wait_for(
                asyncio.to_thread(registry.default_registry.detect, filename, data),
                timeout=settings.ingestion_extraction_timeout_seconds,
            )
        except TimeoutError as exc:
            raise ExtractionError(
                "extraction_timeout", "Content inspection exceeded the configured timeout."
            ) from exc
        metadata = dict(detection.metadata)
        source, job = await _insert_source(
            session,
            project_id=project_id,
            source_type=detection.source_type,
            original_filename=filename,
            source_url=None,
            display_name=sanitize_display_name(display_name, filename),
            metadata=metadata,
            size_bytes=spooled.size,
            content_hash=hashlib.sha256(data).hexdigest(),
            idempotency_key=key,
        )
        if job is None:
            return source, False
        context = ExtractionContext(
            source_id=source.id,
            source_type=detection.source_type,
            filename=filename,
            data=data,
            metadata=metadata,
            limits=limits,
        )
        await _run_extraction(session, source, job, context, settings, request_id)
        return source, True


async def create_youtube_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    url: str,
    display_name: str | None,
    language: str | None,
    idempotency_key: str | None,
    settings: Settings,
    request_id: str | None = None,
    video_path: Path | None = None,
) -> tuple[Source, bool]:
    key = normalize_idempotency_key(idempotency_key)
    if key is not None:
        existing = await _find_by_idempotency(session, project_id, key)
        if existing is not None:
            return existing, False
    video_id = parse_youtube_url(url)
    cleaned_url = url.strip()
    limits = limits_from_settings(settings)
    metadata: dict[str, Any] = {"format": "youtube", "video_id": video_id}
    if language:
        metadata["language"] = language
    source, job = await _insert_source(
        session,
        project_id=project_id,
        source_type="youtube",
        original_filename=None,
        source_url=cleaned_url,
        display_name=sanitize_display_name(display_name, cleaned_url),
        metadata=metadata,
        size_bytes=None,
        content_hash=None,
        idempotency_key=key,
    )
    if job is None:
        return source, False
    context = ExtractionContext(
        source_id=source.id,
        source_type="youtube",
        url=cleaned_url,
        video_path=video_path,
        metadata=dict(metadata),
        limits=limits,
    )
    await _run_extraction(session, source, job, context, settings, request_id)
    return source, True


async def create_webpage_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    url: str,
    display_name: str | None,
    idempotency_key: str | None,
    settings: Settings,
    request_id: str | None = None,
) -> tuple[Source, bool]:
    key = normalize_idempotency_key(idempotency_key)
    if key is not None:
        existing = await _find_by_idempotency(session, project_id, key)
        if existing is not None:
            return existing, False
    cleaned_url, hostname, _ = validate_public_url(url)
    limits = limits_from_settings(settings)
    metadata: dict[str, Any] = {"format": "webpage", "host": hostname}
    source, job = await _insert_source(
        session,
        project_id=project_id,
        source_type="webpage",
        original_filename=None,
        source_url=cleaned_url,
        display_name=sanitize_display_name(display_name, cleaned_url),
        metadata=metadata,
        size_bytes=None,
        content_hash=None,
        idempotency_key=key,
    )
    if job is None:
        return source, False
    context = ExtractionContext(
        source_id=source.id,
        source_type="webpage",
        url=cleaned_url,
        metadata=dict(metadata),
        limits=limits,
    )
    await _run_extraction(session, source, job, context, settings, request_id)
    return source, True


async def create_transcript_source(
    session: AsyncSession,
    *,
    project_id: UUID,
    content: str,
    transcript_format: str,
    display_name: str | None,
    idempotency_key: str | None,
    settings: Settings,
    request_id: str | None = None,
    video_path: Path | None = None,
) -> tuple[Source, bool]:
    key = normalize_idempotency_key(idempotency_key)
    if key is not None:
        existing = await _find_by_idempotency(session, project_id, key)
        if existing is not None:
            return existing, False
    if not content.strip():
        raise ExtractionError("malformed_content", "Transcript content is empty.")
    if len(content) > settings.ingestion_max_transcript_chars:
        raise ExtractionError(
            "too_large",
            "Transcript exceeds the configured character limit.",
        )
    data = content.encode("utf-8")
    if len(data) > settings.ingestion_max_upload_bytes:
        raise ExtractionError("too_large", "Transcript exceeds the configured size limit.")
    limits = limits_from_settings(settings)
    metadata: dict[str, Any] = {
        "format": "transcript",
        "transcript_format": transcript_format,
    }
    source, job = await _insert_source(
        session,
        project_id=project_id,
        source_type="transcript",
        original_filename=None,
        source_url=None,
        display_name=sanitize_display_name(display_name, "Manual transcript"),
        metadata=metadata,
        size_bytes=len(data),
        content_hash=hashlib.sha256(data).hexdigest(),
        idempotency_key=key,
    )
    if job is None:
        return source, False
    context = ExtractionContext(
        source_id=source.id,
        source_type="transcript",
        data=data,
        video_path=video_path,
        metadata=dict(metadata),
        limits=limits,
    )
    await _run_extraction(session, source, job, context, settings, request_id)
    return source, True


async def get_source(session: AsyncSession, project_id: UUID, source_id: UUID) -> Source:
    source = await session.scalar(
        select(Source).where(Source.id == source_id, Source.project_id == project_id)
    )
    if source is None:
        raise SourceNotFoundError()
    return source


async def list_sources(
    session: AsyncSession,
    project_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Source], int]:
    total = await session.scalar(
        select(func.count(Source.id)).where(Source.project_id == project_id)
    )
    rows = await session.scalars(
        select(Source)
        .where(Source.project_id == project_id)
        .order_by(Source.created_at.desc(), Source.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), int(total or 0)


async def get_source_content(
    session: AsyncSession, project_id: UUID, source_id: UUID
) -> tuple[Source, list[SourceBlock]]:
    source = await get_source(session, project_id, source_id)
    blocks = await session.scalars(
        select(SourceBlock)
        .where(SourceBlock.source_id == source.id)
        .order_by(SourceBlock.order_index.asc())
    )
    return source, list(blocks)


async def get_source_status(
    session: AsyncSession, project_id: UUID, source_id: UUID
) -> tuple[Source, list[SourceExtractionJob]]:
    source = await get_source(session, project_id, source_id)
    jobs = await session.scalars(
        select(SourceExtractionJob)
        .where(SourceExtractionJob.source_id == source.id)
        .order_by(SourceExtractionJob.created_at.desc(), SourceExtractionJob.id.desc())
    )
    return source, list(jobs)


async def delete_source(session: AsyncSession, project_id: UUID, source_id: UUID) -> None:
    source = await get_source(session, project_id, source_id)
    await session.delete(source)
    await session.commit()
