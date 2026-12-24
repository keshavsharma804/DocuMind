# DocuMind — Remediation Roadmap

**Date:** 23 December 2026  
**Project:** `D:\DocuMind`  
**Audit type:** Audit only — no fixes implemented

This roadmap categorizes every identified gap. No source code was modified. Phase 7E items are deliberately deferred and are NOT authorized for implementation in this audit.

Severity: `CRITICAL` / `HIGH` / `MEDIUM` / `LOW`.  
Effort: `SMALL` / `MEDIUM` / `LARGE`.

---

## A. Actual Defects

None found. No features classified as BROKEN.

---

## B. Missing Integration

| ID | Area | Description | Evidence | Severity | User impact | Technical impact | Dependencies | Recommended fix | Effort | Blocks production |
|----|------|-------------|----------|----------|-------------|------------------|--------------|-----------------|--------|-------------------|
| B1 | Frontend | Ingestion UI not fully wired to all backend ingestion endpoints | README: "ingestion, planning and generation are exposed through the backend API and are not yet wired into the UI"; dashboard shows Phase 1 workspace frame with static samples | MEDIUM | Users cannot ingest via UI for some sources | Frontend→backend API gap | Existing backend ingestion APIs | Wire YouTube/file-upload/text ingestion in project workspace UI | MEDIUM | No | **COMPLETED** — See `docs/remediation/b1-frontend-backend-integration.md`. Frontend wired to all backend ingestion endpoints (file, webpage, YouTube, transcript), planning validation, generation API, job retry/cancel. No backend changes. |
| B2 | Frontend | Tiptap: links/strikethrough/tables/nested lists not fully editable | Phase 7C verification: "Links, strikethrough, tables and nested lists are not fully supported as editable Tiptap content" | LOW | Some generated formatting preserved through export but not fully editable | Frontend editor capability | Tiptap extensions | Add Tiptap extensions for missing content types | MEDIUM | No | **COMPLETED** — See `docs/remediation/b2-tiptap-editor-improvements.md`. Link, strike, table, nested-list support added to editor, backend richtext codec, and all export pipelines (MD/DOCX/PDF). No backend architecture changes. |

---

## C. Missing Automated Coverage

| ID | Area | Description | Evidence | Severity | User impact | Technical impact | Dependencies | Recommended fix | Effort | Blocks production |
|----|------|-------------|----------|----------|-------------|------------------|--------------|-----------------|--------|-------------------|
| C1 | Browser | Playwright full viewport sweep (1440/768/390) not run in this audit | `frontend/tests/browser/workspace.spec.ts` exists but not executed | MEDIUM | UI regressions across screen sizes undetected | Playwright installed; spec written | Running dev servers + browser | Execute Playwright tests across viewports | SMALL | No |
| C2 | Backend | Live DB integration tests gated behind `RUN_INTEGRATION_TESTS=1`; not run | 24 skipped tests in pytest run | MEDIUM | DB/schema/runtime issues undetected without Docker | Docker + PostgreSQL + Redis available | Run integration suite against Docker | `RUN_INTEGRATION_TESTS=1 pytest tests` | SMALL | No |
| C3 | Backend | Live embedding retrieval (Gemini embedding) not live-tested | Retrieval evaluation harness is synthetic/offline | LOW | Embedding quality in production unconfirmed | Gemini API key available | Make live embedding call | Live-test Gemini embedding endpoint | SMALL | No |

---

## D. Performance Concerns

| ID | Area | Description | Evidence | Severity | User impact | Technical impact | Dependencies | Recommended fix | Effort | Blocks production |
|----|------|-------------|----------|----------|-------------|------------------|--------------|-----------------|--------|-------------------|
| D1 | Retrieval | No ANN index; large-scale retrieval performance unvalidated | Phase 5 verification: "No ANN index in the original implementation. Large-scale retrieval performance still needs validation." | MEDIUM | Slow retrieval on large corpora | pgvector exact search; no HNSW/IVFFlat | pgvector extension | Add ANN index when justified by scale | MEDIUM | No |
| D2 | Generation | Unsupported-claim rate 0.347 reported in Phase 4 | Phase 4 verification: "Unsupported claim rate reported at 0.347101" | MEDIUM | Generated docs may contain unsupported claims | Generation validation logic | Prompt/validation tuning | Tighten grounding validation; human review | LARGE | No |

---

## E. Security Gaps

| ID | Area | Description | Evidence | Severity | User impact | Technical impact | Dependencies | Recommended fix | Effort | Blocks production |
|----|------|-------------|----------|----------|-------------|------------------|--------------|-----------------|--------|-------------------|
| E1 | Security | Rate limiting only on auth (not general API) | `backend/app/auth/security.py` — rate limit only on register/login buckets | MEDIUM | API abuse/DDoS risk | No general rate limiter | Middleware + Redis | Add general API rate limiting middleware | SMALL | Yes (7E) | **IMPLEMENTED (Phase 7E)** — `backend/app/main.py` general rate-limiting middleware + `GENERAL_API_RATE_LIMIT_PER_MINUTE` setting |
| E2 | Security | No Content-Security-Policy header | `backend/app/main.py` middleware — CSP absent | LOW | XSS risk via inline styles/scripts | No CSP | Middleware | Add CSP header | SMALL | Yes (7E) | **IMPLEMENTED (Phase 7E)** — restrictive CSP header added to `backend/app/main.py` |
| E3 | Security | No password reset / email workflow | Phase 7A verification: "Password reset email workflow not implemented in the original report" | MEDIUM | Locked-out users cannot recover | No email service | SMTP + token flow | Implement password reset + email | MEDIUM | Yes (7E) | **BLOCKED_EXTERNAL_DEPENDENCY** — no SMTP credentials; no fake/partial email system added |

---

## F. Product Limitations

| ID | Area | Description | Evidence | Severity | User impact | Technical impact | Dependencies | Recommended fix | Effort | Blocks production |
|----|------|-------------|----------|----------|-------------|------------------|--------------|-----------------|--------|-------------------|
| F1 | Video | Groq vision unavailable with existing credentials | Phase 10D/E live verification: all tested Groq vision model IDs returned 404/400 | MEDIUM | Groq fallback cannot serve vision | No vision model on account | External (Groq model availability) | Enable `vision_fallback_provider="groq"` if a vision model becomes accessible | N/A (external) | No |
| F2 | General | Human review not performed | Audit scope excludes human-dependent evaluation | HIGH | Document/visual quality not human-validated | No human review process | Human reviewers | Conduct human review of generated docs/visuals | N/A (external) | Yes (beta) |

---

## G. Human-Review-Only Tasks (Excluded from This Audit)

| ID | Area | Description | Notes |
|----|------|-------------|-------|
| G1 | Document quality | Manual document-quality scoring | Out of scope |
| G2 | AI responses | Human evaluation of AI responses | Out of scope |
| G3 | Visual understanding | Human evaluation of visual understanding accuracy | Out of scope |
| G4 | Semantic accuracy | Manual semantic accuracy judgments | Out of scope |
| G5 | User interviews | User interviews or surveys | Out of scope |
| G6 | UAT | Real-user acceptance testing | Out of scope |

---

## H. Phase 7E Work — Current Status

| ID | Area | Description | Status |
|----|------|-------------|--------|
| H1 | Security | Rate limiting beyond authentication | **IMPLEMENTED (Phase 7E)** — general API rate-limiting middleware + `GENERAL_API_RATE_LIMIT_PER_MINUTE` setting |
| H2 | Security | Content Security Policy | **IMPLEMENTED (Phase 7E)** — restrictive CSP header added |
| H3 | Security | Password reset workflow | **BLOCKED_EXTERNAL_DEPENDENCY** — no SMTP credentials; no fake system added |
| H4 | Security | Email workflows | **BLOCKED_EXTERNAL_DEPENDENCY** — no SMTP credentials; no fake system added |
| H5 | Reliability | Celery Beat reliability hardening | **IMPROVED (Phase 7E)** — persistent schedule volume (`beat_data`) + Beat healthcheck added |
| H6 | Testing | Real-user testing | Deferred — out of scope for Phase 7E (human review) |
| H7 | Deployment | Production deployment (TLS, prod DB roles, backups, reverse proxy) | Deferred — infrastructure/ops concern |
| J1 | Database | PostgreSQL backup/restore | **IMPLEMENTED (Phase 7E)** — `scripts/backup_db.py` + isolated restore procedure |
| K4 | Observability | Operational logging/monitoring | Structured JSON logging + request IDs + health/readiness endpoints already in place |


---

## Prioritization Summary

**Release blockers for controlled beta:**
- F2 (Human review) — HIGH, external dependency
- E3 (Password reset / email) — BLOCKED_EXTERNAL_DEPENDENCY (no SMTP credentials)
- E1, E2 — IMPLEMENTED (Phase 7E), no longer blockers

**Non-blocking but recommended before beta:**
- B1, B2 (Frontend integration)
- C1, C2, C3 (Automated coverage)
- D1, D2 (Performance)

**No action required (external/limited scope):**
- F1 (Groq vision) — monitor provider model availability
- H1–H7 (Phase 7E) — deferred by user decision

**Recommended sequence:**
1. Run live DB integration tests (C2) — quick validation
2. Execute Playwright browser sweep (C1) — quick validation
3. Wire frontend ingestion UI (B1) — completes core UI flow
4. Conduct human review (F2) — required for beta
5. Address Phase 7E security items (E1–E3) — required for production launch

Stop and wait for approval before implementing any remediation.
