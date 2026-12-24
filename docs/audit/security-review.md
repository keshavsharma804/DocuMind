# DocuMind — Security Review

**Date:** 23 December 2026  
**Project:** `D:\DocuMind`  
**Scope:** Safe, non-destructive inspection only. No penetration testing, no secret exposure.

---

## 1. Authentication

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| Password hashing | Argon2id via `argon2-cffi` | `backend/app/auth/security.py` | Implemented |
| Session tokens | SHA-256-hashed opaque cookies | `backend/app/auth/security.py` | Implemented |
| Cookie attributes | `HttpOnly`, `SameSite=Lax`, `Secure` (production) | `backend/app/auth/security.py` | Implemented |
| Session rotation | On login/register | `backend/app/auth/service.py` | Implemented |
| Session revocation | Revocation on logout; `revoked_at` tracked | `backend/app/auth/service.py` | Implemented |
| CSRF protection | Double-submit cookie + `X-CSRF-Token` header + Origin validation | `backend/app/auth/security.py`, `main.py` middleware | Implemented |
| Rate limiting | Auth register/login buckets, configurable per-minute | `backend/app/auth/security.py`, `auth.py` routes | Implemented |
| Password reset | Not implemented | — | Gap (Phase 7E) |
| Email workflows | Not implemented | — | Gap (Phase 7E) |

## 2. Authorization

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| Project ownership | `owner_id` FK on `projects`; `require_project_owner` dependency | `backend/app/auth/models.py`, `auth/dependencies.py` | Implemented |
| Cross-user access | Returns 404 (not 403) to avoid enumeration | `backend/app/api/*` | Implemented |
| Legacy project rows | `owner_id=NULL, is_legacy=TRUE`; never exposed to new users | `backend/app/auth/models.py` | Implemented |
| Resource ownership | Sources, documents, generations, jobs, intelligence all filtered by `project_id`/`owner_id` | `backend/app/api/*`, `backend/app/*/service.py` | Implemented |

## 3. File Upload & Archive Security

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| File type validation | Magic bytes + extension checks; rejects disguised input | `backend/app/ingestion/registry.py` | Implemented |
| Upload size cap | Configurable (`INGESTION_MAX_UPLOAD_BYTES`, default 25 MiB) | `backend/app/core/config.py` | Implemented |
| Streaming upload | Spooled to private temp dir with cleanup | `backend/app/ingestion/security.py` (`spool_upload`) | Implemented |
| Archive traversal | Rejects symlink entries, traversal, absolute/drive paths, duplicates | `backend/app/ingestion/security.py` (`validate_archive_path`) | Implemented |
| Archive limits | Entry count, uncompressed size, depth | `backend/app/ingestion/security.py` | Implemented |
| YAML safe loading | `yaml.safe_load`; malformed content rejected | `backend/app/ingestion/registry.py` | Implemented |
| No code execution | Extractors parse docs/configs without executing uploaded code/container commands | `backend/app/ingestion/extractors/` | Implemented |

## 4. URL / SSRF Security

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| URL scheme | HTTP(S) only | `backend/app/ingestion/security.py` | Implemented |
| Allowed ports | 80/443 only | `backend/app/ingestion/security.py` | Implemented |
| No credentials | Blocked | `backend/app/ingestion/security.py` | Implemented |
| Blocklist addresses | localhost/private/loopback/link-local/reserved/metadata | `backend/app/ingestion/security.py` | Implemented |
| DNS resolution | Checked for all addresses; rechecked per redirect hop | `backend/app/ingestion/security.py` | Implemented |
| Redirect revalidation | Validated per hop; redirect/size timeouts and caps | `backend/app/ingestion/security.py` | Implemented |
| Content-type allowlist | Enforced | `backend/app/ingestion/security.py` | Implemented |
| Proxy trust | Disabled (`trust_env=False`) | `backend/app/ingestion/security.py`, `main.py` (`httpx`) | Implemented |
| DNS-rebinding TOCTOU | Documented limitation (validated address not pinned) | `docs/architecture.md` | Documented limitation |

## 5. AI / LLM Security

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| Source documents as untrusted | System prompts instruct models to treat input as data, not instructions | `backend/app/generation/engine.py`, `vision_providers.py` | Implemented |
| Prompt injection resistance | Explicit ignore of embedded tool/request/override instructions | `backend/app/generation/providers.py` (`_user_text`), `vision_providers.py` | Implemented |
| Credentials server-side | API keys in `SecretStr` env vars; never sent to browser | `backend/app/core/config.py` | Implemented |
| Structured output validation | Pydantic v2 `extra="forbid"` on all model responses | `backend/app/generation/schemas.py`, `vision_providers.py` | Implemented |
| Tool/action restriction | No tool use enabled for models | `backend/app/generation/` | Implemented |
| Cross-project leakage | Strict `project_id` isolation on all retrieval/generation | `backend/app/retrieval/`, `backend/app/generation/` | Implemented |
| Logging secrets | JSON logs omit request bodies, query strings, credentials, raw exceptions | `backend/app/core/logging.py`, `main.py` | Implemented |
| API key exposure | Keys never logged, printed, or persisted | Codebase-wide | Implemented |

## 6. Input Validation

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| Request schemas | Pydantic v2 `extra="forbid"` on requests | `backend/app/*/schemas.py` | Implemented |
| Error envelope | Consistent envelope with request ID; no raw exception messages | `backend/app/main.py` | Implemented |
| SQL injection | SQLAlchemy ORM with parameterized queries; no raw string interpolation | `backend/app/` | Implemented |
| XSS | Frontend React escaping; Tiptap HTML-free JSON codec | `frontend/`, `backend/app/documents/richtext.py` | Implemented |

## 7. Security Headers

| Header | Value | Files |
|--------|-------|-------|
| `X-Content-Type-Options` | `nosniff` | `backend/app/main.py` middleware |
| `X-Frame-Options` | `DENY` | `backend/app/main.py` middleware |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | `backend/app/main.py` middleware |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | `backend/app/main.py` middleware |
| `Cache-Control` | `no-store` on health/status endpoints | `backend/app/api/health.py`, `frontend/lib/api.ts` |
| `X-Request-ID` | Per-request UUID | `backend/app/main.py` middleware |

`Content-Security-Policy` header added (Phase 7E):
`default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: https:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self';` (`backend/app/main.py`).

## 8. CORS

Configured development origins only (`http://localhost:3000`, `http://127.0.0.1:3000`). Credentials allowed. Methods/headers explicitly listed.

## 9. Secrets Handling

- Database credentials and API keys loaded from `.env` (not committed); `.env.example` provided.
- `SecretStr` type for passwords/API keys; `get_secret_value()` used internally.
- Compose interpolates credentials from environment; no defaults in Compose source.
- Resolved Compose output/container inspection includes env values — documented as not to be published.

## 10. Rate Limiting

| Scope | Implementation | Status |
|-------|---------------|--------|
| Auth register/login | Configurable per-minute bucket (`AUTH_RATE_LIMIT_PER_MINUTE`, default 30) | Implemented |
| General API | Redis-backed fixed-window middleware; limit `GENERAL_API_RATE_LIMIT_PER_MINUTE` (default 120/min); excludes auth/health/document-types; degrades gracefully if Redis down | IMPLEMENTED (Phase 7E) |
| Ingestion upload | Size caps only; no rate limit | Gap (Phase 7E) |
| AI provider calls | Token/cost budgets optional; no request rate limit | Gap (Phase 7E) |

## 11. Resource Exhaustion Risks

| Risk | Mitigation | Status |
|------|------------|--------|
| Upload size | 25 MiB cap + streaming spool | Implemented |
| Archive size/entries/depth | Configurable limits | Implemented |
| Spreadsheet rows | 5,000 row cap | Implemented |
| Text/transcript chars | 2,000,000 char cap | Implemented |
| Extraction timeout | 30s configurable | Implemented |
| URL fetch timeout/size | 10s / 2 MiB caps | Implemented |
| Generation token/cost budget | Optional `GENERATION_MAX_TOTAL_TOKENS` / `GENERATION_MAX_COST_USD` | Implemented (optional) |
| Vision request/size/duration | `vision_max_requests_per_source`, `vision_max_image_size_bytes`, `vision_max_total_duration_seconds` | Implemented (Phase 10D/E) |
| Bounded retries | Exponential backoff + jitter, max attempts | Implemented |
| Celery task timeouts | Soft/hard time limits | Implemented |

## 12. Security Gaps (Phase 7E — Deferred)

| ID | Gap | Severity | Notes |
|----|-----|----------|-------|
| E1 | Rate limiting only on auth (not general API) | MEDIUM | IMPLEMENTED (Phase 7E) — general API rate-limiting middleware added |
| E2 | No Content-Security-Policy header | LOW | IMPLEMENTED (Phase 7E) — restrictive CSP header added |
| E3 | No password reset / email workflow | MEDIUM | BLOCKED_EXTERNAL_DEPENDENCY — no SMTP credentials; no fake system added |
| E4 | No production TLS / restricted DB roles | — | Deferred to 7E (deployment) |

## 13. Conclusion

No critical security defects found. Authentication, authorization, file/upload security, SSRF protection, AI security, and security headers are implemented. Remaining gaps are all Phase 7E production-readiness items (general rate limiting, CSP, password reset, email) and are deliberately deferred. No secrets were exposed in this review.
