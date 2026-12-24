# Phase 7 Milestone A Verification — Auth, Projects, Security & Migration `0007`

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**API Version:** `0.7.0` (59 OpenAPI paths)  
**Migration Head:** `0007_phase_7_productization`  
**Status:** **Complete — stopped for review before Milestone B.**

## 1. What Was Implemented

- **Auth module (`backend/app/auth/`)**:
  - `argon2-cffi==25.1.0` (Argon2id) password hashing with constant-time dummy verification for unknown emails and rehash detection.
  - Opaque 32-byte random session tokens (`secrets.token_urlsafe(32)`) stored only as **SHA-256 hashes** in `auth_sessions`.
  - **Session fixation protection**: login/register revoke any prior session cookie and issue a brand-new session + CSRF token.
  - **Session expiry & revocation**: checked on every request; `POST /auth/logout` revokes session and clears cookies.
  - **Cookie security**: `dm_session` (`HttpOnly`, `SameSite=Lax`, `Secure` when `ENVIRONMENT=production`) and `dm_csrf` double-submit cookie.
  - **CSRF & Origin validation**: state-changing cookie-authenticated requests require matching `X-CSRF-Token` header and `Origin`/`Referer` validation against `CORS_ORIGINS`.
  - **Redis sliding/fixed-window rate limiting** on `/auth/register` and `/auth/login` (default `30/min`; observed live returning `429 rate_limited`).
  - **Security headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- **Database (`0007_phase_7_productization.py`)**:
  - Added `users`, `auth_sessions`, `projects` (`owner_id` nullable + `is_legacy` consistency CHECK), and `background_jobs` (ready for Milestone B).
  - **Legacy data preservation**: pre-existing distinct `project_id` rows from `sources`, `document_plans`, `document_generations`, and `knowledge_entities` are registered as `owner_id = NULL, is_legacy = TRUE` so zero existing data is lost and **no newly registered user can access legacy projects (`404`)**.
  - Existing migrations `0001`–`0006` remain completely untouched.
- **Protected Routes**:
  - Added `/api/v1/auth/{register,login,logout,me}` and `/api/v1/projects` CRUD.
  - Applied `require_project_owner` across **every** Phase 2–6 project-scoped router (`ingestion`, `planning` project routes, `generation`, `retrieval`, `intelligence`).
  - Public routes remain `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/document-types`, `/api/v1/document-types/{document_type}`, `/api/v1/auth/register`, `/api/v1/auth/login`.
- **Test Compatibility**:
  - Added `tests/auth_helpers.py` (`register_and_login`, `create_owned_project`) and `tests/__init__.py`.
  - Updated all 5 Phase 2–6 live integration test files to authenticate with real cookies + CSRF headers and create owned projects.
  - Updated `tests/ingestion/test_api_validation.py` (offline mock-session tests) to override `require_project_owner`.

## 2. Verification Results

- **Ruff check**: `All checks passed!`
- **Ruff format**: `133 files already formatted`
- **Offline pytest**: **`260 passed, 20 skipped, 1 warning in 13.61s`**
- **Docker build (`migrate`, `backend`, `tests`)**: succeeded (including `argon2-cffi==25.1.0`, `cffi==2.1.1`, `pycparser==3.12`).
- **Live DB Alembic**: `current`/`heads` → `0007_phase_7_productization (head)`; `check` → `No new upgrade operations detected.`
- **Isolated migration cycle** (`documind-migtest-p7a`, port `55496`, removed afterward): `upgrade head` (`0007`) → `downgrade -1` (`0006`) → `upgrade head` (`0007`) → `check` clean.
- **Live Docker integration suite**: **`280 passed, 0 failed, 0 skipped, 2 warnings in 27.29s`** against real PostgreSQL 16 + `pgvector` + Redis.
  - Verified `401` on all unauthenticated protected endpoints.
  - Verified `403` on missing CSRF header and foreign `Origin`.
  - Verified `409` on duplicate email.
  - Verified session rotation on login (old token returns `401`).
  - Verified `401` after logout.
  - Verified `404` on cross-user `GET`/`PATCH` (with JSON body)/`DELETE` and all Phase 2–6 sub-resources.
  - Verified legacy project (`is_legacy=true, owner_id=NULL`) is hidden from project list and returns `404` to newly registered users.
  - Verified live Redis rate limiter returned `429 rate_limited` during back-to-back runs.
- **API health & OpenAPI**: `/api/v1/health/live` & `/ready` `ok`; OpenAPI version **`0.7.0`**, **59 paths**.

## 3. Defects Caught & Fixed During Verification

1. **PostgreSQL `NULL` type mismatch in migration `0007`**: `SELECT DISTINCT pid, NULL, ...` failed with `DatatypeMismatchError`; fixed with `NULL::uuid`.
2. **Docker test package import**: `from tests.auth_helpers import ...` failed in container without `tests/__init__.py`; added empty `tests/__init__.py`.
3. **Test suite rate-limit exhaustion**: back-to-back full runs hit the real `30/min` Redis limiter on `testclient`; set `AUTH_RATE_LIMIT_PER_MINUTE: "500"` on the `tests` service only (keeping `30/min` default on `backend`).

## 4. Known Limitations (Carry-Over to Later Milestones)

- Background worker (`celery[redis]`) not yet added (**Milestone B**).
- Section editing endpoint, Tiptap editor, and PDF/DOCX/Markdown exports not yet added (**Milestone C**).
- Frontend auth/project/document UI not yet built (**Milestone D**).
- Password reset email flow is not implemented (requires SMTP/email provider config).
- Two harmless warnings remain: Starlette `httpx2` deprecation and SQLAlchemy `SAWarning: Did not recognize type 'vector'`.
