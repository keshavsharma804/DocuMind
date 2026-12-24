"""Offline unit tests for Celery config, queue routing, error classification & backoff."""

from __future__ import annotations

from app.jobs.celery_app import JOB_QUEUES, TASK_QUEUE_MAP, celery_app
from app.jobs.service import backoff_with_jitter, classify_retryable_error


def test_celery_queues_and_routing_configured():
    assert set(JOB_QUEUES) == {"default", "indexing", "generation", "intelligence"}
    assert TASK_QUEUE_MAP["index_source"] == "indexing"
    assert TASK_QUEUE_MAP["generate_document"] == "generation"
    assert TASK_QUEUE_MAP["consistency_analyze"] == "intelligence"
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_error_classification_and_retry_policy():
    class _Err(Exception):
        def __init__(self, code: str, message: str = "msg", status_code: int = 500):
            self.code = code
            self.message = message
            self.status_code = status_code

    c1, _m1, r1 = classify_retryable_error(TimeoutError("timed out"))
    assert c1 == "task_timeout" and r1 is True

    c2, _m2, r2 = classify_retryable_error(_Err("rate_limited", status_code=429))
    assert c2 == "rate_limited" and r2 is True

    c3, _m3, r3 = classify_retryable_error(
        _Err("missing_payload_field", "bad input", 422)
    )
    assert c3 == "missing_payload_field" and r3 is False

    _c4, m4, r4 = classify_retryable_error(RuntimeError("sensitive secret xyz"))
    assert r4 is False
    assert "secret" not in m4


def test_backoff_with_jitter_is_bounded_and_increasing():
    b1 = backoff_with_jitter(1, base_seconds=1.0, cap_seconds=30.0)
    b3 = backoff_with_jitter(3, base_seconds=1.0, cap_seconds=30.0)
    b10 = backoff_with_jitter(10, base_seconds=1.0, cap_seconds=30.0)
    assert 1 <= b1 <= 2
    assert 4 <= b3 <= 5
    assert 30 <= b10 <= 38


def test_beat_schedule_and_reconcile_route_configured():
    schedule = celery_app.conf.beat_schedule
    assert set(schedule.keys()) == {"reconcile-stale-jobs", "cleanup-expired-exports"}
    entry = schedule["reconcile-stale-jobs"]
    assert entry["task"] == "documind.jobs.reconcile_stale_jobs"
    assert entry["options"]["queue"] == "default"
    assert entry["schedule"] >= 10.0
    assert (
        celery_app.conf.task_routes["documind.jobs.reconcile_stale_jobs"]["queue"]
        == "default"
    )
    cleanup = schedule["cleanup-expired-exports"]
    assert cleanup["task"] == "documind.jobs.cleanup_expired_exports"
    assert cleanup["options"]["queue"] == "default"
    assert cleanup["schedule"] >= 60.0


def test_default_gemini_model_is_current():
    from app.core.config import Settings

    s = Settings(postgres_user="u", postgres_password="p")
    assert s.gemini_model == "gemini-3.5-flash-lite"
    assert s.job_reconcile_interval_seconds >= 10
