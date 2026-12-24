# DocuMind — Phase 7 Implementation Plan: Productization, Professional UI/UX & Launch Readiness

**Project:** `D:\DocuMind`  
**Status:** **Plan ready for review — no Phase 7 implementation started.**  
**Base state:** Phases 1–6 complete (`0006_document_intelligence`, API `0.6.0`, 53 OpenAPI paths, 273/273 live Docker tests passing, live Gemini `gemini-embedding-001` verified, `tiktoken==0.14.0` installed).

---

## 1. Available UI/Frontend Design Skills Inspected

Verified directly in this environment:

1. **`impeccable`** (`C:\Users\91884\.gemini\config\skills\impeccable\SKILL.md`, v4.8.2) — Primary product UI skill. Governs Operate/Read/Persuade modes, visual hierarchy, edge-case hardening, onboarding, accessibility audits, and visual verification.
2. **`frontend-design`** (`C:\Users\91884\.agents\skills\frontend-design\SKILL.md`) — Guides distinctive palette/typography/layout choices, active-voice UX copy, and avoiding generic AI-generated template tells.
3. **`fixing-accessibility`** (`C:\Users\91884\.agents\skills\fixing-accessibility\SKILL.md`) — Enforces keyboard navigation, ARIA labels, focus management, form error association, and WCAG contrast.

### Planned Skill Usage During Implementation
- Run `impeccable` mode discipline: **Operate** mode for dashboard, project workspace, source management, generation wizard, and `/intelligence`; **Read** mode for the document reader/editor; **Persuade** (restrained, honest) only for the unauthenticated welcome/auth entry.
- Before editing UI files, follow `impeccable` craft floor and run visual verification screenshots at desktop (`1440px`), tablet (`768px`), and mobile (`390px`) via Playwright.
- Apply `frontend-design` copy discipline: plain verbs, active voice, real empty states, actionable error messages, zero fabricated metrics/activity.

---

## 2. Existing Architecture Audit — Reusable Assets vs. Actual Gaps

### Reusable (Preserve Unchanged)
- **FastAPI modular monolith**: `ingestion/`, `planning/`, `generation/`, `retrieval/`, `intelligence/`, migrations `0001`–`0006` (immutable).
- **PostgreSQL 16 + `pgvector` + Redis 7.4**: already running in Docker Compose with named volumes.
- **Live AI providers**: Gemini (`gemini-2.5-flash`, `gemini-embedding-001` 768 dims) + Groq (`llama-3.3-70b-versatile` for text generation) + deterministic offline heuristic/hash fallbacks.
- **Existing visual tokens** in `frontend/app/globals.css`: warm paper (`#FAFAF8`), white surface (`#FFFFFF`), ink (`#1F211D`), deep moss green accent (`#2F6248`), dark warm sidebar (`#191C19`), self-hosted Manrope + editorial serif (`Iowan Old Style`/`Palatino`/`Georgia`).
- **Existing Next.js App Router + proxy pattern**: `frontend/app/api/intelligence/[...path]/route.ts`, `/intelligence` page, `/api/health`, `/api/status`.

### Actual Gaps to Close in Phase 7
| Area | Current Gap |
| --- | --- |
| **Auth & Ownership** | No `users`, `sessions`, or `projects` tables. Every Phase 2–6 route trusts caller-supplied `project_id` without authentication or ownership checks. |
| **Background Jobs** | Redis is deployed but unused for queueing. Ingestion, indexing, generation, and consistency analysis run inline inside HTTP `POST`. |
| **Document Editing** | No `PATCH` section-edit endpoint persisting `user_edited` origin safely alongside `CanonicalDocument` `1.0` versions. No rich-text editor in UI. |
| **Exports** | No PDF, DOCX, or Markdown export endpoints or format-validation tests. |
| **Product UI** | Only `/` (Phase 1 static overview) and minimal `/intelligence` exist. Missing: `/login`, `/register`, `/projects`, `/projects/[projectId]` (sources, generation wizard, documents, intelligence, settings), document editor/export view, onboarding empty states. |
| **Security & Ops** | No password hashing, session cookies, rate limiting, CSP/HSTS/X-Frame-Options headers, backup/restore script, or production Compose override. |

---

## 3. UI Design Direction (Extending Incumbent Identity)

Refine and scale the existing warm-paper + moss-green editorial system (do **not** replace it with generic purple/blue SaaS cards):

- **Palette tokens**: `--paper: #FAFAF8`, `--white: #FFFFFF`, `--ink: #1F211D`, `--ink-muted: #5E615B`, `--accent: #2F6248`, `--sidebar: #191C19`, semantic `--good/#3E7A5A`, `--warn/#B8793A`, `--danger/#B45C4C`.
- **Typography**: Self-hosted **Manrope** for UI controls, tables, and navigation; **editorial serif** (`Iowan Old Style / Palatino / Georgia`) strictly for document titles and reading canvas (`max-width: 68ch–75ch`).
- **Layout concept**: Persistent collapsible ink sidebar (Workspace, Projects, Current Project sections: Overview · Sources · Documents · Generate · Intelligence · Settings) + quiet top breadcrumb bar + generous content canvas with real hairline rules instead of nested heavy card grids.
- **Anti-patterns avoided**: No fake charts, no filler stats, no glowing borders, no gradient buttons, no decorative numbered badges on non-sequential content, no inert buttons.

---

## 4. Database Changes (`0007_phase_7_productization.py`)

Preserve migrations `0001`–`0006` untouched. Add **only** one new migration:

1. **`users`**: `id` UUID PK, unique normalized `email`, `password_hash` (Argon2id/PBKDF2 via established library), `display_name`, `is_active`, `created_at`, `updated_at`.
2. **`auth_sessions`**: `id` UUID PK, `user_id` FK cascade, unique `token_hash` (SHA-256 of opaque random token — never store raw tokens), `expires_at`, `revoked_at`, `created_at`, `last_seen_at`.
3. **`projects`**: `id` UUID PK, `owner_id` FK (`users.id` cascade), `name`, `description`, `archived`, `created_at`, `updated_at`. Unique index/lookups scoped to `owner_id`.
4. **`background_jobs`**: `id` UUID PK, `project_id` FK/index, `owner_id` FK (`users.id`), `job_type` (`ingest_source`, `index_source`, `generate_document`, `consistency_analyze`, `export_document`), `status` (`queued`, `running`, `completed`, `failed`, `cancelled`), `idempotency_key`, `progress_percent` (real server-derived only), `progress_stage`, `payload`, `result`, `error_code`, `error_message`, `attempts`, `max_attempts`, `created_at`, `started_at`, `finished_at`.

*Backfill / compatibility note:* Existing Phase 1–6 rows remain intact. A documented development flag (`ALLOW_LEGACY_UNOWNED_READ=false` by default) is **not** enabled in production; unauthenticated requests to protected routes return `401`.

---

## 5. Authentication, Authorization & Security Architecture

- **Password hashing**: `argon2-cffi` (Argon2id) or `bcrypt` — zero custom crypto.
- **Sessions**: Opaque 32-byte cryptographically random token stored in an **`HttpOnly`, `SameSite=Lax`, `Secure` (in production)** cookie, hashed with SHA-256 in `auth_sessions`. Support `Authorization: Bearer <token>` fallback only for API testing if needed, or cookie-first everywhere.
- **Routes**: `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`.
- **Authorization dependency**: `require_project_owner(project_id, current_user)` applied to **every** project-scoped route across `ingestion`, `planning`, `generation`, `retrieval`, `intelligence`, `projects`, `jobs`, `exports`. Returns `401` if unauthenticated and `404` if project does not exist or belongs to another user (prevents existence enumeration).
- **Rate limiting**: Redis-backed sliding-window limiter for `/auth/*` and heavy mutation routes (generous limits in `ENVIRONMENT=test`, strict in `production`).
- **Security headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and strict CORS origins.
- **Safe logging**: Never log passwords, session tokens, cookies, API keys, or source contents.

---

## 6. Background Processing Architecture

- Use existing **Redis 7.4** + a lightweight worker process (`backend/app/jobs/` + `worker` service in `docker-compose.yml`).
- Prefer **minimal Redis-list/stream worker** or **Celery** — proposal: use **Celery with Redis broker** (already anticipated in `docs/architecture.md`) OR a tiny focused `asyncio`/Redis queue worker if zero-bloat is preferred. *Decision point for review:* **Celery + Redis** gives battle-tested retries, timeouts, and revocation with a single small dependency (`celery[redis]`).
- Persistent job state stored in `background_jobs` table (`queued` → `running` → `completed` / `failed` / `cancelled`).
- API routes: `POST /api/v1/projects/{project_id}/jobs`, `GET .../jobs`, `GET .../jobs/{job_id}`, `POST .../jobs/{job_id}/cancel`.
- Existing synchronous endpoints remain compatible so Phase 1–6 regression tests pass without disruption, while the UI uses async jobs and real backend status polling.

---

## 7. Document Editing & Exports

### Editing
- Add `PATCH /api/v1/projects/{project_id}/documents/{document_id}/sections/{section_id}` which creates a new immutable `generated_documents` version preserving `CanonicalDocument` `schema_version="1.0"`, marks the edited section's `content_origin="user_edited"`, preserves citations/evidence, and appends to `section_version_history`.
- Integrate **Tiptap** (`@tiptap/react`, `@tiptap/starter-kit`) for section-level editing with unsaved-change protection (`beforeunload` + inline dirty indicator) and clear badge distinguishing **AI-generated**, **User-edited**, and **Accepted proposal** content.

### Exports (Real, Validated Files)
Add `GET /api/v1/projects/{project_id}/documents/{document_id}/export?format=md|docx|pdf`:
1. **Markdown (`md`)**: Pure Python serializer preserving headings, lists, tables, code blocks, citations, and metadata.
2. **DOCX (`docx`)**: Reuse already-installed **`python-docx`** (zero new dependency!). Validates by re-opening with `python-docx`.
3. **PDF (`pdf`)**: Lightweight **`fpdf2`** or **`reportlab`** (pure Python, no Chromium/WeasyPrint native GTK bloat!). Validates by opening and extracting text with already-installed **`pymupdf`**.

---

## 8. API Additions Summary

- Auth: `/api/v1/auth/{register,login,logout,me}`
- Projects: `POST/GET /api/v1/projects`, `GET/PATCH/DELETE /api/v1/projects/{project_id}`
- Jobs: `GET /api/v1/projects/{project_id}/jobs`, `GET .../jobs/{job_id}`, `POST .../jobs/{job_id}/cancel`
- Document editing & exports: `PATCH .../documents/{document_id}/sections/{section_id}`, `GET .../documents/{document_id}/export?format=md|docx|pdf`
- Protected audit: all existing Phase 2–6 `/projects/{project_id}/...` routes guarded by `require_project_owner`.

---

## 9. Frontend Routes & Product Areas

| Route | Purpose |
| --- | --- |
| `/` | Clean product entry & workspace overview (links cleanly to Sign in / Projects; preserves existing health indicator). |
| `/login`, `/register` | Accessible auth forms with real validation and error messages. |
| `/projects` | Authenticated user's project list, empty-state onboarding, create-project dialog, recent activity (real DB data only). |
| `/projects/[projectId]` | Unified project workspace with tabs/sections: **Overview**, **Sources** (upload/URL/delete/status), **Generate** (doc type, request, source picker, plan review, real progress), **Documents**, **Intelligence** (embedded or linked `/intelligence`), **Settings**. |
| `/projects/[projectId]/documents/[documentId]` | Full **Read** mode document canvas with section nav, citation/evidence drawer, Tiptap section editing, version history, diff compare, and PDF/DOCX/Markdown export buttons. |
| `/intelligence` | Enhanced Phase 6 workspace scoped to authenticated user's selected project. |

---

## 10. Evaluation-First Acceptance Suite (15 Core Scenarios)

1. New user registration, login, session persistence, logout.
2. Authenticated user creates a project and sees empty-state onboarding.
3. User uploads a PDF and sees real extraction + indexing status.
4. User adds multiple technical sources (Markdown/SQL/OpenAPI/URL).
5. User generates a technical architecture document from an approved plan.
6. User inspects evidence and citations inside the document reader.
7. User edits a generated section with Tiptap and preserves `user_edited` origin.
8. User runs cross-document consistency checks and views findings.
9. User changes a requirement/source and reviews the impact report.
10. User approves a proposed update without overwriting unrelated manual edits.
11. User compares two document versions and verifies diff output.
12. User exports a document to **PDF** (validated by re-opening with `pymupdf`).
13. User exports a document to **DOCX** (validated by re-opening with `python-docx`).
14. User A cannot read, edit, index, export, or delete User B's project (`404`/`401`).
15. Failed background job surfaces classified error, retry option, and clean recovery.

---

## 11. Implementation Milestones (Controlled Sequence)

1. **Milestone A — Auth, Projects & Migration `0007`**: `users`, `auth_sessions`, `projects`, `background_jobs`; Argon2id hashing; cookie sessions; `require_project_owner` across **all** Phase 2–6 routes; rate limiting; security headers; cross-user isolation tests.
2. **Milestone B — Background Jobs & Worker**: Redis/Celery worker service in `docker-compose.yml`, persistent job status/progress/retry/cancel, async endpoints for ingest/index/generation/consistency.
3. **Milestone C — Section Editing & Exports**: `PATCH` section edit (`user_edited` origin, immutable new version) + validated Markdown/DOCX/PDF exports.
4. **Milestone D — Cohesive Product UI/UX**: Auth pages, `/projects`, `/projects/[projectId]`, document reader/editor (Tiptap), enhanced `/intelligence`, onboarding empty states, same-origin server proxies.
5. **Milestone E — Deployment Hygiene, Browser Tests & Final Verification**: `docker-compose.prod.yml`, backup/restore script, full regression suite, Playwright desktop/tablet/mobile tests + visual screenshot review, `docs/phase-7-verification.md`, `docs/architecture.md`, `README.md`, `TRACKER.md`.

---

## 12. Approved Decisions & Additional Requirements (Locked)

1. **Background queue**: **`celery[redis]`** approved for Milestone B worker.
   - **Reliability requirements**: Handle worker crashes, idempotency, stuck jobs, and safe recovery; **persist results before marking jobs completed**.
2. **PDF export**: **`reportlab`** approved for Milestone C PDF generation, validated by opening/extracting text with PyMuPDF (`pymupdf`).
3. **Password hashing**: **`argon2-cffi`** (Argon2id) approved.
4. **Auth test compatibility**: Update existing Phase 1–6 integration tests to use a shared authenticated test-user fixture. All unauthenticated protected requests must return **`401`**, and cross-user project access must return **`404`**.
5. **Legacy data preservation**: Migration `0007_phase_7_productization` preserves all existing Phase 1–6 rows and records any distinct pre-existing `project_id` values in `projects` with `owner_id = NULL` and `is_legacy = TRUE`. Legacy records are never discarded and never exposed to arbitrary newly registered users (`require_project_owner` requires `owner_id == current_user.id AND is_legacy = FALSE`, returning `404` otherwise).
6. **Cookie security**: Implement CSRF protection (double-submit `dm_csrf` cookie + `X-CSRF-Token` header on cookie-authenticated mutations), `Origin` validation against `CORS_ORIGINS`, `HttpOnly` + `SameSite=Lax` + `Secure` (in production) cookies, session expiry/revocation, and session fixation protection (fresh token issued and prior token revoked on login/register).
7. **UI quality gate (Milestone D/E)**: Use `impeccable`, `frontend-design`, and `fixing-accessibility` throughout frontend implementation; require real Playwright screenshots at `1440px`, `768px`, and `390px`, browser interaction tests, and visual inspection. A TypeScript build alone is not UI acceptance.

**Implementation authorization: APPROVED — executing Milestone A only, stopping for review before Milestone B.**
