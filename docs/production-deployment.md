# DocuMind — Production Deployment Guide

**Important:** The current local Docker Compose setup is for development and controlled testing, **not** public internet deployment. Do not deploy publicly without TLS termination, external secrets management, automated off-host backups, and monitoring alerts.

## 1. Required Production Environment Variables

Configure via a secrets manager (never commit `.env`):

| Variable | Recommended Production Value |
|---|---|
| `ENVIRONMENT` | `production` (auto-enables `Secure` session & CSRF cookies) |
| `COOKIE_SECURE` | `true` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | Strong unique credentials |
| `CORS_ORIGINS` | Exact HTTPS origin array, e.g. `["https://docs.example.com"]` |
| `GEMINI_API_KEY` | Valid project key with billing/quota alerts enabled |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` (configurable) |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | `gemini` / `gemini-embedding-001` (`768` dims) |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `30` (or stricter behind reverse proxy) |
| `JOB_RECONCILE_INTERVAL_SECONDS` | `60` |
| `EXPORTS_TTL_HOURS` | `72` |
| `EXPORTS_CLEANUP_INTERVAL_SECONDS` | `3600` |
| `GENERATION_MAX_TOTAL_TOKENS` | Enforce explicit cap (default `200000`) |
| `GENERATION_MAX_COST_USD` | Set hard budget if pricing rates are configured |

## 2. Service Topology & Reproducibility

- **Pinned locks:** Python images install strictly from `backend/requirements.lock` (and `requirements-test.lock` for tests); frontend installs with `npm ci` from `frontend/package-lock.json`.
- **Non-root containers:** Both backend/worker/beat (`documind`) and frontend (`node`) run as non-root users.
- **Startup order:** `postgres` (healthy) → `migrate` (exit 0) → `backend`, `worker`, `beat` → `frontend`.
- **Single scheduler invariant:** Run **exactly 1** `beat` replica when using `PersistentScheduler`.
- **Graceful shutdown:** `worker` uses `stop_grace_period: 30s`, `task_acks_late=True`, `task_reject_on_worker_lost=True`.
- **Reverse proxy:** Terminate HTTPS at Caddy/Nginx/ALB, forward `Host`, `X-Forwarded-Proto`, `X-Forwarded-For`, and add a tuned `Content-Security-Policy` + HSTS header.
- **Ports:** Do **not** expose PostgreSQL (`5432`) or Redis (`6379`) to the public internet.

## 3. Recommended Initial Operating Limits (Controlled Cohort)

- Testers: 5–10 individual accounts
- Worker concurrency: `2`
- Upload max: `25 MB` (`INGESTION_MAX_UPLOAD_BYTES=26214400`)
- Celery soft/hard task timeout: `120s` / `180s`
- Stale job sweep: every `60s` (`JOB_STALE_TIMEOUT_SECONDS=300`)
- Export artifact TTL: `72h`, swept hourly (`EXPORTS_CLEANUP_INTERVAL_SECONDS=3600`)
