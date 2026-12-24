"""PostgreSQL-authoritative background job lifecycle, retry, cancel & recovery service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.auth.models import BackgroundJob, User
from app.core.config import Settings
from app.jobs.celery_app import TASK_QUEUE_MAP, celery_app
from app.jobs.schemas import (
    JobListResponse,
    JobReconcileResponse,
    JobResponse,
    JobResultResponse,
    JobSubmitRequest,
)

logger = logging.getLogger(__name__)


class JobError(AuthError):
    """Structured HTTP error for job operations."""


def _now() -> datetime:
    return datetime.now(UTC)


def job_response(row: BackgroundJob) -> JobResponse:
    return JobResponse(
        job_id=row.id,
        project_id=row.project_id,
        job_type=row.job_type,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        progress_percent=int(row.progress_percent),
        progress_stage=row.progress_stage,
        idempotency_key=row.idempotency_key,
        attempts=int(row.attempts),
        max_attempts=int(row.max_attempts),
        result=row.result,
        error_code=row.error_code,
        error_message=row.error_message,
        heartbeat_at=row.heartbeat_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def dispatch_job_to_celery(job_id: UUID, job_type: str) -> str | None:
    """Enqueue the job on its workload-appropriate Redis/Celery queue."""
    queue = TASK_QUEUE_MAP.get(job_type, "default")
    async_result = celery_app.send_task(
        "documind.jobs.run_job",
        args=[str(job_id)],
        queue=queue,
    )
    return str(async_result.id) if async_result and async_result.id else None


async def submit_job(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner: User,
    request: JobSubmitRequest,
    settings: Settings,
    enqueue: bool = True,
) -> tuple[JobResponse, bool]:
    """Create a persistent job row and enqueue it.

    Returns ``(job_response, created)``. Duplicate ``idempotency_key`` within the same
    project returns the existing job without re-enqueueing (``created=False``).
    """
    if request.idempotency_key:
        existing = (
            await session.execute(
                select(BackgroundJob).where(
                    BackgroundJob.project_id == project_id,
                    BackgroundJob.idempotency_key == request.idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return job_response(existing), False

    now = _now()
    row = BackgroundJob(
        id=uuid4(),
        project_id=project_id,
        owner_id=owner.id,
        job_type=request.job_type,
        status="queued",
        idempotency_key=request.idempotency_key,
        progress_percent=0,
        progress_stage="queued",
        payload=dict(request.payload),
        result=None,
        attempts=0,
        max_attempts=request.max_attempts or settings.job_default_max_attempts,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if request.idempotency_key:
            existing = (
                await session.execute(
                    select(BackgroundJob).where(
                        BackgroundJob.project_id == project_id,
                        BackgroundJob.idempotency_key == request.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return job_response(existing), False
        raise

    if enqueue:
        try:
            task_id = dispatch_job_to_celery(row.id, row.job_type)
            row.celery_task_id = task_id
            row.updated_at = _now()
            await session.commit()
        except Exception as exc:
            logger.error(
                "job_enqueue_failed",
                extra={
                    "job_id": str(row.id),
                    "project_id": str(project_id),
                    "error_type": type(exc).__name__,
                },
            )
            row.status = "failed"
            row.error_code = "broker_unavailable"
            row.error_message = "Unable to enqueue job to background broker."
            row.finished_at = _now()
            row.updated_at = _now()
            await session.commit()

    await session.refresh(row)
    return job_response(row), True


async def _get_owned_job(
    session: AsyncSession, project_id: UUID, owner: User, job_id: UUID
) -> BackgroundJob:
    row = (
        await session.execute(
            select(BackgroundJob).where(
                BackgroundJob.id == job_id,
                BackgroundJob.project_id == project_id,
                BackgroundJob.owner_id == owner.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise JobError("job_not_found", "Job not found.", 404)
    return row


async def list_jobs(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner: User,
    status_filter: str | None = None,
    job_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> JobListResponse:
    filters = [
        BackgroundJob.project_id == project_id,
        BackgroundJob.owner_id == owner.id,
    ]
    if status_filter:
        filters.append(BackgroundJob.status == status_filter)
    if job_type:
        filters.append(BackgroundJob.job_type == job_type)
    total = int((await session.scalar(select(func.count(BackgroundJob.id)).where(*filters))) or 0)
    rows = (
        (
            await session.execute(
                select(BackgroundJob)
                .where(*filters)
                .order_by(BackgroundJob.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return JobListResponse(items=[job_response(r) for r in rows], total=total)


async def get_job(
    session: AsyncSession, *, project_id: UUID, owner: User, job_id: UUID
) -> JobResponse:
    return job_response(await _get_owned_job(session, project_id, owner, job_id))


async def get_job_result(
    session: AsyncSession, *, project_id: UUID, owner: User, job_id: UUID
) -> JobResultResponse:
    row = await _get_owned_job(session, project_id, owner, job_id)
    if row.status != "completed" or row.result is None:
        raise JobError(
            "job_result_not_ready",
            f"Job result is not available while status is '{row.status}'.",
            409,
        )
    return JobResultResponse(
        job_id=row.id,
        project_id=row.project_id,
        job_type=row.job_type,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        result=dict(row.result),
    )


async def cancel_job(
    session: AsyncSession, *, project_id: UUID, owner: User, job_id: UUID
) -> JobResponse:
    row = await _get_owned_job(session, project_id, owner, job_id)
    if row.status in {"completed", "failed", "cancelled"}:
        raise JobError(
            "job_already_finished",
            f"Job is already '{row.status}' and cannot be cancelled.",
            409,
        )
    was_queued = row.status == "queued"
    row.status = "cancelled"
    row.progress_stage = "cancelled"
    row.finished_at = _now()
    row.updated_at = _now()
    task_id = row.celery_task_id
    await session.commit()
    await session.refresh(row)

    # Best-effort revoke for queued tasks so worker skips execution promptly.
    if was_queued and task_id:
        try:
            celery_app.control.revoke(task_id, terminate=False)
        except Exception:
            pass
    return job_response(row)


async def retry_job(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner: User,
    job_id: UUID,
    enqueue: bool = True,
) -> JobResponse:
    row = await _get_owned_job(session, project_id, owner, job_id)
    if row.status != "failed":
        raise JobError(
            "job_not_retryable",
            f"Only failed jobs can be retried (current status: '{row.status}').",
            409,
        )
    if int(row.attempts) >= int(row.max_attempts):
        # Allow explicit operator retry by raising max_attempts by 1 when exhausted.
        row.max_attempts = int(row.attempts) + 1
    row.status = "queued"
    row.progress_percent = 0
    row.progress_stage = "queued_for_retry"
    row.error_code = None
    row.error_message = None
    row.finished_at = None
    row.updated_at = _now()
    await session.commit()

    if enqueue:
        try:
            row.celery_task_id = dispatch_job_to_celery(row.id, row.job_type)
            row.updated_at = _now()
            await session.commit()
        except Exception:
            row.status = "failed"
            row.error_code = "broker_unavailable"
            row.error_message = "Unable to re-enqueue job to background broker."
            row.finished_at = _now()
            await session.commit()

    await session.refresh(row)
    return job_response(row)


async def _reconcile_stale_rows(
    session: AsyncSession,
    *,
    stale_timeout_seconds: int,
    project_id: UUID | None = None,
    owner_id: UUID | None = None,
) -> JobReconcileResponse:
    """Shared stale-job sweep using ``SELECT ... FOR UPDATE SKIP LOCKED``.

    Never touches ``completed``, ``failed``, ``cancelled``, or active ``running`` jobs
    whose heartbeat is newer than ``stale_timeout_seconds``.
    """
    cutoff = _now() - timedelta(seconds=stale_timeout_seconds)
    filters = [BackgroundJob.status == "running"]
    if project_id is not None:
        filters.append(BackgroundJob.project_id == project_id)
    if owner_id is not None:
        filters.append(BackgroundJob.owner_id == owner_id)
    rows = (
        (
            await session.execute(
                select(BackgroundJob).where(*filters).with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    reconciled: list[UUID] = []
    now = _now()
    for row in rows:
        last_beat = row.heartbeat_at or row.started_at or row.created_at
        if last_beat <= cutoff:
            row.status = "failed"
            row.progress_stage = "worker_interrupted"
            row.error_code = "worker_interrupted"
            row.error_message = (
                f"Worker stopped responding for over {stale_timeout_seconds}s before job completed."
            )
            row.finished_at = now
            row.updated_at = now
            reconciled.append(row.id)
    if reconciled:
        await session.commit()
    return JobReconcileResponse(reconciled_count=len(reconciled), job_ids=reconciled)


async def reconcile_stale_jobs(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner: User,
    stale_timeout_seconds: int,
) -> JobReconcileResponse:
    """Detect and fail stuck ``running`` jobs for one owned project."""
    return await _reconcile_stale_rows(
        session,
        stale_timeout_seconds=stale_timeout_seconds,
        project_id=project_id,
        owner_id=owner.id,
    )


async def reconcile_all_stale_jobs(
    session: AsyncSession,
    *,
    stale_timeout_seconds: int,
) -> JobReconcileResponse:
    """Periodic Celery Beat sweep across all projects."""
    return await _reconcile_stale_rows(session, stale_timeout_seconds=stale_timeout_seconds)


def classify_retryable_error(exc: Exception) -> tuple[str, str, bool]:
    """Return ``(error_code, safe_message, retryable)`` without leaking secrets/content."""
    code = getattr(exc, "code", None)
    status_code = getattr(exc, "status_code", None)
    if isinstance(exc, TimeoutError):
        return "task_timeout", "Background task exceeded its timeout.", True
    if code in {"rate_limited", "provider_timeout", "provider_unavailable", "network_error"}:
        return str(code), "Transient upstream error; eligible for retry.", True
    if status_code in {429, 502, 503, 504}:
        return str(code or "upstream_unavailable"), "Transient service error.", True
    if code in {
        "source_not_found",
        "plan_not_found",
        "plan_not_approved",
        "selected_source_missing",
        "validation_error",
        "unsupported_job_type",
        "missing_payload_field",
    }:
        return str(code), getattr(exc, "message", "Invalid job input."), False
    return str(code or "job_execution_failed"), "Background job failed during execution.", False


def backoff_with_jitter(attempt: int, base_seconds: float = 1.0, cap_seconds: float = 30.0) -> int:
    """Compute bounded exponential backoff with deterministic floor + small jitter."""
    import random

    raw = min(cap_seconds, base_seconds * (2 ** max(0, attempt - 1)))
    return max(1, int(raw + random.uniform(0.0, raw * 0.25)))
