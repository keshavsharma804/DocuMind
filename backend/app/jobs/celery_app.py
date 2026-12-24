"""Celery application configuration with Redis broker and workload-separated queues."""

from __future__ import annotations

import logging

from celery import Celery
from kombu import Queue

from app.core.config import get_settings

# Prevent httpx/httpcore from logging request URLs containing API keys in query strings.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

JOB_QUEUES: tuple[str, ...] = ("default", "indexing", "generation", "intelligence")

TASK_QUEUE_MAP: dict[str, str] = {
    "ingest_source": "default",
    "index_source": "indexing",
    "generate_document": "generation",
    "consistency_analyze": "intelligence",
    "export_document": "default",
}


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery(
        "documind",
        broker=settings.effective_celery_broker_url,
        backend=settings.effective_celery_result_backend,
        include=["app.jobs.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        # Reliability: acknowledge only after task returns; requeue if worker dies mid-task.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        # Bounded execution & graceful shutdown.
        task_soft_time_limit=settings.celery_task_soft_time_limit_seconds,
        task_time_limit=settings.celery_task_time_limit_seconds,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
        task_default_queue="default",
        task_queues=tuple(Queue(name) for name in JOB_QUEUES),
        task_routes={
            "documind.jobs.run_job": {"queue": "default"},
            "documind.jobs.reconcile_stale_jobs": {"queue": "default"},
            "documind.jobs.cleanup_expired_exports": {"queue": "default"},
        },
        beat_schedule={
            "reconcile-stale-jobs": {
                "task": "documind.jobs.reconcile_stale_jobs",
                "schedule": float(settings.job_reconcile_interval_seconds),
                "options": {"queue": "default"},
            },
            "cleanup-expired-exports": {
                "task": "documind.jobs.cleanup_expired_exports",
                "schedule": float(settings.exports_cleanup_interval_seconds),
                "options": {"queue": "default"},
            },
        },
        worker_hijack_root_logger=False,
    )
    return app


celery_app = create_celery_app()
