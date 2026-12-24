"""Celery task execution reusing existing Phase 2–6 services directly.

Guarantees:
- Atomic claim via ``SELECT ... FOR UPDATE SKIP LOCKED`` so concurrent workers never double-run.
- Check cancellation before & between stages.
- Update ``heartbeat_at`` and real ``progress_percent``/``progress_stage``.
- Commit actual domain result to PostgreSQL BEFORE marking
  ``status='completed', progress_percent=100``.
- Exponential backoff with jitter for transient retryable errors only.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.models import BackgroundJob
from app.core.config import Settings, get_settings
from app.db import create_engine
from app.exports.service import export_document_version
from app.exports.storage import cleanup_expired_exports
from app.generation.providers import HeuristicGenerationProvider
from app.generation.schemas import GenerationStartRequest
from app.generation.service import start_generation
from app.ingestion.service import create_transcript_source
from app.intelligence.service import run_consistency_analysis
from app.jobs.celery_app import celery_app
from app.jobs.service import (
    backoff_with_jitter,
    classify_retryable_error,
    reconcile_all_stale_jobs,
)
from app.retrieval.service import index_source

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


async def _is_cancelled(session_factory: async_sessionmaker, job_id: UUID) -> bool:
    async with session_factory() as s:
        status = await s.scalar(select(BackgroundJob.status).where(BackgroundJob.id == job_id))
        return status == "cancelled"


async def _update_progress(
    session_factory: async_sessionmaker,
    job_id: UUID,
    *,
    percent: int,
    stage: str,
) -> None:
    async with session_factory() as s:
        row = (
            await s.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
        ).scalar_one_or_none()
        if row is not None and row.status == "running":
            row.progress_percent = max(0, min(99, percent))  # 100 only after result committed!
            row.progress_stage = stage
            row.heartbeat_at = _now()
            row.updated_at = _now()
            await s.commit()


async def _execute_job_async(job_id: UUID, settings: Settings) -> dict[str, Any]:
    engine = create_engine(settings)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        # 1. Atomically claim queued job using row lock (prevents duplicate concurrent execution).
        async with session_factory() as s:
            row = (
                await s.execute(
                    select(BackgroundJob)
                    .where(BackgroundJob.id == job_id)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if row is None:
                return {"skipped": True, "reason": "not_found_or_locked"}
            if row.status in {"completed", "cancelled"}:
                return {"skipped": True, "reason": f"already_{row.status}"}
            if row.status != "queued":
                return {"skipped": True, "reason": f"status_{row.status}"}

            now = _now()
            row.status = "running"
            row.attempts = int(row.attempts) + 1
            row.progress_percent = 5
            row.progress_stage = "starting"
            row.started_at = row.started_at or now
            row.heartbeat_at = now
            row.updated_at = now
            job_type = row.job_type
            project_id = row.project_id
            payload = dict(row.payload or {})
            attempts = int(row.attempts)
            max_attempts = int(row.max_attempts)
            await s.commit()

        logger.info(
            "job_started",
            extra={
                "job_id": str(job_id),
                "project_id": str(project_id),
                "stage": job_type,
                "attempts": attempts,
            },
        )

        # 2. Dispatch to existing Phase 2–6 domain service.
        try:
            if await _is_cancelled(session_factory, job_id):
                return {"cancelled": True}

            result_data: dict[str, Any]
            if job_type == "ingest_source":
                content = str(payload.get("content", "")).strip()
                if not content:
                    err = ValueError("Missing 'content' in ingest_source payload.")
                    err.code = "missing_payload_field"  # type: ignore[attr-defined]
                    raise err
                await _update_progress(session_factory, job_id, percent=25, stage="extracting")
                async with session_factory() as s:
                    src, created = await create_transcript_source(
                        s,
                        project_id=project_id,
                        content=content,
                        transcript_format=str(payload.get("format", "auto")),
                        display_name=payload.get("display_name"),
                        idempotency_key=payload.get("idempotency_key"),
                        settings=settings,
                    )
                    result_data = {
                        "source_id": str(src.id),
                        "created": created,
                        "extraction_status": src.extraction_status,
                    }

            elif job_type == "index_source":
                raw_sid = payload.get("source_id")
                if not raw_sid:
                    err = ValueError("Missing 'source_id' in index_source payload.")
                    err.code = "missing_payload_field"  # type: ignore[attr-defined]
                    raise err
                await _update_progress(session_factory, job_id, percent=25, stage="chunking")
                async with session_factory() as s:
                    idx_job = await index_source(
                        s,
                        project_id=project_id,
                        source_id=UUID(str(raw_sid)),
                        settings=settings,
                        force_reindex=bool(payload.get("force_reindex", False)),
                    )
                    result_data = idx_job.model_dump(mode="json")

            elif job_type == "generate_document":
                raw_pid = payload.get("plan_id")
                if not raw_pid:
                    err = ValueError("Missing 'plan_id' in generate_document payload.")
                    err.code = "missing_payload_field"  # type: ignore[attr-defined]
                    raise err
                await _update_progress(session_factory, job_id, percent=20, stage="generating")
                async with session_factory() as s:
                    gen_req = GenerationStartRequest(
                        allow_explanations=payload.get("allow_explanations"),
                        target_section_ids=payload.get("target_section_ids"),
                        retrieval_mode=payload.get("retrieval_mode", "auto"),
                    )
                    gen_provider = (
                        HeuristicGenerationProvider()
                        if payload.get("provider") == "heuristic"
                        else None
                    )
                    gen_job = await start_generation(
                        s,
                        project_id=project_id,
                        plan_id=UUID(str(raw_pid)),
                        request=gen_req,
                        settings=settings,
                        provider=gen_provider,
                    )
                    if gen_job.status == "failed":
                        err = RuntimeError(gen_job.error_message or "Document generation failed.")
                        err.code = gen_job.error_code or "generation_failed"  # type: ignore[attr-defined]
                        raise err
                    requested_provider = str(payload.get("provider", "auto"))
                    result_data = {
                        "generation_id": str(gen_job.generation_id),
                        "status": gen_job.status,
                        "document_id": str(gen_job.document_id) if gen_job.document_id else None,
                        "document_version": gen_job.document_version,
                        "provider_used": gen_job.provider,
                        "model_used": gen_job.model,
                        "fallback_used": (
                            requested_provider == "auto"
                            and bool(settings.gemini_api_key or settings.groq_api_key)
                            and gen_job.provider == "heuristic"
                        ),
                    }

            elif job_type == "consistency_analyze":
                await _update_progress(session_factory, job_id, percent=30, stage="analyzing")
                async with session_factory() as s:
                    findings = await run_consistency_analysis(s, project_id)
                    result_data = {
                        "finding_count": len(findings),
                        "categories": sorted({f.category for f in findings}),
                    }

            elif job_type == "export_document":
                raw_did = payload.get("document_id")
                fmt = str(payload.get("format", "md")).lower()
                if not raw_did:
                    err = ValueError("Missing 'document_id' in export_document payload.")
                    err.code = "missing_payload_field"  # type: ignore[attr-defined]
                    raise err
                if fmt not in {"md", "docx", "pdf"}:
                    err = ValueError(f"Unsupported export format '{fmt}'.")
                    err.code = "unsupported_export_format"  # type: ignore[attr-defined]
                    raise err
                await _update_progress(
                    session_factory, job_id, percent=35, stage="rendering_export"
                )
                async with session_factory() as s:
                    artifact, _bytes = await export_document_version(
                        s,
                        project_id=project_id,
                        document_id=UUID(str(raw_did)),
                        fmt=fmt,  # type: ignore[arg-type]
                        settings=settings,
                    )
                    result_data = artifact.model_dump(mode="json")

            else:
                err = ValueError(f"Unsupported job type '{job_type}'.")
                err.code = "unsupported_job_type"  # type: ignore[attr-defined]
                raise err

            # Check cancellation checkpoint before marking completed.
            if await _is_cancelled(session_factory, job_id):
                return {"cancelled": True}

            # 3. Persist result FIRST and mark completed + 100% atomically.
            async with session_factory() as s:
                row = (
                    await s.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
                ).scalar_one_or_none()
                if row is not None and row.status != "cancelled":
                    row.result = result_data
                    row.status = "completed"
                    row.progress_percent = 100
                    row.progress_stage = "completed"
                    row.error_code = None
                    row.error_message = None
                    row.heartbeat_at = _now()
                    row.finished_at = _now()
                    row.updated_at = _now()
                    await s.commit()
            logger.info(
                "job_completed",
                extra={"job_id": str(job_id), "project_id": str(project_id), "stage": job_type},
            )
            return result_data

        except Exception as exc:
            code, safe_msg, retryable = classify_retryable_error(exc)
            should_retry = retryable and attempts < max_attempts
            async with session_factory() as s:
                row = (
                    await s.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
                ).scalar_one_or_none()
                if row is not None and row.status != "cancelled":
                    row.error_code = code
                    row.error_message = safe_msg
                    row.heartbeat_at = _now()
                    row.updated_at = _now()
                    if should_retry:
                        row.status = "queued"
                        row.progress_stage = "retrying"
                    else:
                        row.status = "failed"
                        row.progress_stage = "failed"
                        row.finished_at = _now()
                    await s.commit()
            logger.warning(
                "job_failed",
                extra={
                    "job_id": str(job_id),
                    "project_id": str(project_id),
                    "error_code": code,
                    "attempts": attempts,
                },
            )
            return {
                "failed": True,
                "error_code": code,
                "retry": should_retry,
                "countdown": backoff_with_jitter(attempts) if should_retry else 0,
            }
    finally:
        await engine.dispose()


async def _reconcile_stale_async(settings: Settings) -> dict[str, Any]:
    engine = create_engine(settings)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as s:
            outcome = await reconcile_all_stale_jobs(
                s, stale_timeout_seconds=settings.job_stale_timeout_seconds
            )
            if outcome.reconciled_count:
                logger.warning(
                    "stale_jobs_reconciled",
                    extra={
                        "reconciled_count": outcome.reconciled_count,
                        "job_ids": [str(jid) for jid in outcome.job_ids],
                    },
                )
            return outcome.model_dump(mode="json")
    finally:
        await engine.dispose()


@celery_app.task(bind=True, name="documind.jobs.run_job")
def run_job(self: Any, job_id_str: str) -> dict[str, Any]:
    """Celery task wrapper executing the async PostgreSQL job pipeline."""
    settings = get_settings()
    outcome = asyncio.run(_execute_job_async(UUID(job_id_str), settings))
    if outcome.get("retry"):
        countdown = int(outcome.get("countdown", 2))
        raise self.retry(countdown=countdown)
    return outcome


@celery_app.task(name="documind.jobs.reconcile_stale_jobs")
def reconcile_stale_jobs_task() -> dict[str, Any]:
    """Periodic Celery Beat task sweeping stuck ``running`` jobs across all projects."""
    settings = get_settings()
    return asyncio.run(_reconcile_stale_async(settings))


@celery_app.task(name="documind.jobs.cleanup_expired_exports")
def cleanup_expired_exports_task() -> dict[str, Any]:
    """Periodic Celery Beat task pruning expired export artifacts beyond ``exports_ttl_hours``."""
    settings = get_settings()
    removed = cleanup_expired_exports(settings)
    if removed:
        logger.info("expired_exports_cleaned", extra={"removed_count": removed})
    return {"removed_count": removed, "ttl_hours": settings.exports_ttl_hours}
