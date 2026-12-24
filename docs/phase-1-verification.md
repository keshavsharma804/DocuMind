# Phase 1 verification

Executed on 23 December 2026 (IST) on Windows with Docker Desktop/Linux containers, Python 3.12.4, Node.js 22.22.2, Docker 29.7.2 and Compose 5.5.1. Container tests use Python 3.12.16. Commands run from `D:\acme\acemate\DocuMind` unless specified.

## Results

| Check | Command / procedure | Observed result |
| --- | --- | --- |
| Compose validation | `docker compose config --quiet` | Exit 0; credentials required from environment |
| Database startup | `docker compose up -d --wait postgres redis` | Both containers healthy |
| Full application | `docker compose up --build -d --wait` | PostgreSQL, Redis, backend and frontend healthy; migrate exited 0 |
| PostgreSQL probe | `docker compose exec postgres sh -c 'pg_isready -U "$POSTGRES_USER" -d documind'` | Accepting connections |
| Redis probe | `docker compose exec redis redis-cli ping` | `PONG` |
| Migration | `.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head` | Exit 0 |
| Migration version | `docker compose exec backend alembic current` | `0001_foundation (head)` |
| Schema drift | `docker compose exec backend alembic check` | `No new upgrade operations detected.` |
| Backend offline tests | `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests` | 13 passed, 3 explicitly skipped integration tests |
| Backend live integration + unit tests | Set `$env:RUN_INTEGRATION_TESTS='1'`, then run the preceding pytest command | 16 passed in 3.45s on the final local run |
| Container tests | `docker compose --profile test run --build --rm tests` | 16 tests passed on Linux in 2.82s on the final run |
| Python lint and format | `.\.venv\Scripts\python.exe -m ruff check backend tests` and `.\.venv\Scripts\python.exe -m ruff format --check backend tests` | All checks passed; 13 files already formatted |
| Frontend checks (from `frontend`) | `npm run lint`, `npm run typecheck`, `npm run build` | All exit 0; route types generated before TypeScript check; production build succeeds |
| Frontend HTTP tests (from `frontend`) | `npm test` | 3 passed; final healthy run 459.54ms total, status proxy test 32.54ms |
| Backend outage | `docker compose stop backend`; set `$env:EXPECT_BACKEND_UNAVAILABLE='1'`; `npm --prefix frontend test`; restore with `docker compose start --wait backend` in `finally` | All 3 tests passed; frontend health and dashboard stayed available; status 503 with backend unavailable and dependent services unknown; proxy test 5126.83ms |
| Redis outage | `docker compose stop redis`; inline Python `urllib.request` probes of backend live/ready; restore with `docker compose start --wait redis` in `finally` | Liveness 200; readiness 503; PostgreSQL ok, Redis unavailable; readiness 4026.30ms, below six-second assertion |
| Browser layout | Playwright Chromium: dashboard at 1440×1100 and 390×844; inspect document width | No horizontal overflow; document widths 1425 and 375 respectively (scrollbar accounts for difference) |
| Browser behavior | Wait for three `Connected` labels, click `Refresh status`, wait for completion | All three services connected; refresh works; SVG app icon returns 200 |
| UI review | 21st review of page, CSS and service-status component | 0 errors, 0 warnings; 26 informational color-token suggestions, retained as local component styling |
| Existing Acemate regression | From `D:\acme\acemate\backend`: `.\venv\Scripts\python.exe -B -m unittest discover -s tests -v` | 14 passed in 0.548s; no live LLM calls |
| Secret exclusion | `git check-ignore .env` | `.env` is ignored |
| Whitespace | `git diff --check` | Exit 0; existing parent files emit LF/CRLF notices |

The backend integration tests verify PostgreSQL major version 16, database `documind`, real SQL connectivity, real Redis connectivity, repeated migration upgrades, no schema drift, pgvector available to install, and the vector extension still disabled.

Screenshots were visually inspected and stored outside the repository at `C:\Users\91884\AppData\Local\Temp\documind-desktop.png` and `documind-mobile.png`. Browser output, test records and fixtures do not use Acemate history or upload directories. No existing parent source file was edited; the parent engineering log receives a cross-reference only.

## Issues found and corrected

- Resource cleanup test initially attempted to replace a read-only SQLAlchemy engine instance method; changed the test to patch the class method and confirmed shutdown awaits both cleanup operations.
- Credential validation test initially assumed an environment value existed during integration runs; made environment removal conditional. Offline defaults no longer override integration settings.
- Next.js lint caught a plain home link and effect-driven synchronous state updates; used Next Link and moved state updates into the asynchronous status response handler.
- Added explicit asyncio fixture scope and Alembic path separator to avoid configuration warnings.
- Browser inspection found a missing favicon; added the application SVG icon and verified HTTP 200.
- Type checking generates Next route types first, so a fresh checkout does not depend on previously generated `.next` files.
- Backend image dependency installation is cached independently from application source changes.

## Limits

- This is a development foundation, not production acceptance. No authentication, ingestion, AI, RAG, workers, diagrams, editor, exports or deployment are implemented or claimed tested.
- No Gemini/Groq API keys were copied or used. Provider placeholders document the user's intended later configuration only.
- No benchmark/load test, browser matrix, automated accessibility audit, backup/restore exercise or disaster recovery test was performed. Health timings are individual development observations, not performance guarantees.
- PostgreSQL and Redis use persistent Docker volumes. Redis was restarted during outage checks and the migration version remains present across app restarts; no application-data durability/backup test was performed because Phase 1 creates no domain records.
- The test stack emits one non-failing Starlette warning recommending `httpx2` instead of `httpx`. The supported TestClient compatibility path passes in Windows and Linux. npm installation also reports the selected ESLint 9 line as deprecated; lint works, and npm reports zero vulnerabilities. These warnings are not hidden.
- The ignored local `.env` uses a generated database password and free ports 55432/56379; credentials were never printed. Standard PostgreSQL/Redis ports were already occupied and were left untouched. Named volumes should be preserved.
- Application dependencies are locked, but Docker image tags and Python build tooling are not pinned to digests/complete build hashes. Production reproducibility and hardening remain later work.

Phase 1 stops here. No later phase has been started.
