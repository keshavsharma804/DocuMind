# Phase 7E — Test Results

**Date:** 2026-12-24  
**Environment:** Windows host, Python 3.12.4, `.venv`, no Docker Compose services running (live DB integration tests skipped).

---

## Backend Test Results

### Full Regression Suite

| Suite | Command | Passed | Failed | Skipped |
|-------|---------|--------|--------|---------|
| All backend tests | `pytest tests/ -q --basetemp="D:\DocuMind\.pytest_scratch" -c backend/pyproject.toml -p no:cacheprovider` | 434 | 0 | 24 |

**Skip reason:** 24 tests are live DB integration tests gated behind `RUN_INTEGRATION_TESTS=1` and require Docker Compose services (PostgreSQL 16, Redis, backend, worker, beat, frontend).

### Phase 7E Security Tests (`tests/auth/test_security_phase7e.py`)

| Test | Result |
|------|--------|
| `test_csp_header_present_on_api_response` | PASSED |
| `test_csp_security_headers_present` | PASSED |
| `test_enforce_rate_limit_blocks_excess_requests` | PASSED |
| `test_enforce_rate_limit_degrades_when_redis_unavailable` | PASSED |
| `test_general_api_rate_limit_excludes_auth_and_health` | PASSED |
| `test_unauthenticated_protected_endpoint_returns_401` | PASSED |

**Total: 6 passed, 0 failed, 0 skipped**

### Phase 7E Backup/Restore Logic Tests (`tests/test_backup_restore_logic.py`)

| Test | Result |
|------|--------|
| `test_sha256_sidecar_generation_and_verification` | PASSED |
| `test_integrity_check_detects_corruption` | PASSED |
| `test_backup_dir_constant` | PASSED |
| `test_restore_uses_isolated_db_name` | PASSED |

**Total: 4 passed, 0 failed, 0 skipped**

### Lint

| Tool | Target | Result |
|------|--------|--------|
| `ruff check` | `backend/app/main.py backend/app/core/config.py` | All checks passed |
| `ruff check` | `tests/auth/test_security_phase7e.py tests/test_backup_restore_logic.py` | All checks passed |

### Docker Compose Config

| Command | Result |
|---------|--------|
| `docker compose config --quiet` | Valid (no output = success) |

---

## Frontend Test Results (unchanged from B2/B2.1 baseline)

| Check | Result |
|-------|--------|
| `npm run typecheck` | Passed |
| `npm run lint` | 0 errors, 1 pre-existing warning |
| `npm run build` | Passed (9 static pages) |
| `node --test tests/*.mjs` | 38 passed, 3 failed (smoke tests require live dev server — pre-existing, unrelated to Phase 7E) |

---

## Integration Test Environment

- **Not executed live:** Docker Compose services were not running in this session, so `RUN_INTEGRATION_TESTS=1` integration tests were skipped (24 skipped).
- **Backup/restore live test:** `pg_dump`/`psql` are not on the Windows host PATH (they exist only inside the Docker postgres container). The backup/restore script logic was verified via unit tests; the live end-to-end backup/restore against Docker must be run when Compose services are available.

---

## Evidence of No Regression

The pre-Phase-7E baseline was 424 passed / 24 skipped. After Phase 7E changes: 434 passed / 24 skipped. The +10 accounts for the 6 security tests + 4 backup/restore logic tests. Zero failures introduced.
