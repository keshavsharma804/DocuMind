# Phase 7 Milestone B Remediation Verification

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**Decision:** `B_REMEDIATION_ACCEPTED`

## 1. B-R1 — Live Gemini Text Generation (HTTP 404 Root Cause & Fix)

- **Root cause:** Querying `GET https://generativelanguage.googleapis.com/v1beta/models` (with `x-goog-api-key`, never logging the key) confirmed that `gemini-2.5-flash` returned HTTP `404` with the Google API message:  
  `"This model models/gemini-2.5-flash is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite for the latest features and improvements."`
  Both `gemini-2.5-flash-lite` and `gemini-2.0-flash` also returned `404` on this API key/project, while `gemini-3.5-flash-lite` returned `200 OK` in `~1000 ms` with clean structured JSON output and `finishReason: STOP`.
- **Changes made:**
  - Updated configurable default `gemini_model` from `gemini-2.5-flash` to `gemini-3.5-flash-lite` in `backend/app/core/config.py`, `docker-compose.yml`, and `.env.example`.
  - Updated `generate_document` Celery task result metadata in `backend/app/jobs/tasks.py` to record `provider_used`, `model_used`, and `fallback_used` explicitly so a heuristic fallback can never be misreported as a live Gemini success.
  - Added unit test `test_default_gemini_model_is_current` in `tests/jobs/test_jobs_unit.py`.
- **Live verification (through Celery worker):**
  - Submitted `generate_document` job `385e490d-e6d2-4ffd-bc7f-b9ca153af3c5` to the running Docker Celery `worker` with default `provider="auto"` and `retrieval_mode="lexical"`.
  - Result: `status="completed"`, `provider_used="gemini"`, `model_used="gemini-3.5-flash-lite"`, `fallback_used=false`, `document_id="73ad9859-0d5c-432b-bc31-06c5985f6ccf"`, `document_version=1`.

## 2. B-R2 — Automatic Stale-Job Reconciliation (Celery Beat)

- **Changes made:**
  - Added configurable `job_reconcile_interval_seconds` (default `60`, range `10..3600`) in `backend/app/core/config.py`, `docker-compose.yml`, and `.env.example`.
  - Refactored stale-job detection into shared helper `_reconcile_stale_rows` in `backend/app/jobs/service.py` using `SELECT ... FOR UPDATE SKIP LOCKED` (reused by both the manual project-scoped API and the periodic Beat sweep `reconcile_all_stale_jobs`).
  - Added Celery Beat task `documind.jobs.reconcile_stale_jobs` in `backend/app/jobs/tasks.py` and single active `beat_schedule` entry `"reconcile-stale-jobs"` in `backend/app/jobs/celery_app.py`.
  - Added `beat` service in `docker-compose.yml` running `celery -A app.jobs.celery_app:celery_app beat --loglevel=INFO --schedule=/tmp/celerybeat-schedule`.
  - Added unit test `test_beat_schedule_and_reconcile_route_configured` in `tests/jobs/test_jobs_unit.py`.
- **Live verification (zero manual API calls):**
  - Beat log confirmed periodic dispatch: `Scheduler: Sending due task reconcile-stale-jobs (documind.jobs.reconcile_stale_jobs)` at `00:32:02 UTC`, succeeded in `0.438s`.
  - Inserted three probe rows directly in PostgreSQL:
    - Stale `running` job (`6852ef32-9510-40d4-8460-39435d01c719`): auto-reconciled by Beat to `status='failed'`, `error_code='worker_interrupted'`, `progress_stage='worker_interrupted'`, `finished_at=2026-12-23T00:34:02.630714+00:00`.
    - Active `running` job (`48cdd138-ce89-4b6b-a81c-3b1a1535714c`): left untouched (`running`).
    - Permanent `failed` job (`0aea4067-5818-4c6d-8167-d231a5aed93a`): left untouched (`failed`, `attempts=1`).
  - Probe rows cleaned up after assertion.

## 3. B-R3 — Reconciliation API Route Consistency

- Verified OpenAPI schema directly from `http://127.0.0.1:8000/openapi.json`:
  - `POST /api/v1/projects/{project_id}/jobs/reconcile` is present (project-scoped, guarded by `require_project_owner`).
  - `/api/v1/jobs/reconcile` does **not** exist in routes or OpenAPI (earlier prose shorthand only). No duplicate route added.

## 4. Regression Notes

- `ruff check backend tests`: `All checks passed!`.
- `pytest -c backend/pyproject.toml` (offline): `271 passed, 23 skipped, 0 failed` (combined with Milestone C unit tests).
- Full live Docker integration suite results are reported in `docs/phase-7-milestone-c-verification.md` after rebuilding with Milestone C changes.

## 5. Remaining Limitations

- Only one `beat` replica should run at a time because `PersistentScheduler` uses a local schedule file (`/tmp/celerybeat-schedule`). Scaling to multiple schedulers would require a distributed lock or RedBeat.
- Historical verification reports from prior runs retain their original `gemini-2.5-flash` 404 evidence verbatim for audit integrity.
