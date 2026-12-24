# DocuMind

<p align="center">
  <a href="https://github.com/keshavsharma804/DocuMind">
    <img src="docs/screenshots/placeholder-hero.png" alt="DocuMind hero" width="200"/>
  </a>
</p>

A document intelligence platform built as a modular monolith. **Current scope: Phase 7 Milestones A, B (with remediation), C (with formatting correction) & D (light-mode product UI + interactive 4-step Product Tour).** API version is **`0.7.1`** (`70` OpenAPI paths, migration `0007_phase_7_productization`). All project-scoped routes require authentication (`401` unauthenticated, `404` cross-user/legacy). Long-running tasks run on the `worker` Compose service with automatic stale-job sweeping via `beat`. Milestone E (final prod polish & deployment hardening) is not yet started.

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-blue?logo=python" alt="Python 3.12"/>
  <img src="https://img.shields.io/badge/Next.js-16-black?logo=nextdotjs" alt="Next.js 16"/>
  <img src="https://img.shields.io/badge/PostgreSQL-16-blue?logo=postgresql" alt="PostgreSQL 16"/>
  <img src="https://img.shields.io/badge/Redis-7.4-red?logo=redis" alt="Redis 7.4"/>
  <img src="https://img.shields.io/badge/Celery-5-blue?logo=celery" alt="Celery 5"/>
  <img src="https://img.shields.io/badge/Tiptap-3-black?logo=react" alt="Tiptap 3"/>
  <img src="https://img.shields.io/badge/Tests-434_passing-green" alt="Tests"/>
  <img src="https://img.shields.io/badge/License-Private-lightgrey" alt="License"/>
</p>

---

## Product Screenshots

> **Add real screenshots here:** Run `docker compose up --build -d --wait`, open http://localhost:3000, and capture screenshots of each screen. Save them to `docs/screenshots/` and update the paths below.

| Screen | Placeholder | Status |
|--------|-------------|--------|
| Landing page | `docs/screenshots/landing.png` | ⬜ Add screenshot |
| Register / Login | `docs/screenshots/auth.png` | ⬜ Add screenshot |
| Projects dashboard | `docs/screenshots/projects.png` | ⬜ Add screenshot |
| Project workspace | `docs/screenshots/workspace.png` | ⬜ Add screenshot |
| Sources management | `docs/screenshots/sources.png` | ⬜ Add screenshot |
| Document workspace (Tiptap editor) | `docs/screenshots/editor.png` | ⬜ Add screenshot |
| Intelligence page | `docs/screenshots/intelligence.png` | ⬜ Add screenshot |
| Settings | `docs/screenshots/settings.png` | ⬜ Add screenshot |
| Mobile navigation | `docs/screenshots/mobile.png` | ⬜ Add screenshot |

Example markdown to embed a screenshot once captured:

```markdown
![Landing page](./docs/screenshots/landing.png)
```


The standalone workspace is at **`D:\DocuMind`**. The dashboard still shows the Phase 1 workspace frame and static sample document previews; ingestion, planning and generation are exposed through the backend API and are not yet wired into the UI.

## Start everything with Docker

Prerequisite: Docker Desktop (Linux containers) or Docker Engine with Compose v2+. No host PostgreSQL, Redis, Python or Node installation is needed for this path.

From the `DocuMind` directory in PowerShell:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `POSTGRES_USER` and a nonempty `POSTGRES_PASSWORD` in `.env`. Use a randomly generated local password; never commit this file. Ports are configurable there. If PostgreSQL/Redis ports are occupied, use `POSTGRES_PORT=55432` and `REDIS_PORT=56379`. Internal container ports stay 5432/6379. Database name is `documind`.

```powershell
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps -a
```

Compose waits for PostgreSQL and Redis health, applies migrations using a one-shot `migrate` service, starts FastAPI, then starts the frontend. The migration container exiting with code 0 is expected. The backend image installs system `tesseract-ocr` for image/scanned-PDF OCR.

Default URLs:

- Dashboard: http://localhost:3000
- Frontend liveness: http://localhost:3000/api/health
- Combined backend status through frontend: http://localhost:3000/api/status
- API documentation: http://localhost:8000/docs
- Backend liveness: http://localhost:8000/api/v1/health/live
- Backend readiness (PostgreSQL + Redis): http://localhost:8000/api/v1/health/ready

Change URLs to match `FRONTEND_PORT` and `BACKEND_PORT`. For direct browser calls to the backend on a custom frontend port, update the JSON array in `CORS_ORIGINS`. The dashboard uses a same-origin server-side proxy; database credentials and internal hostnames are never sent to the browser.

## Source ingestion API

All routes are project-scoped under `/api/v1/projects/{project_id}/sources`. There is no authentication yet; the caller-supplied `project_id` is the only isolation key. Cross-project access returns 404.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/upload` | Multipart file upload (`file`, optional `display_name`). Supports PDF, DOCX, PPTX, TXT, Markdown, CSV, XLSX, images (PNG/JPEG), ZIP archives and technical files (SQL, OpenAPI JSON/YAML, JSON, YAML, Dockerfile, Compose). |
| `POST` | `/youtube` | Fetch a YouTube transcript by URL (`url`, optional `display_name`, `language`). Failure persists a `failed` source with `transcript_unavailable`; upload a manual transcript instead. |
| `POST` | `/webpage` | Fetch and extract a public webpage (`url`, optional `display_name`) with SSRF protections. |
| `POST` | `/transcript` | Register manual transcript content (`content`, `format`: `auto`, `srt`, `vtt` or `text`, optional `display_name`). |
| `GET` | `""` | List project sources with `limit` (1–100, default 50) and `offset`; returns `items` and `total`. |
| `GET` | `/{source_id}` | Source detail. |
| `GET` | `/{source_id}/status` | Extraction status, warnings/errors and job history. |
| `GET` | `/{source_id}/content` | Source detail plus ordered normalized blocks with metadata and provenance. |
| `DELETE` | `/{source_id}` | Delete source and cascade blocks/jobs (204). |

Create endpoints return 201 for a new source and support an optional `Idempotency-Key` header; replaying the same key in the same project returns 200 with the existing source. Validation failures before persistence return 413 (too large), 415 (unsupported format) or 422 (malformed/invalid input). Extraction failures after persistence return 201 with `extraction_status: "failed"` and classified `extraction_errors`, and are visible through `/status`.

Example upload from PowerShell (using any UUID as a project id):

```powershell
$project = [guid]::NewGuid()
curl.exe -X POST "http://localhost:8000/api/v1/projects/$project/sources/upload" `
  -F "file=@README.md" -F "display_name=Readme"
curl.exe "http://localhost:8000/api/v1/projects/$project/sources"
```

Extraction runs inline in the request using `asyncio.to_thread` with a configurable timeout; there is no background worker yet. Sources and structured blocks are stored in PostgreSQL tables `sources`, `source_blocks` and `source_extraction_jobs`. Stable block IDs use UUID5 over source id, order, block type and content hash. Optional tuning settings (loaded from `.env`): `INGESTION_MAX_UPLOAD_BYTES`, `INGESTION_MAX_URL_BYTES`, `INGESTION_MAX_ARCHIVE_ENTRIES`, `INGESTION_MAX_ARCHIVE_UNCOMPRESSED_BYTES`, `INGESTION_MAX_ARCHIVE_DEPTH`, `INGESTION_MAX_SPREADSHEET_ROWS`, `INGESTION_MAX_URL_REDIRECTS`, `INGESTION_MAX_TEXT_CHARS`, `INGESTION_MAX_TRANSCRIPT_CHARS`, `INGESTION_EXTRACTION_TIMEOUT_SECONDS`, `INGESTION_URL_TIMEOUT_SECONDS`.

## Document planning API (Phase 3)

Phase 3 converts a request plus optional project-scoped Phase 2 sources into a validated, editable document plan. It supports ten registered document types, eight task types, bounded lexical source understanding (no embeddings/vector retrieval), missing-information and conflict detection, provenance, diagram suggestions (planning only) and revision snapshots. Phase 4 document generation is described below.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/document-types` | List registered document types, their sections/diagrams/validation rules, and supported task types. |
| `GET` | `/api/v1/document-types/{document_type}` | Retrieve one registry entry. |
| `POST` | `/api/v1/projects/{project_id}/plans` | Submit a request (`request_text` plus optional task/document type, `source_ids`, config fields). Returns 201 with a draft or `needs_clarification` plan. |
| `GET` | `/api/v1/projects/{project_id}/plans` | List project plans (`limit`, `offset`, `total`). |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}` | Retrieve a full plan. |
| `PATCH` | `/api/v1/projects/{project_id}/plans/{plan_id}/config` | Update configuration; rebuilds dependent plan fields and appends a revision. Returns 409 once approved. |
| `PATCH` | `/api/v1/projects/{project_id}/plans/{plan_id}/sections` | Edit ordered sections/title/summary/diagrams; appends a revision. Returns 409 once approved. |
| `POST` | `/api/v1/projects/{project_id}/plans/{plan_id}/approve` | Validate and approve (no validation errors allowed); repeat approval returns 409. |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}/validation` | Current validation errors and warnings. |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}/revisions` | Persisted revision snapshots. |

All plan routes filter by the caller-supplied `project_id`; cross-project plans or sources return 404. There is no authentication yet. External research is disabled by default and is not executed in Phase 3 (enabling the flag adds a warning and missing-information item).

The default `PLANNING_PROVIDER=auto` uses Gemini when `GEMINI_API_KEY` is set, otherwise Groq when `GROQ_API_KEY` is set, otherwise the deterministic heuristic provider. Optional settings are documented in `.env.example`: `PLANNING_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, `PLANNING_MAX_SOURCES`, `PLANNING_MAX_BLOCKS_PER_SOURCE`, `PLANNING_MAX_BLOCK_CHARS`, `PLANNING_MAX_CONTEXT_CHARS`, `PLANNING_MAX_TOKENS`, `PLANNING_TIMEOUT_SECONDS`, `PLANNING_MAX_RETRIES`, `PLANNING_RETRY_BACKOFF_SECONDS`. No provider key is required for local development or tests.

```powershell
$plan = @{ request_text = "Create a PRD for a mobile expense tracking app for small businesses." } | ConvertTo-Json
curl.exe -X POST "http://localhost:8000/api/v1/projects/$project/plans" -H "Content-Type: application/json" -d $plan
curl.exe "http://localhost:8000/api/v1/projects/$project/plans"
```

## Document generation API (Phase 4)

Phase 4 converts an approved Phase 3 plan and its selected project-scoped Phase 2 sources into a validated canonical structured document. It performs bounded lexical knowledge extraction (no embeddings/vector retrieval), evidence/citation binding, section-by-section generation with bounded retries, validation and document versioning. Diagram output is limited to placeholders; nothing is rendered in a UI.

All routes are under `/api/v1` and filter by caller-supplied `project_id`; cross-project/unknown resources return 404.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/projects/{project_id}/plans/{plan_id}/generations` | Validate an approved plan and selected sources, run generation and return 201 with the job (`completed`, `partial` or `failed`) and document link. Optional body: `allow_explanations`. |
| `GET` | `/projects/{project_id}/generations` | List generations (`limit`, `offset`, `total`). |
| `GET` | `/projects/{project_id}/generations/{generation_id}` | Job status, stage, progress, options, usage, report and errors. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/sections` | Generated sections with blocks, evidence, citations, validation and metadata. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/sections/{section_id}` | One generated section. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/knowledge` | Knowledge items, conflicts, batches and usage. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/errors` | Classified generation/provider/validation issues. |
| `POST` | `/projects/{project_id}/generations/{generation_id}/cancel` | Cooperative cancellation; already-finished jobs return 409. |
| `GET` | `/projects/{project_id}/documents` | Document versions (`plan_id`, `limit`, `offset`). |
| `GET` | `/projects/{project_id}/documents/{document_id}` | Full canonical document JSON (`schema_version: "1.0"`). |

Unapproved plans return 409 `plan_not_approved`; missing selected sources return 409 `selected_source_missing`; invalid options return 422; finished-job cancellation returns 409 `generation_already_finished`. Re-running generation for the same approved plan creates the next document version. Generation runs inline in the request with knowledge and each completed section committed as they finish; there is no background worker yet.

The default `GENERATION_PROVIDER=auto` selects Gemini when `GEMINI_API_KEY` is set, otherwise Groq when `GROQ_API_KEY` is set, otherwise the deterministic heuristic provider (`heuristic` / `deterministic-v2`). Optional settings in `.env.example`: `GENERATION_PROVIDER`, `GENERATION_MODEL`, `GENERATION_MAX_TOKENS`, `GENERATION_TIMEOUT_SECONDS`, `GENERATION_MAX_RETRIES`, `GENERATION_RETRY_BACKOFF_SECONDS`, `GENERATION_MAX_KNOWLEDGE_BATCHES`, `GENERATION_MAX_BLOCKS_PER_BATCH`, `GENERATION_MAX_BATCH_CHARS`, `GENERATION_MAX_KNOWLEDGE_ITEMS`, `GENERATION_MAX_SECTION_ITEMS`, `GENERATION_MAX_SECTION_CONTEXT_CHARS`, `GENERATION_SECTION_MAX_ATTEMPTS`, `GENERATION_MAX_TOTAL_TOKENS`, `GENERATION_MAX_COST_USD` and optional provider token pricing keys. No provider key is required; tests use heuristic or mocked provider HTTP and make no live Gemini/Groq calls.

```powershell
# After creating and approving a plan (see Phase 3 section):
curl.exe -X POST "http://localhost:8000/api/v1/projects/$project/plans/$planId/generations" `
  -H "Content-Type: application/json" -d '{"allow_explanations": false}'
curl.exe "http://localhost:8000/api/v1/projects/$project/generations"
curl.exe "http://localhost:8000/api/v1/projects/$project/documents"
```

## Document intelligence, consistency & change impact API (Phase 6)

Phase 6 adds 19 project-scoped routes under `/api/v1` (API version `0.6.0`, migration `0006_document_intelligence`) and a minimal frontend workspace at **`/intelligence`**:

- **Knowledge & traceability**: `POST/GET /projects/{project_id}/knowledge/entities`, `GET .../entities/{entity_id}`, `POST/GET .../knowledge/relationships`, `GET .../traceability`.
- **Consistency**: `POST .../consistency/analyze`, `GET .../consistency/findings`, `GET/PATCH .../consistency/findings/{finding_id}`.
- **Change detection & impact**: `POST/GET .../changes`, `POST .../impact/analyze`, `GET .../impact/reports`.
- **Proposals & versioning**: `POST .../proposals/generate`, `GET .../proposals`, `GET .../proposals/{proposal_id}`, `POST .../approve`, `POST .../reject`, `GET .../documents/compare`, `POST .../documents/{document_id}/rollback`.
- **Evaluation**: `GET .../intelligence/evaluation` (runs the 10-scenario deterministic suite).

See [Phase 6 plan](docs/phase-6-plan.md) and [Phase 6 verification](docs/phase-6-verification.md).

## Hybrid retrieval and RAG API (Phase 5)

Phase 5 adds project-scoped indexing and retrieval under `/api/v1` (API version `0.5.0`, migration `0005_hybrid_retrieval`):

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/projects/{project_id}/sources/{source_id}/index` | Chunk source (parent/child), index FTS `tsvector`, embed child chunks (idempotent). |
| `POST` | `/projects/{project_id}/sources/{source_id}/reindex` | Force full re-chunk/re-embed of a source. |
| `GET` | `/projects/{project_id}/sources/{source_id}/indexing-status` | Latest indexing job status and counts. |
| `GET` | `/projects/{project_id}/sources/{source_id}/chunks` | Paginated chunk metadata and provenance (no raw vectors exposed). |
| `POST` | `/projects/{project_id}/retrieval/query` | Dense, sparse, hybrid (RRF), reranked, or bounded corrective retrieval with metadata pre-filtering and strict `project_id` isolation. |
| `GET` | `/projects/{project_id}/retrieval/evaluation` | Run the deterministic 18-case offline evaluation harness across all 6 modes. |

Phase 4 `POST /projects/{project_id}/plans/{plan_id}/generations` now accepts optional `retrieval_mode` (`auto`, `lexical`, `dense`, `sparse`, `hybrid`, `hybrid_rerank`, `hybrid_corrective`), automatically falling back to lexical when sources are unindexed. `EMBEDDING_PROVIDER=auto` selects Gemini (`gemini-embedding-001`) when `GEMINI_API_KEY` is set, otherwise offline `DeterministicHashEmbeddingProvider`. **Groq does not offer an embeddings endpoint.** See [Phase 5 plan](docs/phase-5-plan.md) and [Phase 5 verification](docs/phase-5-verification.md).

## Verify

```powershell
docker compose exec postgres sh -c 'pg_isready -U "$POSTGRES_USER" -d documind'
docker compose exec redis redis-cli ping
docker compose exec backend alembic current
docker compose exec backend alembic check
docker compose exec backend tesseract --version
docker compose --profile test run --build --rm tests
Invoke-RestMethod http://localhost:8000/api/v1/health/live
Invoke-RestMethod http://localhost:8000/api/v1/health/ready
Invoke-RestMethod http://localhost:8000/api/v1/document-types
Invoke-RestMethod http://localhost:3000/api/health
Invoke-RestMethod http://localhost:3000/api/status
```

Expected: PostgreSQL accepting connections; Redis `PONG`; migration head `0004_document_generation`; `alembic check` reports no pending upgrade operations; all 248 backend tests pass in the test profile (234 offline plus 14 gated integration tests); API version `0.4.0` with all 10 generation/document routes registered; document types returns 10 entries and 8 task types; health payloads report `ok`. Integration tests cover PostgreSQL 16, migration idempotency/schema drift, vector availability without enabling the extension, ingestion lifecycle/idempotency/isolation/delete cascade, planning lifecycle/revisions/validation/approval/isolation, and Phase 4 generation lifecycle/status/sections/knowledge/errors/document versions/isolation/validation failure. Integration tests create synthetic records and remove them afterward; they do not downgrade the database.

Evaluation (offline heuristic, ten fixed in-memory scenarios; see verification for metrics and limitations):

```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m app.generation.evaluation
```

Detailed format matrix, benchmark timings, OCR evidence, security tests and limitations are in [Phase 2 verification](docs/phase-2-verification.md). Phase 3 planning behavior, deterministic evaluation results, migration/security notes and limitations are in [Phase 3 verification](docs/phase-3-verification.md). Phase 4 runtime/API evidence, migration cycle, evaluation results and explicit limitations (including 0/10 human-reviewed checklists, heuristic-only evaluation, zero cost heuristic-only and non-equivalent baseline) are in [Phase 4 verification](docs/phase-4-verification.md).

Frontend verification requires Node.js 22+:

```powershell
Set-Location frontend
npm ci
npm run lint
npm run typecheck
npm run build
npm test
npx playwright install chromium
npm run test:ui
```

`npm test` probes a running frontend at `http://127.0.0.1:3000`; set `FRONTEND_TEST_URL` for another address. It expects a healthy backend. For deliberate outage testing, set `EXPECT_BACKEND_UNAVAILABLE=1` and run it against a frontend configured with an unreachable `BACKEND_INTERNAL_URL`.

`npm run test:ui` verifies filters, sample dialogs, keyboard focus/Escape, service refresh/failure states, and responsive layouts at five widths. Browser traces and screenshots are written to the system temporary directory, outside the repository.

## Local development with Docker databases

Requires Python 3.12+, Node.js 22+ and Docker. OCR on the host is optional; image/scanned-PDF OCR uses host Tesseract when available. Keep database services in Compose:

```powershell
docker compose up -d --wait postgres redis
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock -r backend/requirements-test.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e backend
.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests
.\.venv\Scripts\python.exe -m ruff check backend tests
$env:RUN_INTEGRATION_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests
Remove-Item Env:RUN_INTEGRATION_TESTS
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000 --no-access-log
```

Offline tests are deterministic and mock network/OCR/provider HTTP; they skip the 14 live integration tests unless `RUN_INTEGRATION_TESTS=1`. Backend settings load `DocuMind/.env` regardless of the current directory, with process environment variables taking precedence. Missing/empty credentials fail configuration validation. Before starting local apps, stop containerized apps if they use the same ports: `docker compose stop frontend backend`.

In another PowerShell window:

```powershell
Set-Location frontend
npm ci
# Set this only when using a non-default backend port:
# $env:BACKEND_INTERNAL_URL = "http://127.0.0.1:8001"
npm run dev
```

`GEMINI_API_KEY` and `GROQ_API_KEY` are optional Phase 3 planning and Phase 4 generation provider credentials. When unset, `PLANNING_PROVIDER=auto` and `GENERATION_PROVIDER=auto` fall back to the deterministic heuristic providers, so no key is required or called in tests. External research is not implemented in Phase 3. No OpenAI or Anthropic key is needed. For deterministic offline runtime checks even when a local provider key is present, set `PLANNING_PROVIDER=heuristic` and `GENERATION_PROVIDER=heuristic` for the backend process/container.

## Operations and persistence

```powershell
docker compose logs --tail 100 backend frontend migrate
docker compose down
docker compose up -d --wait
```

`down` retains the `postgres_data` and `redis_data` named volumes. Redis uses append-only persistence. Do not use `down -v` unless intentionally deleting all local data. Changing database credentials in `.env` does not change credentials inside an already initialized PostgreSQL volume; alter the role deliberately using the old credentials. Credentials are not present in Compose source, but resolved Compose output and container inspection include environment values: do not publish those outputs.

This is a localhost-bound development stack, not a production deployment. Redis has no authentication and is exposed on loopback only. Authentication, TLS, restricted production database roles, backups, rate limits, reverse-proxy request-size limits and background workers belong to later phases.

## Layout and decisions

```text
backend/app/ingestion/   extractors, registry, normalizer, security, OCR, models, schemas, service
backend/app/planning/    registry, classification, source analysis, providers, engine, validation, models, service, evaluation
backend/app/generation/  knowledge extraction, evidence/citations, providers, engine, validation, models, service, evaluation
backend/app/api/         versioned FastAPI routes (health, ingestion, planning, generation)
backend/migrations/      Alembic revisions (0001 foundation, 0002 ingestion, 0003 planning, 0004 generation)
backend/                 FastAPI, settings, SQLAlchemy, Alembic, locked dependencies
frontend/                Next.js App Router, React, TypeScript, Tailwind, smoke tests
infrastructure/          Non-root application Dockerfiles (backend includes Tesseract OCR)
docs/                    Architecture decisions and Phase 1–4 plans/verification reports
tests/                   Backend foundation and deterministic ingestion/planning/generation test suites
```

See [architecture decisions](docs/architecture.md), [Phase 1 verification](docs/phase-1-verification.md), [Phase 2 verification](docs/phase-2-verification.md), [Phase 3 plan](docs/phase-3-plan.md), [Phase 3 verification](docs/phase-3-verification.md), [Phase 4 plan](docs/phase-4-plan.md), [Phase 4 verification](docs/phase-4-verification.md), and [engineering log](TRACKER.md). Future phases must add new migrations rather than editing existing revisions. Phase 4 stops before Phase 5 retrieval features: no embeddings, pgvector extension/indexes, semantic/hybrid search, reranking, diagram rendering, rich editing, exports or change-impact engine.
