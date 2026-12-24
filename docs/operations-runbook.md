# DocuMind — Operations Runbook

## 1. Health & Readiness Checks

```powershell
# All container states
docker compose ps

# Backend readiness (PostgreSQL + Redis)
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready

# Frontend liveness
Invoke-RestMethod http://127.0.0.1:3000/api/health

# Celery worker ping
docker compose exec worker celery -A app.jobs.celery_app:celery_app inspect ping --timeout=5
```

## 2. Inspecting Background Jobs, Queues & Beat

```powershell
# Recent worker & scheduler logs (httpx/httpcore silenced to WARNING)
docker compose logs --tail=50 worker beat

# Queue depths in Redis
docker compose exec redis redis-cli LLEN default
docker compose exec redis redis-cli LLEN indexing
docker compose exec redis redis-cli LLEN generation
docker compose exec redis redis-cli LLEN intelligence
```

- **Automatic stale-job recovery:** Celery Beat triggers `documind.jobs.reconcile_stale_jobs` every `JOB_RECONCILE_INTERVAL_SECONDS` (`60s`), marking stuck `running` jobs whose heartbeat expired as `failed` (`error_code="worker_interrupted"`).
- **Manual project-scoped recovery:** `POST /api/v1/projects/{project_id}/jobs/reconcile` (authenticated owner only).
- **Automatic export TTL cleanup:** Celery Beat triggers `documind.jobs.cleanup_expired_exports` every `EXPORTS_CLEANUP_INTERVAL_SECONDS` (`3600s`), pruning files + sidecars older than `EXPORTS_TTL_HOURS` (`72h`).

## 3. Common Incident Playbooks

- **Worker stopped consuming tasks:** Check `docker compose ps worker`, inspect logs, run `docker compose restart worker`. Jobs in PostgreSQL remain safe and `acks_late` requeues interrupted deliveries.
- **Gemini API 404/429:** Confirm `GEMINI_MODEL=gemini-3.5-flash-lite` (avoid retired `gemini-2.5-flash`). Rate limits classify as retryable (`rate_limited`) with exponential backoff + jitter; provider failures are never silently misreported as live Gemini successes.
- **Export download returns `404`:** Artifact may have been pruned after `EXPORTS_TTL_HOURS` (`72h`), belongs to another project/user, or failed during rendering. Re-submit an `export_document` job for the same immutable `document_id`.
- **Database connection errors:** Check `docker compose logs postgres`, verify disk space, and confirm `alembic current` matches `0007_phase_7_productization`.
