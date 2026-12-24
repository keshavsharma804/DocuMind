# Phase 7 Milestone B Verification — Background Jobs, Celery + Redis Worker

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**API Version:** `0.7.1` (65 OpenAPI paths, 6 `/jobs` routes)  
**Migration Head:** `0007_phase_7_productization` (no new migration needed; `background_jobs` already created in `0007`)  
**Decision:** `MILESTONE_B_ACCEPTED_WITH_LIMITATIONS`

## 1. Architecture Summary

- **Celery application (`backend/app/jobs/celery_app.py`)**:
  - `celery==5.7.0` with Redis broker (`redis://.../0`) and result backend (`redis://.../1`).
  - Four workload-separated queues: `default`, `indexing`, `generation`, `intelligence`.
  - Reliability defaults: `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, soft/hard time limits (`120s`/`180s`), `stop_grace_period: 30s`.
  - Silenced `httpx` and `httpcore` loggers to `WARNING` in both FastAPI (`logging.py`) and Celery (`celery_app.py`) so API keys in URL query strings are never logged.
- **PostgreSQL-authoritative job service (`backend/app/jobs/service.py`)**:
  - Reuses the existing `background_jobs` table from migration `0007`.
  - Lifecycle: `queued → running → completed` (`progress_percent=100` set **only after** result is persisted and committed to PostgreSQL), `queued/running → failed`, `queued/running → cancelled`.
  - Idempotency via unique `(project_id, idempotency_key)` returning `200` on replay (`201` on new).
  - Atomic claim via `SELECT ... FOR UPDATE SKIP LOCKED` prevents concurrent double execution.
  - Exponential backoff with jitter for transient errors (`rate_limited`, `provider_timeout`, `network_error`, `task_timeout`, `502`/`503`/`504`).
  - Stale-job reconciliation (`POST /jobs/reconcile`) marks stuck `running` jobs whose heartbeat expired as `failed` (`error_code="worker_interrupted"`).
- **Task execution (`backend/app/jobs/tasks.py`)**:
  - Reuses existing Phase 2–6 services directly: `ingest_source` (`create_transcript_source`), `index_source` (`retrieval.service.index_source`), `generate_document` (`generation.service.start_generation`), `consistency_analyze` (`intelligence.service.run_consistency_analysis`).
  - Propagates `generate_document` failures (`gen_job.status == "failed"`) onto the background job instead of falsely marking it `completed`.
- **Docker Compose (`docker-compose.yml`)**:
  - Added `worker` service consuming `default,indexing,generation,intelligence` with concurrency `2`, `stop_grace_period: 30s`, and `celery inspect ping` healthcheck.
- **APIs (`backend/app/api/jobs.py`, all guarded by `require_project_owner`)**:
  - `POST /api/v1/projects/{project_id}/jobs`
  - `GET /api/v1/projects/{project_id}/jobs`
  - `GET /api/v1/projects/{project_id}/jobs/{job_id}`
  - `GET /api/v1/projects/{project_id}/jobs/{job_id}/result`
  - `POST /api/v1/projects/{project_id}/jobs/{job_id}/cancel`
  - `POST /api/v1/projects/{project_id}/jobs/{job_id}/retry`
  - `POST /api/v1/projects/{project_id}/jobs/reconcile`

## 2. Verification Results

- **Ruff check / format**: `All checks passed!`, `143 files already formatted`.
- **Offline pytest**: **`263 passed, 22 skipped, 1 warning in 11.53s`**.
- **Docker build (`migrate`, `backend`, `worker`, `tests`)**: succeeded (`celery==5.7.0`, `kombu==5.7.0`, `packaging==26.3` aligned across locks).
- **Docker stack**: `postgres`, `redis`, `backend`, `worker`, `frontend` all **healthy**; `migrate` exited `0`.
- **Health & OpenAPI**: `/api/v1/health/live` & `/ready` `ok`; OpenAPI version **`0.7.1`**, **65 paths** (6 `/jobs` routes).
- **Live Docker integration suite**: **`285 passed, 0 failed, 0 skipped, 2 warnings in 39.87s`** against real PostgreSQL 16 + `pgvector`, Redis, and the running Celery `worker` container.
  - Verified live Celery execution of `ingest_source`, `index_source` (including live `gemini-embedding-001` 768 dims inside the worker!), `consistency_analyze`, and `generate_document`.
  - Verified idempotency replay (`200`), classified failure (`missing_payload_field`, progress `< 100`), `409` on unready result, retry (`attempts >= 2`), cancel queued (`200`), repeat cancel (`409`), stale running job reconciliation (`worker_interrupted`), `401` unauthenticated, and `404` cross-user / cross-project isolation.
- **Graceful restart**: `docker compose restart worker backend` succeeded cleanly.
- **Security log audit**: silenced `httpx`/`httpcore` loggers to `WARNING` in both FastAPI and Celery so query-string API keys are never logged.

## 3. Defects Caught & Fixed During Verification

1. **Dependency lock alignment**: `kombu[redis]` pinned `packaging==26.3` (down from `26.4`); aligned `backend/requirements-test.lock` to `packaging==26.3`.
2. **Task keyword mismatch**: `create_transcript_source` expects `transcript_format=`, not `fmt=`; fixed in `backend/app/jobs/tasks.py`.
3. **API key URL logging leak**: `httpx` INFO log emitted `?key=...` on live Gemini embedding call inside the Celery worker; silenced `httpx`/`httpcore` to `WARNING` in both `backend/app/core/logging.py` and `backend/app/jobs/celery_app.py`.
4. **Generation failure propagation**: `generate_document` task previously wrapped a failed `gen_job` as a completed background job; updated to raise and mark the background job `failed` with `gen_job.error_code`.

## 4. Known Limitations

1. **No automatic Celery Beat schedule for stale-job reconciliation** — `POST /jobs/reconcile` works deterministically, but automatic periodic sweeping is not yet scheduled.
2. **`export_document` job type reserved for Milestone C** — enum/queue exists; PDF/DOCX/Markdown exports are not yet implemented.
3. **Live `gemini-2.5-flash` text generation returned HTTP 404** during the worker test run (model endpoint mismatch in current Gemini key/project; `provider: "heuristic"` is supported and verified). Embeddings (`gemini-embedding-001`) succeeded with HTTP 200.
4. **Two harmless warnings**: Starlette `httpx2` deprecation and SQLAlchemy `SAWarning: Did not recognize type 'vector'`.
