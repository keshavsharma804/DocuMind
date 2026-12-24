# Phase 2 implementation plan — source ingestion and normalization

Date: 2026-12-23 (IST)
Scope owner: DocuMind Phase 2. Phase 1 foundation remains unchanged and operational.

## 1. Goal and hard boundaries

Build a reliable, extensible ingestion pipeline that accepts the Phase 2 source
types, extracts structured content with provenance, persists a canonical
representation, and exposes project-scoped APIs.

Explicitly out of scope: embeddings, vector extension/index, RAG, LLM calls,
generation/planning, diagrams, document editing/export, change-impact analysis,
authentication, Celery/background workers.

## 2. Existing code inspected

- Backend application factory, lifespan, session dependency, JSON logging,
  error envelope, settings, health endpoints.
- Alembic async environment and `0001_foundation` baseline (no domain tables).
- Docker Compose (PostgreSQL 16/pgvector and Redis named volumes), backend
  Dockerfile, Python locks, existing backend tests.
- README, architecture notes, engineering log, Phase 1 verification report.

Existing Phase 1 behavior (health, CORS, error envelope, structured logging,
lifespan cleanup) will be preserved.

## 3. Data model (new Alembic revision `0002_source_ingestion`)

Tables only for ingestion. No existing Phase 1 domain tables exist to reuse.

- `sources`
  - `id` UUID PK (`source_id`), `project_id` UUID indexed, `source_type`,
    `original_filename`, `source_url`, `display_name`,
    `extraction_status` CHECK in pending/processing/completed/partial/failed,
    `extracted_at`, `metadata` JSONB, `extraction_warnings` JSONB,
    `extraction_errors` JSONB, `content_hash`, `size_bytes`,
    `idempotency_key`, `created_at`, `updated_at`.
  - Composite index `(project_id, created_at)`, partial-unique-style
    `UNIQUE(project_id, idempotency_key)` (NULLs allowed).
- `source_blocks`
  - `id` UUID PK (`block_id`) generated deterministically from
    `(source_id, order_index, block_type, content hash)`,
    `source_id` FK -> `sources.id` ON DELETE CASCADE, `block_type`, `content`,
    `order_index`, `heading_path` JSONB, `metadata` JSONB, `provenance` JSONB,
    `created_at`; `UNIQUE(source_id, order_index)`.
- `source_extraction_jobs`
  - `id` UUID PK, `source_id` FK cascade, `status`, `error_code`,
    `error_message` (sanitized), `warnings` JSONB, `duration_ms`, `started_at`,
    `finished_at`, `created_at`.

Project isolation: every API query filters by both `project_id` and
`source_id`; cross-project access returns 404. No authentication exists in
Phase 1/2, so `project_id` is the ownership/isolation key; auth remains a later
phase and is documented as a limitation.

## 4. Backend architecture

```
backend/app/ingestion/
  models.py          SQLAlchemy models
  schemas.py         Pydantic API + normalized block schemas
  normalizer.py      canonical block builder, stable IDs, provenance helpers
  registry.py        content sniffing/detection + extractor registry
  security.py        URL/SSRF validation, safe fetch, upload/zip helpers
  ocr.py             pluggable OCR provider interface
  service.py         create/extract/list/get/content/delete/status logic
  extractors/
    base.py          Extractor protocol, context/result/error types
    pdf.py           PyMuPDF pages, headings, tables, OCR warning path
    docx.py          python-docx headings, paragraphs, lists, tables
    pptx.py          python-pptx slides, tables, notes
    text.py          TXT/Markdown parser (headings, lists, code, tables)
    spreadsheet.py   CSV + XLSX sheets/rows/tables
    transcript.py    SRT, VTT, plain transcripts, YouTube transcript path
    webpage.py       safe HTML fetch + BeautifulSoup structure extraction
    image.py         PNG/JPEG validation + pluggable OCR provider
    archive.py       safe ZIP traversal + recursive supported entry extraction
    technical_files.py  OpenAPI, SQL, JSON, YAML, Dockerfile, Compose
backend/app/api/ingestion.py   project-scoped FastAPI routes
```

Extraction runs inline in the request inside a bounded timeout; the job row
records attempts/status for future worker migration. Temp upload files are
created in a private temp directory and removed in `finally`. No uploaded code,
SQL, Compose, or Dockerfile is executed.

## 5. API surface (under `/api/v1`)

- `POST /projects/{project_id}/sources/upload` multipart file (+ optional
  display name, `Idempotency-Key` header)
- `POST /projects/{project_id}/sources/youtube` JSON URL (+ manual fallback
  errors when transcript unavailable)
- `POST /projects/{project_id}/sources/webpage` JSON URL
- `POST /projects/{project_id}/sources/transcript` JSON content/format
- `GET  /projects/{project_id}/sources` list (pagination)
- `GET  /projects/{project_id}/sources/{source_id}` detail
- `GET  /projects/{project_id}/sources/{source_id}/status` extraction status
- `GET  /projects/{project_id}/sources/{source_id}/content` normalized blocks
- `DELETE /projects/{project_id}/sources/{source_id}` delete cascade

Validation: project UUID, size limits, allowed extensions plus content sniffing
(magic bytes/ZIP structure/text decoding), URL scheme/host/IP/redirect checks,
sanitized error messages, consistent existing error envelope.

## 6. Format coverage and honest limits

- Strong: TXT, Markdown, CSV, XLSX, DOCX, PPTX, SRT, VTT, plain transcripts,
  JSON, YAML, SQL, Dockerfile, Compose, OpenAPI (structural summary), ZIP.
- Practical: PDF text/headings/tables via PyMuPDF; webpage via safe HTML fetch
  + BeautifulSoup; YouTube via `youtube-transcript-api` when available and
  permitted, with explicit fallback error.
- Pluggable/partial: OCR for images and text-empty/scanned PDF pages. Default
  image is checked with magic bytes; OCR succeeds only when an OCR provider
  (pytesseract + tesseract binary) is available. Otherwise source is `partial`
  with warning and image metadata, or PDF page warning.
- Rejected safely: unsupported extensions/formats, malformed magic, encrypted
  PDFs, ZIP traversal/limits, SSRF targets, oversized input, non-HTML URLs.

## 7. Security/reliability measures

- Size limits for uploads, URLs, archives (entries and uncompressed bytes).
- ZIP sanitization: reject `..`, absolute paths, symlinks; bounded extraction.
- URL fetch: http/https only, no credentials, port check, DNS resolution and
  private/loopback/link-local/reserved IP block on every redirect, timeout,
  streaming byte cap, content-type check, no environment proxy trust.
- Timeouts via `asyncio.timeout`/thread offload; bounded retries not added.
- Job/error classification: `invalid_file`, `unsupported_format`, `too_large`,
  `malformed_content`, `extraction_timeout`, `blocked_url`, `network_error`,
  `ocr_unavailable`, `transcript_unavailable`, `internal_error`.
- Structured log fields added for ingestion events (no raw content/secrets).
- Safe cleanup after failure; content treated as untrusted text.

## 8. Testing plan

Dedicated `tests/ingestion/` suite:
- Unit/offline: every format extractor with generated representative fixtures,
  actual content + provenance assertions, headings/tables/lists/code,
  stable block IDs, malformed/unsupported, ZIP traversal/limits, URL/SSRF,
  mocked webpage + mocked YouTube, transcript formats, OpenAPI/SQL, OCR fake
  provider, oversized upload and validation responses that reject before DB.
- Integration (gated by `RUN_INTEGRATION_TESTS=1` and Compose DB): API upload
  flow, list/detail/content/status, delete cascade, multiple sources per
  project, cross-project isolation, idempotency, failed extraction persistence,
  migration schema/constraints, mocked network extraction.
- Existing Phase 1 offline tests and browser/smoke checks must remain green.
- Run ruff check/format, mypy is not configured; build/test.

## 9. Documentation and evaluation

Add:
- `docs/phase-2-verification.md`: format matrix, observed extraction results,
  provenance findings, performance timings, security checks, known limits,
  test commands/results (only observed results, no accuracy claims without
  evidence).
- Update `docs/architecture.md`, `README.md`, `TRACKER.md`.
- Stop after Phase 2; no Phase 3 work.
