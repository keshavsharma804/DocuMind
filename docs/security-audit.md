# DocuMind — Security Audit Report (Phase 7 Milestone E)

**Date:** 2026-12-23 IST  
**Scope:** Application-level security review of the local Docker modular monolith (FastAPI, Next.js 16, PostgreSQL 16 + `pgvector`, Redis 7.4, Celery worker & Beat).  
**Note:** This is an engineering security audit and automated verification pass, **not** an independent third-party penetration test.

## 1. Controls Implemented & Verified

| Area | Control | Evidence / Result |
|---|---|---|
| Password hashing | Argon2id (`argon2-cffi`) with constant-time dummy verification on unknown email | Passed (`test_argon2id_hashing_and_verification`) |
| Sessions | Opaque 32-byte tokens stored SHA-256 hashed in `auth_sessions`; `HttpOnly`, `SameSite=Lax`, `Secure` auto-enabled in production; rotation on login/register; logout revokes session | Passed (`POST /auth/logout` → `GET /auth/me` returns `401`) |
| CSRF & Origin | Double-submit `dm_csrf` cookie + `X-CSRF-Token` header; `Origin`/`Referer` checked against `CORS_ORIGINS` | Passed (`foreign origin` → `403`, `missing CSRF` → `403`) |
| Rate limiting | Redis-backed fixed-window limiter on `/auth/register` and `/auth/login` (`30/min` default) | Implemented & active (degrades open on transient Redis blip) |
| Authorization | `require_project_owner` dependency on every project-scoped router (Phase 2–7) | Passed (all unauth protected routes → `401`; cross-user & legacy unclaimed projects → `404`) |
| File & URL security | Size limits, MIME/magic-byte checks, ZIP traversal & decompression bomb guards, SSRF private-IP/redirect guards (Phase 2) | Preserved & regression tested |
| Export storage | Strict regex key validation (`^[a-f0-9-]{36}_[a-f0-9]{16}\.(md|docx|pdf)$`) + resolved project dir parent check | Passed (`export path traversal` → `404`, `missing export` → `404`, cross-user download → `404`) |
| Rich-text XSS | Strict HTML-free Pydantic Tiptap JSON codec (`richtext.py`); rejects `script`/`rawHtml`/`link`; zero `dangerouslySetInnerHTML` | Passed (`422` on `rawHtml`/`<script>`) |
| Browser headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `X-Request-ID` | Verified live on `http://127.0.0.1:8000/api/v1/health/ready` |
| Secret logging | `httpx`/`httpcore` silenced to `WARNING` in FastAPI & Celery so API keys in query strings never leak; no auth tokens in `localStorage` | Verified (`?key=` absent from worker logs; cookies only) |

## 2. Prioritized Findings & Mitigations

| Severity | Finding | Status / Mitigation |
|---|---|---|
| **Critical / High** | None remaining unresolved | All prior critical items (unauthenticated `project_id`, API key URL log leak, missing CSRF/Origin, `rawHtml` risk) are fixed and verified. |
| **Medium** | Rate limiting is currently applied to `/auth/register` and `/auth/login`, not yet per-user on expensive LLM/generation/export endpoints | Mitigation: bounded generation token/cost/batch budgets and Celery worker concurrency (`2`). Add per-user Redis throttling before public multi-tenant launch. |
| **Medium** | No email verification or self-service password reset flow | Mitigation: acceptable for controlled 5–10 tester cohort with direct operator onboarding. Required before public self-serve signup. |
| **Medium** | Single-node `PersistentScheduler` for Celery Beat (`/tmp/celerybeat-schedule`) | Mitigation: run exactly one `beat` replica. Multi-replica deployments require distributed locking / RedBeat. |
| **Low** | No Content-Security-Policy (CSP) response header yet | Mitigation: zero `dangerouslySetInnerHTML` and strict HTML-free rich-text storage; add tuned CSP header during reverse-proxy hardening. |
| **Low** | Redis rate limiter fails open if Redis blips | Mitigation: deliberate availability trade-off; monitor Redis readiness (`/api/v1/health/ready`). |
