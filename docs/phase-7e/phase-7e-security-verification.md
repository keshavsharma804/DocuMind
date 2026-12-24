# Phase 7E — Security Verification

**Date:** 2026-12-24  
**Scope:** Safe, non-destructive inspection only. No penetration testing, no secret exposure.

---

## 1. Authentication and Sessions

| Control | Implementation | Files | Status |
|---------|---------------|-------|--------|
| Password hashing | Argon2id via `argon2-cffi` | `backend/app/auth/security.py` | VERIFIED_EXISTING |
| Session tokens | SHA-256-hashed opaque cookies | `backend/app/auth/security.py`, `service.py` | VERIFIED_EXISTING |
| Cookie attributes | `HttpOnly`, `SameSite=Lax`, `Secure` (production) | `backend/app/auth/security.py` | VERIFIED_EXISTING |
| Session rotation | On login/register | `backend/app/auth/service.py` | VERIFIED_EXISTING |
| Session revocation | Revocation on logout; `revoked_at` tracked | `backend/app/auth/service.py` | VERIFIED_EXISTING |
| CSRF protection | Double-submit cookie + `X-CSRF-Token` + Origin validation | `backend/app/auth/security.py`, `main.py`, `dependencies.py` | VERIFIED_EXISTING |
| Auth rate limits | Per-minute buckets on register/login | `backend/app/auth/security.py`, `api/auth.py` | VERIFIED_EXISTING |
| Unauthorized API access | 401 on all protected routes without session | `backend/app/auth/dependencies.py` | VERIFIED_EXISTING |

Existing auth integration tests (`tests/auth/test_auth_integration.py`) verify register/login/logout, CSRF, cookie security headers, session fixation protection, origin validation, cross-user isolation (404), and legacy project preservation.

---

## 2. Authorization and Ownership Isolation

Every protected resource enforces backend authorization filtered by `project_id`/`owner_id`. Cross-user access returns 404 (not 403) to avoid enumeration.

| Resource | Enforcement | Status |
|----------|-------------|--------|
| Projects | `require_project_owner` dependency | VERIFIED_EXISTING |
| Sources | Filtered by `project_id`/`owner_id` | VERIFIED_EXISTING |
| Documents | Filtered by `project_id`/`owner_id` | VERIFIED_EXISTING |
| Plans | Filtered by `project_id`/`owner_id` | VERIFIED_EXISTING |
| Jobs | Filtered by `project_id`/`owner_id` | VERIFIED_EXISTING |
| Exports | Filtered by `project_id` | VERIFIED_EXISTING |
| Document versions | Filtered by `project_id` | VERIFIED_EXISTING |
| Intelligence findings | Filtered by `project_id` | VERIFIED_EXISTING |
| Proposals | Filtered by `project_id` | VERIFIED_EXISTING |

Covered by `tests/auth/test_auth_integration.py::test_cross_user_project_isolation_returns_404`.

---

## 3. Content Security Policy (CSP) — NEW (Phase 7E)

Added to `backend/app/main.py` response headers:

```
default-src 'self';
script-src 'self' 'unsafe-inline';
style-src 'self' 'unsafe-inline' https://fonts.googleapis.com;
font-src 'self' https://fonts.gstatic.com;
img-src 'self' data: https:;
connect-src 'self';
frame-ancestors 'none';
base-uri 'self';
```

### Design rationale
- **`frame-ancestors 'none'`** — clickjacking protection.
- **`base-uri 'self'`** — prevents base-URI hijacking.
- **`connect-src 'self'`** — frontend only calls the same-origin API proxy; no external data exfiltration via fetch/XHR.
- **`font-src` limited to `fonts.gstatic.com`** — Google Fonts used by frontend layout.
- **No `unsafe-eval`** — prevents code injection via `eval()`/`setTimeout(string)`.
- **`unsafe-inline` for script/style** — required because Next.js/Tailwind inject inline styles and hydration scripts. Removing it would break the UI. This is a deliberate, documented tradeoff; no secrets are reflected in inline scripts.

### Verification
`tests/auth/test_security_phase7e.py::test_csp_header_present_on_api_response` confirms the CSP header is present and does not contain `unsafe-evol`.

### Complementary headers (already present)
- `X-Frame-Options: DENY`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`
- `X-Request-ID` per-request UUID

---

## 4. General API Rate Limiting — NEW (Phase 7E)

Added to `backend/app/main.py` as an HTTP middleware (`general_rate_limit`) that runs before `observe_request`.

- **Bucket:** `general_api` (fixed window, Redis-backed via `enforce_rate_limit`)
- **Limit:** `general_api_rate_limit_per_minute` setting (default 120/min, configurable 1–10000)
- **Excluded paths:** `/api/v1/auth/` (own per-bucket auth limits), `/api/v1/health/` (liveness/readiness), `/api/v1/document-types` (public reference data)
- **Graceful degradation:** If Redis is unavailable, requests are allowed through (never locks out all users)
- **Response:** HTTP 429 with `error.code = "rate_limited"` on exceeded limit

### Configuration (`.env`)
```
GENERAL_API_RATE_LIMIT_PER_MINUTE=120
```

### Verification
`tests/auth/test_security_phase7e.py::test_enforce_rate_limit_blocks_excess_requests` confirms 429 is returned after the limit is exceeded. `test_enforce_rate_limit_degrades_when_redis_unavailable` confirms graceful degradation.

---

## 5. Security Gaps Remaining (Documented)

| ID | Gap | Severity | Disposition |
|----|-----|----------|-------------|
| K5 | Password reset / email workflow | MEDIUM | BLOCKED_EXTERNAL_DEPENDENCY — no SMTP credentials; no fake/partial system added |
| — | Production TLS / restricted DB roles | — | Deployment concern (Phase 7E deployment deferred) |
| — | Production monitoring/alerting dashboards | — | Observability concern (structured logging + health endpoints in place) |

No secrets were exposed in this review.
