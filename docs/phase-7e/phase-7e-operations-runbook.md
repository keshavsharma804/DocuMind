# Phase 7E — Operations Runbook

**Date:** 2026-12-24  
**Scope:** Operational troubleshooting, health checks, service restart, and recovery for DocuMind.

---

## 1. Service Health Checks

| Service | Endpoint / Command | Expected |
|---------|-------------------|----------|
| PostgreSQL | `pg_isready -U "$POSTGRES_USER" -d documind` | accepting connections |
| Redis | `redis-cli ping` | `PONG` |
| Backend liveness | `GET http://localhost:8000/api/v1/health/live` | `{"status":"ok"}` |
| Backend readiness | `GET http://localhost:8000/api/v1/health/ready` | `{"status":"ok","checks":{"postgres":"ok","redis":"ok"}}` (200) or 503 if degraded |
| Frontend liveness | `GET http://localhost:3000/api/health` | healthy |
| Celery worker | `celery -A app.jobs.celery_app:celery_app inspect ping --timeout=5` | worker responds |
| Celery Beat | Beat schedule file exists/writable at `/app/data/beat/celerybeat-schedule` | running |

### Docker Compose service status
```
docker compose ps
```
All 6 services (`postgres`, `redis`, `backend`, `worker`, `beat`, `frontend`) should be `Up` and `healthy`.

---

## 2. Service Restart Behavior

```
# Graceful restart of all services (preserves volumes)
docker compose stop
docker compose start

# Full rebuild + restart
docker compose up --build -d --wait

# Restart a single service
docker compose restart backend
```

### Persistence
- `postgres_data` volume — PostgreSQL data persists across restarts. Never use `down -v` unless intentionally deleting all data.
- `redis_data` volume — Redis append-only persistence persists across restarts.
- `exports_data` volume — Export artifacts persist across restarts.
- `beat_data` volume — Celery Beat schedule persists across restarts (prevents duplicate scheduler state).

### Database persistence across container restarts
Verified by design: PostgreSQL data directory maps to `postgres_data` named volume. Container restart does not lose data. Migration state is tracked in the `alembic_version` table within the volume.

---

## 3. Migration Safety

```
# Check current migration state
docker compose exec backend alembic current

# Verify no pending migrations
docker compose exec backend alembic check

# Upgrade to head (run by `migrate` service on startup)
docker compose exec backend alembic upgrade head
```

- Migration head: `0007_phase_7_productization`
- `alembic heads` and `alembic current` agree (no divergent heads).
- Zero new migrations added in Phase 7E.

---

## 4. Stale-Job Reconciliation

Celery Beat runs `reconcile_stale_jobs` every `JOB_RECONCILE_INTERVAL_SECONDS` (default 60s). It marks `running` jobs whose heartbeat is older than `JOB_STALE_TIMEOUT_SECONDS` (default 300s) as `failed` with `error_code=worker_interrupted`.

```
# Trigger reconciliation manually (via API, requires auth)
POST /api/v1/projects/{project_id}/jobs/reconcile

# Or inspect stuck jobs
GET /api/v1/projects/{project_id}/jobs?status_filter=running
```

### Worker interruption recovery
- `task_acks_late=True` — tasks acknowledged only after completion; requeued if worker dies mid-task.
- `task_reject_on_worker_lost=True` — unacknowledged tasks requeued on worker loss.
- `worker_prefetch_multiplier=1` — one task at a time per worker slot, preventing hoarding.

---

## 5. Backup and Restore

See `docs/phase-7e/phase-7e-backup-restore-verification.md` and `scripts/backup_db.py`.

### Quick commands
```
# Backup
python scripts/backup_db.py backup

# Restore to isolated DB (never active)
python scripts/backup_db.py restore data/backups/documind_<stamp>.sql
```

### Restore safety
- Active `documind` database is NEVER overwritten.
- Restore target: `documind_restore_<8hex>` (temporary, drop manually when done).

---

## 6. Rate Limiting

### Auth rate limiting (existing)
- Buckets: `auth_register`, `auth_login`
- Limit: `AUTH_RATE_LIMIT_PER_MINUTE` (default 30)
- Returns HTTP 429 on exceeded.

### General API rate limiting (Phase 7E, new)
- Bucket: `general_api`
- Limit: `GENERAL_API_RATE_LIMIT_PER_MINUTE` (default 120/min)
- Excludes: `/api/v1/auth/`, `/api/v1/health/`, `/api/v1/document-types`
- Gracefully degrades if Redis is down (allows requests).

### Exhaustion recovery
- Fixed window resets every 60 seconds.
- Client receives `Retry-After` behavior implicitly via window expiry.

---

## 7. Observability and Logging

### Structured JSON logging
All logs are emitted as JSON with fields: `timestamp`, `level`, `logger`, `message`, plus optional context fields (`request_id`, `job_id`, `project_id`, `stage`, `error_code`, etc.).

### Request IDs
Every HTTP request gets a unique `X-Request-ID` header, propagated into log entries.

### Sensitive data handling
- Raw exception messages, request bodies, query strings, and credentials are NOT logged.
- API keys use `SecretStr` and are never logged.
- `httpx`/`httpcore` loggers set to `WARNING` to avoid logging URLs with API keys.

### Log destination
- stdout (JSON), captured by Docker Compose / container logging driver.

```
# View backend logs
docker compose logs --tail 100 backend

# View worker logs
docker compose logs --tail 100 worker

# View beat logs
docker compose logs --tail 100 beat
```

### Health/readiness endpoints
- `GET /api/v1/health/live` — always returns 200 (liveness).
- `GET /api/v1/health/ready` — checks PostgreSQL + Redis; returns 200 or 503 (readiness). Use for load balancer / orchestrator health probes.

---

## 8. Incident Response Cheat Sheet

| Symptom | First action | Where to look |
|---------|-------------|---------------|
| Backend not healthy | `docker compose logs backend` | `docker compose ps` |
| Worker not processing jobs | `celery inspect ping` | Worker logs, Redis connectivity |
| Stuck running job | Beat reconciliation will fail it after 300s | `stale_jobs_reconciled` log event |
| Rate limited (429) | Wait for window reset (≤60s) | `rate_limited` log event |
| Export download 404 | Export written inside container; check `exports_data` volume | Export service logs |
| DB migration drift | `alembic check` | Migration logs |

---

## 9. Manual Steps Requiring External Credentials/Services

| Item | Reason |
|------|--------|
| Live `RUN_INTEGRATION_TESTS=1` integration tests | Requires Docker Compose services running |
| Live `pg_dump`/`psql` backup/restore | `pg_dump`/`psql` not on Windows host PATH; available in Docker postgres container |
| Password reset / email | No SMTP credentials configured; blocked on external dependency |
| Production TLS / restricted DB roles | Deployment concern, not code |
| Human review of document/visual quality | Explicitly out of scope (PRD Phase 12) |
