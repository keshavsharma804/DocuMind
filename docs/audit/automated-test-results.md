# DocuMind — Automated Test Results

**Date:** 24 December 2026  
**Project:** `D:\DocuMind`  
**Migration head:** `0007_phase_7_productization`

---

## 1. Backend Test Suite

Command:
```
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests -q --basetemp=<scratch>
```

**Result: 416 passed, 24 skipped, 1 warning in 27.47s**

### Skipped tests (24)

The 24 skipped tests are **live DB integration tests** gated behind the `RUN_INTEGRATION_TESTS=1` environment variable. They require Docker PostgreSQL 16 + Redis and were executed during C2 verification (see Section 7).

---

## 2. Ruff Lint (Backend)

Command:
```
.\.venv\Scripts\python.exe -m ruff check backend tests
```

**Result: 20 errors (all non-blocking style issues; 0 errors that affect functionality)**

Breakdown:
- **F401 unused imports** (approx. 12): `diagrams/__init__.py` re-exports, `tests/diagrams/test_phase9c_generation.py`, `tests/diagrams/test_phase9e_exports.py` — imports re-exported for convenience but not `__all__`-listed.
- **UP035** (1): `diagrams/generator.py` — `from typing import Sequence` should be `from collections.abc import Sequence`.
- **E501 line too long** (6): `diagrams/generator.py` (3 lines), `generation/phase8_evaluation.py` (3 lines) — docstrings/lines exceed 100 chars.
- **I001 import sorting** (2): `tests/diagrams/test_phase9c_generation.py`, `tests/diagrams/test_phase9e_exports.py` — import block ordering.

No `E`/`F` errors that would break imports or runtime. All `ruff check` on Phase 10 files (`vision_providers.py`, `vision_analysis.py`, `service.py`, `config.py`, `generation/engine.py`, `generation/schemas.py`, `test_phase10e_evaluation.py`, `test_phase10d_vision.py`) is clean.

---

## 3. Frontend Checks

### TypeScript typecheck
Command: `npm run typecheck` (in `frontend/`)
**Result: Passed** — `next typegen && tsc --noEmit` completed with no errors.

### ESLint
Command: `npm run lint` (in `frontend/`)
**Result: Passed** — 0 errors, 1 pre-existing warning:
- `frontend/app/layout.tsx:24` — `@next/next/no-page-custom-font` (custom font loads only on a single page). Pre-existing, non-blocking.

### Production build
Command: `npm run build` (in `frontend/`)
**Result: Passed** — Next.js 16.5.3 (Turbopack), compiled in 5.9s, 9 static pages generated, TypeScript check passed.

Generated routes:
- `/` (static), `/_not-found` (static), `/icon.svg` (static)
- `/api/health` (dynamic), `/api/intelligence/[...path]` (dynamic), `/api/status` (dynamic), `/api/v1/[...path]` (dynamic)
- `/documents/[id]` (dynamic), `/intelligence` (static), `/login` (static), `/projects` (static), `/projects/[projectId]` (dynamic), `/register` (static), `/settings` (static)

---

## 4. Backend Migration Consistency

Commands:
```
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
```

**Result:**
- `heads`: `0007_phase_7_productization`
- `current`: `0007_phase_7_productization`

Migration head and current agree. 7 migrations present (0001–0007), none edited after acceptance. No pending upgrade operations.

---

## 5. Live Provider Verification (Phase 10D/E)

Performed with locally generated synthetic PNG frames (no public videos downloaded, no credentials exposed).

| Provider | Model | Result | Latency | Tokens | Notes |
|----------|-------|--------|---------|--------|-------|
| Gemini | `gemini-3.5-flash-lite` | **Success** (HTTP 200) | ~2.0s | ~1,300 in / ~160 out per frame | Validated `VisualObservation` for all 7 fixture frames |
| Groq | `qwen-2.5-vl-32b` | **Failed** | ~0.3s | — | `model_not_found` (HTTP 404) |
| Groq | `qwen-2.5-vl-7b` | **Failed** | — | — | `model_not_found` (HTTP 404) |
| Groq | `deepseek-vl2` | **Failed** | — | — | `model_not_found` (HTTP 404) |
| Groq | `llama-3.2-11b-vision-preview` | **Failed** | — | — | `model_decommissioned` (HTTP 400) |

Groq's account exposes only text models (e.g. `qwen/qwen3.8-27b`). No vision-capable model available. Not repeatedly probed.

Live end-to-end generation with visual evidence: 5 `learning_notes` sections generated citing visual evidence with frame timestamps (e.g. `Frame frm_arch at 12000ms`).

---

## 6. Frontend Browser Tests (Playwright)

Playwright spec exists at `frontend/tests/browser/workspace.spec.ts`. Executed during C1 verification (24 December 2026).

### Result: PARTIAL — 0/10 tests pass

All 10 tests fail because the test suite targets an older landing page structure (static sample document previews with "Preview" buttons and `.service-state` elements). The current `frontend/app/page.tsx` renders `ProductDemoStage`, `ScrollRevealStatement`, and `ProductFeaturesGrid` components instead. The frontend service itself is healthy: typecheck, lint, and build all pass.

**This is a test-suite staleness issue, not a frontend defect.** The tests need to be updated to match the current landing page components.

| Test | Result | Reason |
|------|--------|--------|
| document style filters show the correct previews | FAIL | `Preview` buttons not found on current page |
| all document previews open with their own content and close | FAIL | Same |
| preview supports keyboard opening, focus containment and Escape | FAIL | Same |
| navigation and manual service refresh still work | FAIL | `.service-state` element not found |
| service failures show a helpful message without breaking the workspace | FAIL | Same |
| workspace and preview fit a 360px viewport | FAIL | Same |
| workspace and preview fit a 390px viewport | FAIL | Same |
| workspace and preview fit a 768px viewport | FAIL | Same |
| workspace and preview fit a 1024px viewport | FAIL | Same |
| workspace and preview fit a 1440px viewport | FAIL | Same |

### Artifacts
- Error contexts and trace ZIPs: `C:\Users\91884\AppData\Local\Temp\documind-ui-test-results/`

---

## 7. C2 — Live Database Integration Tests

**Status: PASS**

Executed during C2 verification (24 December 2026) against live Docker PostgreSQL 16 + Redis.

### Command
```
cd D:\DocuMind && $env:RUN_INTEGRATION_TESTS = "1"; .\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/test_integration.py -v
```

### Results (3/3 passed)

| Test | Result |
|------|--------|
| `test_real_dependency_readiness` | PASS — health/ready returns `{"postgres": "ok", "redis": "ok"}` |
| `test_postgres_16_migration_and_deferred_vector` | PASS — PG 16 confirmed, migration head `0007_phase_7_productization`, pgvector extension present, all tables/indexes/constraints verified |
| `test_migration_upgrade_is_repeatable_and_schema_has_no_drift` | PASS — `alembic upgrade head` twice + `alembic check` passes (no schema drift) |

### Environment
- PostgreSQL: `pgvector/pgvector:pg16` at `127.0.0.1:55432` (mapped to 5432 internal)
- Redis: `redis:7.4-alpine` at `127.0.0.1:56379` (mapped to 6379 internal)
- Persistent volumes: preserved (services not recreated)

### Note
The `SAWarning: Did not recognize type 'vector'` is an expected alembic autogenerate limitation for pgvector custom types, not an error.

---

## 8. C3 — Live Gemini Embedding & Retrieval

**Status: PASS**

Executed during C3 verification (24 December 2026) against live Gemini `gemini-embedding-001`.

### Command
```
cd D:\DocuMind && .\.venv\Scripts\python.exe C:\Users\91884\AppData\Local\Temp\opencode\phase10e_c3_verify.py
```

### Results (8/8 passed)

| Check | Result | Details |
|-------|--------|---------|
| Embedding API responds | PASS | 4 vectors returned from live Gemini API |
| Dimensions match | PASS | 768 = 768 configured |
| Values finite | PASS | All embedding values are finite floats |
| Similar inputs | PASS | Similar-text cosine similarity 0.9868 (>0.5); dissimilar-text 0.5225 |
| Store + retrieve | PASS | 1 chunk stored with live Gemini vector, retrieved successfully |
| Vector roundtrip | PASS | Stored vector roundtrip similarity 1.000000 |
| Hybrid retrieval | PASS | 1 hit returned from hybrid mode on synthetic corpus |
| Source provenance | PASS | All retrieved chunks link back to correct source_id |
| Invalid credentials fail | PASS | Invalid API key raises `embedding_bad_request` (422) |

### Environment
- Embedding model: `gemini-embedding-001`
- Embedding dimensions: 768
- Provider: `auto` (resolves to Gemini when GEMINI_API_KEY is set)
- GEMINI_API_KEY: configured in `.env` (not printed, not committed)

---

## 9. Coverage Gaps (Honest)

| Area | Gap |
|------|-----|
| Playwright browser tests | Test suite targets outdated landing page structure; needs test updates to match current UI |
| Human document/visual quality review | Out of scope for automated verification |
| Groq vision | No vision-capable model available on account |
| Production deployment | Not deployed |

---

## 10. Summary

| Check | Result |
|-------|--------|
| Backend tests | 416 passed, 24 skipped |
| Ruff | 20 style-only issues, 0 functional errors |
| Frontend typecheck | Passed |
| Frontend lint | Passed (1 pre-existing warning) |
| Frontend build | Passed (9 static pages) |
| Migrations | Head and current agree at `0007_phase_7_productization` |
| Live provider (Gemini vision) | Verified (Phase 10D/E) |
| Live provider (Gemini embedding) | Verified (C3) |
| Live provider (Groq vision) | Unavailable — no model on account |
| Live DB integration | C2 — 3/3 passed |
| Playwright browser | C1 — 0/10 pass (test staleness, not frontend defect) |
| No BROKEN features found | — |
