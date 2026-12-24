# Phase 2 verification — source ingestion and normalization

Executed on 23 December 2026 (IST) from `D:\DocuMind` on Windows with Docker Desktop/Linux containers, Python 3.12.4 in `.venv`, Docker 29.7.2, Compose v5.5.1, and Python 3.12.16 inside the container images. PostgreSQL 16 (pgvector image) and Redis 7.4 remained on their existing named volumes throughout.

Phase 2 covers ingestion only: document, transcript, webpage, image/OCR, technical-file and ZIP sources are persisted as canonical sources plus ordered structured blocks with provenance. Embeddings, RAG, LLM calls, generation, diagrams, editing, exports, change-impact analysis, authentication and background workers remain out of scope.

## Format coverage and extraction behavior

| Input | Detection / validation | Extracted structure and provenance |
| --- | --- | --- |
| PDF | `.pdf` extension plus `%PDF-` magic in the first 1 KiB; encrypted/corrupt PDFs rejected as `invalid_file` / `malformed_content` | PyMuPDF text and tables per page; headings inferred from font sizes; paragraph `page`, `paragraph_index` (page-local), optional `bbox`, table index and bbox; metadata includes title/author/page count. Empty pages use OCR when available; scanned PDF without OCR fails with `ocr_unavailable`. |
| DOCX | `.docx` extension plus ZIP container containing `[Content_Types].xml` and `word/document.xml` | Headings from Word heading styles, paragraphs, ordered/unordered lists, tables; `heading_path`, paragraph index or list range, table index; title/author metadata. |
| PPTX | `.pptx` extension plus ZIP container containing `[Content_Types].xml` and `ppt/presentation.xml` | Slide title headings, subtitle/body paragraphs, nested list items (level), tables, speaker notes; slide number, shape/table/note provenance; slide count/title metadata. |
| TXT | `.txt` extension; rejects PDF/ZIP/PNG/JPEG magic and NUL-containing binary; UTF-16/UTF-8/CP1252/Latin-1 decoding | Paragraph blocks split on blank lines with `line_start`/`line_end`. |
| Markdown | `.md` / `.markdown` text checks | Heading, paragraph, ordered/unordered list, fenced code (language), pipe table (headers/rows), blockquote; `line_start`/`line_end`; heading paths. |
| CSV | `.csv` text checks; `csv` module parsing | Header row plus row table block; quoted fields handled; row limits truncate with `partial` status and warnings; provenance `row_start`/`row_end`, metadata row/column counts. |
| XLSX | `.xlsx` extension plus ZIP container containing `[Content_Types].xml` and `xl/workbook.xml` | One heading + table per sheet, sheet provenance, row limits; sheet metadata. |
| SRT / VTT / plain transcript | `.srt` / `.vtt` text checks; VTT requires `WEBVTT` header; plain transcript via `format` `auto`/`text`; empty transcript rejected | Cue blocks with cue index, start/end seconds and timestamps; plain text lines/blocks with `line_start` or timestamp; format/cue metadata. |
| YouTube URL | Host allowlist and video-ID validation (watch, youtu.be, shorts, embed, live, nocookie, music) | Language request with API fallback to first available transcript; blocks carry video ID, URL, cue index, start/duration seconds and timestamp; failure returns classified `transcript_unavailable` and suggests manual transcript. |
| Webpage URL | HTTP(S), public host/IP validation (SSRF rules below), redirects revalidated, HTML/XHTML content type | BeautifulSoup structured extraction of headings, paragraphs, lists, tables, code and quotes with heading paths; skips `script`, `style`, navigation, forms, footers, etc.; provenance includes final URL, section and tag; page title/description metadata. |
| Images (PNG/JPEG) | Extension plus PNG/JPEG magic; Pillow verification and decompression-bomb protection | Metadata width/height/format/mode. With OCR: paragraph blocks with image reference, page 1, `ocr: true`, provider name. Without OCR: `partial` status with an image-reference block and warning. |
| Scanned PDF | PDF validation; pages without extractable text trigger OCR | Same OCR block/provenance behavior with PDF page numbers. |
| ZIP archive | `.zip` extension plus ZIP magic; entry count/uncompressed-size/depth limits; traversal, absolute/drive, `.`/`..`, duplicate and symlink entries rejected | Supported entries are recursively extracted (respecting max depth) with archive `path`/`source_type`/size metadata; nested blocks retain inner provenance plus `archive_path` and `archive_filename` in provenance/metadata; unsupported entries skipped with warnings (`partial`). |
| OpenAPI | JSON/YAML parsed safely; object containing `openapi` or `swagger`; JSON/YAML filename or compose-named YAML if OpenAPI-shaped | Title heading, description, server list, operation headings per method/path with operation ID/tags/responses; spec-path provenance. |
| SQL | `.sql` text checks | Code block with statement count and line provenance; `CREATE TABLE` names extracted into metadata; no SQL execution. |
| JSON / YAML | Safe decoding/parsing; JSON parse errors fall back to JSON source (malformed JSON fails at extraction); YAML uses `yaml.safe_load` | Raw text preserved as a code block with language metadata and top-level keys; malformed YAML rejected as `malformed_content`. Config is never executed or interpolated. |
| Dockerfile | Filename (`Dockerfile`, `Dockerfile.*`, `*.dockerfile`, `Containerfile`) and known instructions; text checks | Logical-line grouping (line continuations), instruction count, stage count, code block with line/filename provenance; no build execution. |
| Docker Compose | Compose filename pattern (`compose*.yml`, `docker-compose*.yml`, etc.), YAML safe parse and non-OpenAPI shape | YAML code block plus services table (service, image, ports); service/image metadata; text only, no container operations. |

## Accuracy and provenance findings

- Deterministic fixture assertions verify exact block order, text, heading paths, metadata and provenance for every format in the matrix (PDF, DOCX, PPTX, TXT, Markdown, CSV, XLSX, SRT, VTT, plain transcript, mocked YouTube, mocked webpage, PNG/JPEG, scanned PDF, SQL, OpenAPI JSON/YAML, JSON, YAML, Dockerfile, Compose, ZIP).
- Real OCR spot checks used generated images:
  - Host Tesseract `v5.5.0.20241111` via `.venv`: image OCR returned `DocuMind OCR 2026`.
  - Container `tesseract 5.5.0` (Debian package, leptonica 1.84.1): `docker compose exec backend tesseract --version` succeeds.
  - Scanned PDF with embedded rendered text returned `completed` with one block: content `DocuMind OCR 2026`; provenance `{"format":"pdf","page":1,"ocr":true,"paragraph_index":1}`.
- Stable block IDs are UUID5 values derived from `source_id`, `order_index`, `block_type` and the SHA-256 content digest. Re-normalizing identical source content yields identical IDs; changes to content, order, type or source change the ID. This is verified without a database and used during persistence.
- Normalization trims/collapses whitespace, skips empty blocks, preserves block order, and returns only normalized stored blocks. The stored schema preserves heading paths and JSON provenance rather than flattening documents.
- Archive nested entries keep both inner format provenance and archive location, verified through the API content endpoint with a generated ZIP containing Markdown and CSV files.
- Accuracy evidence is fixture-based contract testing; no large real-world corpus, OCR word-error-rate study, or adversarial PDF corpus measurement was performed.

## Observed performance measurements

Host `.venv`, extraction-only benchmark script kept outside the repository at `C:\Users\91884\AppData\Local\Temp\opencode\documind-phase2\benchmark.py`. One warm-up run then 7 timed runs per deterministic fixture; values are milliseconds. These are local development observations, not guarantees or load tests.

| Case | Median ms | Min ms | Max ms | Blocks | Status |
| --- | ---: | ---: | ---: | ---: | --- |
| PDF, 2 pages | 3.96 | 3.92 | 4.09 | 4 | completed |
| DOCX structured | 12.13 | 11.59 | 19.86 | 8 | completed |
| PPTX, 2 slides | 5.92 | 5.59 | 38.24 | 7 | completed |
| XLSX, 2 sheets | 2.80 | 2.70 | 2.95 | 4 | completed |
| CSV, 1000 rows | 2.83 | 2.79 | 3.65 | 5 | completed |
| Markdown, 50 sections | 0.57 | 0.56 | 0.75 | 151 | completed |
| Mocked webpage, 50 sections | 5.39 | 5.09 | 5.84 | 150 | completed |
| ZIP, 3 entries | 0.24 | 0.22 | 0.26 | 7 | completed |
| PNG with fake OCR provider | 0.03 | 0.03 | 0.06 | 2 | completed |

Single real OCR observations vary with Tesseract startup/cache state: in the final benchmark run, image OCR took 146.73 ms and the first scanned-PDF OCR extraction in that process took 1752.34 ms; earlier runs in this session observed about 201.65 ms for image OCR and 241.97 ms for the scanned-PDF path. Only the final run's numbers are from the same invocation as the table above.

## Migration and database verification

- New migration `backend/migrations/versions/0002_source_ingestion.py` creates `sources`, `source_blocks`, `source_extraction_jobs` with indexes, check constraints and cascading foreign keys. `0001_foundation` is unchanged.
- Running database: `.\.venv\Scripts\alembic.exe -c backend/alembic.ini current` → `0002_source_ingestion (head)`; container `docker compose exec -T backend alembic current` → `0002_source_ingestion (head)`.
- Schema drift: host and container `alembic check` → `No new upgrade operations detected.`
- Isolated temporary-database cycle (outside the project, dropped afterward): upgrade created `sources`, `source_blocks`, `source_extraction_jobs`; downgrade to `base` left only `alembic_version`; re-upgrade recreated all three tables; check constraints remained `ck_source_extraction_jobs_status` and `ck_sources_extraction_status`.
- Existing Docker named volumes were preserved; no `docker compose down -v` was run. Container `migrate` exited 0 and `backend` is healthy.
- `tests/test_integration.py` now expects revision `0002_source_ingestion`, the three ingestion tables, expected indexes/constraints, PostgreSQL 16, and pgvector still available but not enabled.

## API and isolation verification

- Endpoints under `/api/v1/projects/{project_id}/sources`: `POST /upload`, `POST /youtube`, `POST /webpage`, `POST /transcript`, `GET ""` (limit/offset), `GET /{source_id}`, `GET /{source_id}/status`, `GET /{source_id}/content`, `DELETE /{source_id}`.
- Live integration tests against Docker services verified:
  - Upload lifecycle: create returns 201 with `completed` status, hash, size and blocks; duplicate `Idempotency-Key` within the same project replays 200 with the same source ID; the same key in another project creates a separate source.
  - Project isolation: cross-project detail/content/status/delete requests all return 404.
  - Delete returns 204, removes the source, blocks and extraction job rows via cascade, and later requests return 404.
  - Multi-source project with CSV, Markdown, OCR image (injected fake OCR provider), ZIP archive and SRT transcript; archive blocks retain archive provenance; image/transcript blocks preserve OCR/cue provenance.
  - Extraction failure persists a `failed` source plus failed job with classified `malformed_content` error and empty content blocks.
  - Mocked webpage extraction and mocked YouTube success/failure; failed YouTube returns 201 with `failed` source and `transcript_unavailable`, and manual transcript upload succeeds.
- Pre-DB validation returns 413 for oversize uploads, 415 for unsupported types, 422 for invalid content/URLs/transcripts/keys, and no database rows are written for those failures. Extraction-time failures return 201 with `failed` status and an error record.

## Security and robustness verification

- Upload handling spools at most `INGESTION_MAX_UPLOAD_BYTES` (default 25 MiB) into a private temporary directory and cleans up even on rejection; temporary-directory tests confirmed no leftovers after empty/oversized rejection.
- Content sniffing uses magic bytes/container structure, does not trust filenames or MIME types alone, and rejects wrong-magic or malformed PDF/ZIP/office/image inputs as well as binary content disguised as text.
- ZIP protections tested: `../`, nested traversal, absolute paths, Windows drive paths, `.`/`..` segments, duplicate names, symlink entries, entry-count limit, uncompressed-size limit, per-entry size limit and nesting depth limit; no extraction to the filesystem occurs.
- SSRF protections tested: URL syntax limits, no credentials, ports restricted to 80/443, localhost/`.local`/`.internal`/etc., IPv4/IPv6 private, loopback, link-local, reserved, unspecified and metadata-style addresses rejected, DNS results checked for all addresses, literal public IP skips DNS, redirects revalidated on every hop, redirect loops/HTTP errors/timeouts/content-type/size cap/connection failures mapped to classified errors.
- No uploaded code or configuration is executed: SQL is parsed as text only, Dockerfile/Compose/YAML/JSON are read/parsed with safe loaders, and no build/run action is invoked.
- Structured JSON logging includes request/source/project/job fields and error codes while omitting request bodies, query strings and raw exception messages (existing foundation test remains passing).
- CORS preflight allows ingestion methods and `Idempotency-Key`; error responses include request ID and security headers.

## Test and lint results

| Check | Command | Observed result |
| --- | --- | --- |
| Python lint | `.\.venv\Scripts\python.exe -m ruff check backend tests` | All checks passed |
| Python format | `.\.venv\Scripts\python.exe -m ruff format --check backend tests` | 43 files already formatted |
| Offline suite | `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests -q` | 101 passed, 7 skipped (gated integration), 1 non-failing Starlette `httpx2` deprecation warning, 5.41 s final run (earlier 2.60 s) |
| Live integration suite | `$env:RUN_INTEGRATION_TESTS='1'` then the same pytest command | 108 passed, 1 warning, 4.70 s |
| Container test profile | `docker compose --profile test run --rm -T tests` | Exit 0; 108 passed, 1 warning, 5.26 s final run on Linux (earlier 3.53 s) |
| Container stack | `docker compose ps -a` | postgres/redis/backend/frontend healthy; migrate exited 0 |
| Container Tesseract | `docker compose exec -T backend tesseract --version` | `tesseract 5.5.0`, leptonica 1.84.1 |
| Health | `GET http://127.0.0.1:8000/api/v1/health/live` and `/ready` | `{"status":"ok"}` and `{"status":"ok","checks":{"postgres":"ok","redis":"ok"}}` |
| Whitespace | `git diff --check` | Exit 0 (repo currently untracked; no whitespace errors reported) |

Test files added: `tests/ingestion/conftest.py`, `tests/ingestion/test_documents.py`, `tests/ingestion/test_transcripts_web.py`, `tests/ingestion/test_technical_archive.py`, `tests/ingestion/test_security_normalization.py`, `tests/ingestion/test_api_validation.py`, `tests/ingestion/test_api_integration.py`; `tests/test_integration.py` updated for Phase 2 schema.

## Issues found and corrected during implementation

- PDF paragraph indexes were initially global across pages; reset per page so page-local `paragraph_index` is stable and matches provenance expectations.
- PPTX subtitle placeholders were treated as bullet lists; bullet detection now distinguishes body/object placeholders from titles/subtitles.
- Migration check constraints initially double-prefixed due to SQLAlchemy naming conventions; migration names now produce `ck_sources_extraction_status` and `ck_source_extraction_jobs_status`, and the running DB constraint names were renamed in place without recreating tables or dropping data.
- Webpage fetch used the extractor's default timeout; `ingestion_url_timeout_seconds` is now passed from settings into the fetch limits.
- Test harness fixes: markdown fence line expectation corrected to actual source lines, OpenAPI operation order assertion aligned to sorted path order, HTTP mock factory fixed to avoid keyword-after-star-args lint error, nonexistent-URL mock corrected, and API error mapping simplified while preserving 413/415/422 behavior.

## Limitations and notes

- Extraction runs inline inside the request using `asyncio.to_thread` with `INGESTION_EXTRACTION_TIMEOUT_SECONDS` (default 30 s). A timeout marks the source/job failed, but Python cannot forcibly stop the worker thread; there is no Celery/worker queue or retry API yet.
- No authentication or authorization exists: `project_id` is trivially caller-supplied. Project isolation is enforced by query filtering, not by verified identity. This is intentional for Phase 2 and must be addressed before multi-user exposure.
- SSRF validation checks DNS before the request, but a hostile DNS server could change the answer between validation and connection (DNS rebinding TOCTOU); the synchronous `httpx` client does not pin the validated IP. No proxy support or allowlist is implemented.
- Multipart upload parsing occurs in FastAPI/Starlette before the application-level streaming cap; request-size limiting at a reverse proxy is not configured in this local development stack.
- OCR defaults to host/container Tesseract via `pytesseract` when available; tests fully isolate OCR with injected providers. OCR language packs are limited to the image default (`eng`), and no OCR accuracy tuning or layout model is included.
- The host `.venv` has Tesseract installed at `C:\Program Files\Tesseract-OCR`; host OCR is not required for offline/container tests. Container builds install `tesseract-ocr` and add image size/build time.
- ZIP extraction operates in memory from member bytes; deeply nested or decompression-bomb archives are bounded by configured entry/size/depth limits and container inspection, but no separate streaming decompression job exists.
- Docker images remain tag-based (no digest pinning); application dependencies are locked. No load, soak, fuzz, browser/accessibility, backup/restore, or production deployment testing was performed for Phase 2.
- One non-failing Starlette TestClient warning recommending `httpx2` remains. The existing frontend was not functionally changed or re-verified in this phase.

Phase 2 stops here. No Phase 3 work (embeddings, vector extension, retrieval/RAG, generation, workers) has been started.
