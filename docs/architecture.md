# Architecture decisions

## Phase 7 Milestones A–D — Auth, Celery/Redis jobs, Beat reconciliation, editing, exports & light-mode UI (current)

- **Auth & ownership (`backend/app/auth/`, migration `0007_phase_7_productization`)**: Argon2id hashing (`argon2-cffi`), SHA-256-hashed opaque cookie sessions (`HttpOnly`, `SameSite=Lax`, `Secure` in production), double-submit CSRF + Origin validation, session rotation on login/register, Redis rate limiting, security headers, and `require_project_owner` across every project-scoped route. Legacy pre-Phase-7 `project_id` rows are preserved with `owner_id=NULL, is_legacy=TRUE` and never exposed to new users.
- **Background jobs & scheduler (`backend/app/jobs/`, `worker` & `beat` Compose services)**: `celery[redis]` with 4 queues (`default`, `indexing`, `generation`, `intelligence`), `task_acks_late=True`, `task_reject_on_worker_lost=True`, PostgreSQL-authoritative `background_jobs` state, `SELECT ... FOR UPDATE SKIP LOCKED` atomic claim, idempotency keys, exponential backoff + jitter, manual (`POST /api/v1/projects/{project_id}/jobs/reconcile`) and automatic Celery Beat (`JOB_RECONCILE_INTERVAL_SECONDS=60`) stale-job reconciliation, explicit `provider_used`/`model_used`/`fallback_used` metadata, and result persistence before marking `completed`/`100%`. Live Gemini default model updated to `gemini-3.5-flash-lite` (replacing retired `gemini-2.5-flash`).
- **Section-level editing & exports (`backend/app/documents/`, `backend/app/exports/`, `backend/app/api/documents.py`)**: Reuses `generated_documents`, `document_generations`, and `section_version_history` (no new migration). Optimistic concurrency (`expected_version` -> `409`), immutable version creation, `content_origin="user_edited"` preservation across subsequent AI generation, strict HTML-free Tiptap JSON codec (`richtext.py`) preserving bold/italic/inline code/lists/code blocks/headings/blockquotes/empty paragraphs inside additive `CanonicalDocument 1.0` metadata + canonical blocks, Markdown/`python-docx`/ReportLab+DejaVuSans PDF exports rendering inline runs, controlled `exports_data` volume (`/app/data/exports`) with SHA-256 sidecars & TTL cleanup, Celery `export_document` job support, and minimal Tiptap section editor (`/documents/[id]`).

## Phase 6 document intelligence, consistency and change-impact architecture

Phase 6 adds `backend/app/intelligence/` inside the FastAPI modular monolith and migration `0006_document_intelligence` (`knowledge_entities`, `knowledge_relationships`, `consistency_findings`, `source_changes`, `impact_reports`, `document_update_proposals`, `section_version_history`). Phases 1–5 and `CanonicalDocument` `schema_version="1.0"` remain intact.

- **Relational knowledge graph (`graph.py`)**: Stable UUID5 entity/relationship IDs, explicit relationship origins (`declared`, `source_extracted`, `ai_inferred`, `unresolved`), bounded cycle-safe BFS traversal with strict `project_id` isolation and uncertain-edge classification (`potential`).
- **Traceability (`traceability.py`)**: Links requirements to architecture components, APIs, DB entities, tests, and sections while keeping documentation coverage distinct from implementation status.
- **Consistency (`consistency.py`)**: Deterministic checks for explicit contradictions, API method conflicts, missing SQL columns, conflicting timeout/auth constraints, stale superseded references, unsupported claims (no fabricated citations), and missing design coverage.
- **Changes, impact & selective updates (`changes.py`, `proposals.py`, `service.py`)**: Block-level diffing separating formatting-only (`meaningful=False`) from real changes; section-level update proposals backed by Phase 5 hybrid retrieval; explicit approve/reject workflow creating new immutable `generated_documents` versions, guarding `user_edited` sections (`409 manual_edit_protected`), supporting version comparison (`/documents/compare`), and safe non-destructive rollback.
- **Frontend (`/intelligence`)**: Minimal Next.js workspace with same-origin proxy (`/api/intelligence/[...path]`) for evaluation, traceability, findings, impact reports, and proposal approval/rejection.

## Phase 5 hybrid retrieval and RAG architecture

Phase 5 adds `backend/app/retrieval/` inside the FastAPI modular monolith and enables PostgreSQL `pgvector` via migration `0005_hybrid_retrieval`. Phase 1–4 APIs, migrations (`0001`–`0004`), provenance, and `CanonicalDocument` `schema_version="1.0"` are preserved unchanged. Verification evidence and measured metrics are in `docs/phase-5-verification.md`.

- **Chunking (`chunking.py`, `tokenizer.py`)**: Deterministic parent-child chunking with UUID5 chunk IDs over `(project_id, source_id, level, order_index, content_hash, config_hash)`. Preserves technical structures (`code`, `sql`, `table`, `api_spec`), `source_block_ids`, `heading_path`, page/timestamp ranges, and overlap deduplication. Uses `tiktoken` when installed, otherwise explicitly labels `heuristic_word_estimate`.
- **Embeddings (`embeddings.py`)**: `EmbeddingProvider` ABC with `GeminiEmbeddingProvider` (`v1beta` `embedContent`/`batchEmbedContents`, `outputDimensionality`, L2 normalization, retries/timeouts) and `DeterministicHashEmbeddingProvider` (offline/test fallback). **Groq is intentionally excluded** because it has no native embeddings endpoint.
- **Database (`0005_hybrid_retrieval`, `models.py`)**: Enables `CREATE EXTENSION IF NOT EXISTS vector`; adds `retrieval_configs`, `document_chunks` (with `parent_chunk_id`, GIN `search_vector` index, project/source/chunk-type/source-type indexes), `chunk_embeddings` (unparameterized `vector` column with unique `(chunk_id, provider, model, dimensions)` to prevent duplicates and support multiple models), and `source_indexing_jobs`.
- **Hybrid retrieval (`lexical.py`, `search.py`, `reranker.py`, `service.py`)**: Dense cosine similarity (`<=>`), sparse PostgreSQL `ts_rank_cd` using the `simple` dictionary plus technical-identifier preservation (`POST /api/v1/projects`, `user_id`, `PostgreSQL`, `JWT`), Reciprocal Rank Fusion (`rrf_k=60`), metadata pre-filtering with strict `project_id` isolation, replaceable `RerankerProvider` with safe fallback preserving hybrid ranking, and bounded corrective retrieval with explicit `insufficient_evidence` status.
- **Phase 4 integration**: `GenerationStartRequest.retrieval_mode` (`auto` default, or `lexical`/`dense`/`sparse`/`hybrid`/`hybrid_rerank`/`hybrid_corrective`) runs per-section retrieval when sources are indexed, preserves plan-referenced blocks, falls back cleanly to lexical when unindexed or on error in `auto` mode, and records the retrieval summary in `GenerationReport.retrieval` and `CanonicalDocument.generation_metadata.retrieval`.

## Phase 4 knowledge extraction and document generation architecture

Phase 4 adds `backend/app/generation/` inside the existing FastAPI modular monolith. It converts an approved Phase 3 plan and its selected project-scoped Phase 2 source blocks into a complete canonical structured document, with persisted knowledge extraction, evidence references, citations, validation, generation reports and document versions. Phase 1 health/errors/logging, Phase 2 ingestion and Phase 3 planning behavior remain operational. Verification evidence and observed limits are in `docs/phase-4-verification.md`.

### Data flow and orchestration

1. `POST /api/v1/projects/{project_id}/plans/{plan_id}/generations` loads the plan filtered by project ID and requires status `approved`. Invalid plans return 409/422; selected source IDs are validated within the same project (a deleted/missing source returns 409 `selected_source_missing`).
2. A `document_generations` row is persisted and the pure async `engine.run_generation` orchestrator runs inline within the request. The engine has no database dependency; `service.py` injects progress, knowledge and section persistence callbacks plus a cooperative cancellation check so a future worker can reuse the same workflow.
3. Ordered source blocks are packed into bounded batches by `GENERATION_MAX_KNOWLEDGE_BATCHES`, `GENERATION_MAX_BLOCKS_PER_BATCH` and `GENERATION_MAX_BATCH_CHARS`, preserving source/block IDs, heading paths and truncation metadata. The configured provider extracts structured knowledge per batch. Results are validated against the evidence index, deduplicated with stable IDs, merged with Phase 3 plan facts/assumptions/missing info/conflicts, and conflicts are preserved as unresolved.
4. Knowledge items and batch summaries are persisted to `knowledge_extractions` and committed immediately. An in-memory evidence index maps `(source_id, block_id)` to evidence references/citations and locators; lexical ranking selects up to `GENERATION_MAX_SECTION_ITEMS` items and `GENERATION_MAX_SECTION_CONTEXT_CHARS` context characters per section.
5. Sections are processed in plan order. For each section the engine builds a bounded payload from the effective options (audience, detail level, tone, language, document type, citation/grounding/explanation policy), generates a draft, validates it, and retries within `GENERATION_SECTION_MAX_ATTEMPTS` with validation feedback when attempts are retryable or validation failed. Each section outcome is persisted/committed immediately to `generated_sections`; completed sections survive a later failure.
6. The canonical `CanonicalDocument` JSON, validation summary and report are assembled and persisted to `generated_documents` with the next per-plan version number; the job is finalized as `completed`, `partial`, `failed` or `cancelled`. The response includes progress, effective options, provider/model, usage, report, errors and document ID/version.

### Knowledge extraction and evidence model

- **Items.** `KnowledgeItem` has a stable `ki_` + SHA-256-prefix ID over item type, claim type and normalized content, one of 16 item types (fact, requirement, technical concept, definition, entity, component, relationship, API endpoint, database entity, constraint, decision, assumption, risk, example, code snippet, formula), claim type (`source_fact`, `user_provided_fact`, `ai_explanation`, `inference`, `assumption`, `unsupported_or_unresolved`), verification status (`verified`, `unverified`, `conflicting`, `unsupported`, `assumed`), confidence, source/block IDs, evidence references and metadata.
- **Evidence.** `EvidenceReference` records `source_id`, `block_id`, optional locator and a bounded excerpt (up to 600 characters). `Citation` records a `cite_` ID (SHA-256 prefix over source and block IDs), source/block IDs, label, locator and excerpt (up to 500 characters). Citations are deduplicated and validated against loaded source blocks; unknown or cross-project references are rejected.
- **Conflicts and provenance.** Contradictory statements are represented as unresolved `KnowledgeConflict` records with type (`numeric`, `opposite_state`, `technology`, `provider`), statements with source/block IDs, and affected sections. Phase 3 user facts, assumptions, missing information and conflicts are carried into knowledge/document preservation fields. Assumptions, inferences, explanations and unresolved items are never silently promoted to verified source facts.
- **Lexical only.** Extraction, dedupe, conflict detection, section assignment and ranking are deterministic/lexical and pattern-based. No embeddings, vector extension/index, semantic retrieval, hybrid search or reranking exist in Phase 4.

### Canonical document schema

`schemas.py` defines strict Pydantic v2 models with `extra="forbid"` and versioned `CanonicalDocument` (`schema_version: "1.0"`):

- `metadata` (document/generation/plan/project IDs, version, schema version, document/task type, title, audience, detail level, tone, language, output format, citation/grounding/explanation flags, selected source IDs, generated timestamp).
- `document_type`, `title`, `executive_summary`, ordered `sections` with stable plan `section_id`, title, section type, blocks, nested `subsections`, evidence references, citations, status (`pending|generated|validated|failed|skipped`), validation and generation metadata.
- Typed content blocks: paragraph, heading, bullet list, numbered list, table, code block, quote, formula, callout (note/warning/assumption/unresolved/conflict/explanation), citation reference and diagram placeholder. Diagram placeholders are not rendered diagrams.
- `citations`, `assumptions`, `missing_information`, `unresolved_items`, `conflicts`, `validation` (valid/structural/schema flags, errors/warnings, coverage/support/citation/unsupported/coverage/duplicate metrics, preserved conflicts, section counts) and `generation_metadata` (provider, model, duration, usage, calls, batch/knowledge/section counts, failed/retried sections, options, stage timings).

### Validation, providers and failure handling

- `validation.py` validates knowledge evidence/block integrity and unsupported claims, then section schema, valid evidence/citations, source grounding, citation requirement, explanation policy, labeled assumptions/unresolved items, required content and duplicates. It also computes document-level coverage/support/citation/unsupported/duplicate metrics. Validation issues are classified errors/warnings; duplicate content detection has a minimum length guard.
- `providers.py` defines `GenerationProvider` with `HeuristicGenerationProvider` (`heuristic` / `deterministic-v2`, deterministic, estimated character-based tokens, zero cost) and shared `HTTPStructuredProvider` for Gemini and Groq with validated JSON output, configurable model/base URL, timeout, bounded retries/backoff, token limits and optional pricing-based cost. `GENERATION_PROVIDER=auto` selects Gemini if `GEMINI_API_KEY` is set, else Groq if `GROQ_API_KEY` is set, else heuristic.
- Provider failures are classified (`provider_timeout` 504, `rate_limited` 503, `token_limit` 422, `schema_validation_error` 502, `provider_not_configured`/unavailable 503, bad request 422) and surfaced as structured errors. Bounded retries cover retryable failures; batch failures are recorded per batch and partial knowledge can continue; failed sections are recorded without aborting remaining sections, and successful sections are preserved. All retries, attempts, tokens/cost, batches, items and character context are bounded by settings.
- Configuration is environment-driven (`GENERATION_PROVIDER`, `GENERATION_MODEL`, `GENERATION_MAX_TOKENS`, `GENERATION_TIMEOUT_SECONDS`, `GENERATION_MAX_RETRIES`, `GENERATION_RETRY_BACKOFF_SECONDS`, batch/item/section/context/attempt limits, total-token/cost caps and optional provider pricing). Logs record IDs, stage/status, provider/model, counts and error codes without source content, prompts, responses or secrets.

### Data model, migration and APIs

Migration `0004_document_generation` revises `0003_document_planning`; earlier migrations are unchanged:

- `document_generations`: UUID PK, project/plan IDs (plan FK cascade), status/stage check constraints, provider/model, JSONB options/progress/usage/report/errors, cancel flag, error code/message, document ID/version, timestamps and indexes.
- `knowledge_extractions`: UUID PK, unique generation FK cascade, project/plan IDs, status check, provider/model, JSONB items/conflicts/batches/summary/errors/usage, `duration_ms` check and indexes.
- `generated_sections`: UUID PK, generation FK cascade, project ID, unique `(generation_id, section_id)`, order check, title/section type/status, JSONB blocks/evidence/citations/validation/metadata, error fields, timestamps and indexes.
- `generated_documents`: UUID PK, project/plan/generation IDs, unique generation FK, positive version unique per plan, status/schema version/title/document type, JSONB canonical content/validation/metadata, provider/model and indexes.

Routes under `/api/v1` (all project-isolated): `POST /projects/{project_id}/plans/{plan_id}/generations`; `GET /projects/{project_id}/generations` and `/{generation_id}`; `GET .../sections`, `.../sections/{section_id}`, `.../knowledge`, `.../errors`; `POST .../cancel`; `GET /projects/{project_id}/documents` (optional `plan_id`, `limit`, `offset`) and `/documents/{document_id}`. Cross-project or unknown resources return 404; state/validation errors use classified codes (`plan_not_approved`, `plan_validation_failed`, `selected_source_missing`, `generation_already_finished`, `generation_not_found`, `section_not_found`, `document_not_found`). There is no authentication; `project_id` is caller-supplied query filtering only.

### Evaluation and Phase 5 boundary

`evaluation.py` provides an offline deterministic ten-scenario suite with rule-based metrics and a direct raw-line-copy baseline; it uses only the heuristic provider over in-memory fixtures. Results and explicit limitations (including 0/10 human-reviewed checklists, heuristic-only scope, zero cost heuristic-only, local latency and non-equivalent baseline) are recorded in `docs/phase-4-verification.md`; evaluation outputs were not altered to improve scores.

Phase 4 stops at generation, validation, canonical document persistence and versioning. **Phase 5 boundary:** no RAG, embeddings, pgvector extension/tables/vector store, semantic/hybrid search, reranking, change-impact engine, Mermaid/diagram rendering, rich-text editor, PDF/DOCX exports, authentication, background worker deployment or production hardening is implemented. Future phases must add new migrations rather than editing `0001`–`0004`.

## Phase 3 planning architecture

Phase 3 adds a modular planning package at `backend/app/planning/` inside the existing FastAPI monolith. It turns a natural-language request plus optional project-scoped Phase 2 source blocks into a validated, editable document plan. No new runtime dependency, worker, vector store or embedding pipeline was added; Phase 1 health/error/logging behavior and Phase 2 ingestion behavior remain unchanged.

### Request understanding and registry

- `registry.py` owns an extensible registry of ten document types (Product Requirements Document, Software Architecture Document, Technical Design Document, API Documentation, Database Design Document, Implementation Plan, Test Plan, Technical Research Report, Troubleshooting Guide and Deployment Runbook). Each `DocumentTypeSpec` defines identifier, display name, description, intended audience, ordered required/optional sections, required content, expected content types, validation requirements and suggested diagram templates. Registration validates unique section IDs and diagram targets.
- `classify.py` deterministically resolves one of eight task types (`generate_from_prompt`, `generate_from_sources`, `transform_source`, `summarize_source`, `combine_sources`, `technical_documentation`, `research_report`, `create_structured_deliverables`), document type and diagram requests from explicit overrides plus request wording. Multiple matching document types without an explicit choice set `needs_clarification` with questions; unsupported requests raise a classified 422 `unsupported_request`. Nested keyword matches do not create false ambiguity.
- `schemas.py` defines Pydantic v2 request/config/plan models with `extra="forbid"` on requests. Plans capture plan/project IDs, task/document type, title, executive summary, target audience, detail level, effective configuration, ordered sections with stable IDs, expected output format, diagram suggestions, missing information, assumptions, validation rules, classification notes, clarification questions, separate user-supplied versus source-supported provenance, and source-analysis summaries.

### Bounded source understanding

`sources.py` operates on bounded in-memory source snapshots loaded through the existing ingestion models. It performs deterministic metadata/type ranking and lexical relevance selection over Phase 2 blocks, preserving source IDs, block IDs, heading paths, block types and excerpts. Excerpts are bounded by source count, per-source block count, per-block characters and total context characters, and allocated round-robin with fair-share remaining budget across sources. Explicit `source_ids` are validated within the caller's project; missing or cross-project sources return 404 `source_not_found`. There are no embeddings, vector indexes, hybrid retrieval or reranking.

Lexical/pattern conflict detection covers numeric/unit statements (such as timeouts, retention and limits), opposite-state statements and technology choices, producing source/block references and avoiding duplicates for specific authentication phrases. Missing-information items are categorized as source, configuration, document content, conflict or research; essential missing source material is blocking with a clarification question. The analysis summary records source types, selected sources, conflicts, context characters used, truncation and excluded source IDs.

### Planning engine, validation and diagrams

`engine.py` orchestrates classification, source analysis, a deterministic section/diagram/missing-info baseline, provider refinement and merge. It builds a bounded structured payload, restores registry-required sections after provider output, filters unknown source references, recomputes document-type missing-info checks when a provider changes the document type, and returns a Pydantic `DocumentPlanContent`. `validation.py` checks registered document type, unique stable section IDs, required section coverage, diagram section targets, source-reference validity against selected blocks, source grounding, source-oriented task requirements and conflict/missing-info/external-research warnings. Errors block approval; warnings do not.

Diagram planning is suggestion-only: architecture, flowchart, sequence, ER, class, data flow and deployment diagrams can be `user_requested` or `auto_suggested`, with title, target section, concepts, rationale and required source references. No Mermaid rendering or diagram generation is implemented.

### Providers and configuration

`providers.py` defines a model-independent `PlanningProvider` interface and structured output schema. `HeuristicProvider` (`heuristic` / `deterministic-v1`) is deterministic and credential-free. `GeminiPlanningProvider` and `GroqPlanningProvider` share an `httpx` structured HTTP implementation with JSON output, configurable model/base URL, timeout, bounded retries/backoff and output token limits. `PLANNING_PROVIDER=auto` selects Gemini when `GEMINI_API_KEY` is set, else Groq when `GROQ_API_KEY` is set, else heuristic. Provider errors are classified as timeout (504), rate limit (503), token limit (422), invalid/schema response (502), unavailable/not configured (503) or bad request (422). External research defaults to disabled and is never executed in Phase 3; enabling the flag records it and raises a validation warning plus a missing-information item.

Planning settings are environment-driven with defaults: `PLANNING_PROVIDER`, `GEMINI_*`, `GROQ_*`, `PLANNING_MAX_SOURCES`, `PLANNING_MAX_BLOCKS_PER_SOURCE`, `PLANNING_MAX_BLOCK_CHARS`, `PLANNING_MAX_CONTEXT_CHARS`, `PLANNING_MAX_TOKENS`, `PLANNING_TIMEOUT_SECONDS`, `PLANNING_MAX_RETRIES` and `PLANNING_RETRY_BACKOFF_SECONDS`. Logs add plan/project/task/document/status/revision/provider fields without request bodies, prompt payloads or credentials.

### Data model and migrations

Migration `0003_document_planning` revises `0002_source_ingestion`; prior migrations remain unchanged:

- `document_plans`: UUID PK, indexed `project_id`, project/update composite index, `task_type`, `document_type`, `title`, status (`draft|needs_clarification|approved`), positive `current_revision`, JSONB `content`, provider/model, timestamps.
- `document_plan_revisions`: UUID PK, cascading FK to `document_plans`, `project_id`, unique `(plan_id, revision_number)`, positive revision number, action (`created|config_updated|sections_updated|approved`), JSONB `snapshot`, provider/model and timestamp, with plan/project indexes.

Plans snapshot the selected source excerpts and IDs needed for audit and validation. There is no plan-delete/retention endpoint yet, and source deletion does not rewrite existing plan snapshots.

### API and isolation

Routes live under `/api/v1`:

- `GET /document-types` and `GET /document-types/{document_type}` expose the registry and task types.
- `POST /projects/{project_id}/plans` submits a planning request (201).
- `GET /projects/{project_id}/plans` and `GET /projects/{project_id}/plans/{plan_id}` list/retrieve plans.
- `PATCH /projects/{project_id}/plans/{plan_id}/config` and `PATCH .../sections` update configuration/sections and append revisions.
- `POST /projects/{project_id}/plans/{plan_id}/approve` validates and approves; validation errors return 422 and an already-approved plan returns 409.
- `GET .../validation` and `GET .../revisions` expose validation results and persisted snapshots.

Every query filters by the caller-supplied `project_id` and plan ID; cross-project or unknown plans return 404. Approved plans reject further config/section edits with 409. There is no authentication yet, so `project_id` isolation is query-filtering only, not verified identity. CORS was extended to permit `PATCH`. The planning evaluation suite and gated live API tests are documented in `docs/phase-3-verification.md`; the frontend is unchanged and not yet wired to planning APIs.

### Phase 3 scope boundaries

No document generation, RAG, embeddings, vector/hybrid search, reranking, Mermaid rendering, diagram generation, rich-text editor, PDF/DOCX export, change-impact analysis, authentication or background workers are included in Phase 3. Phase 4 generation starts from approved plans and is documented in the current section above.

## Phase 2 ingestion architecture

Phase 2 adds a modular ingestion pipeline inside the existing FastAPI monolith. There is no separate worker service yet; `POST` ingestion endpoints persist a source and extraction job, run the extractor in a thread with a timeout, then persist normalized blocks and classified status/errors. Phase 1 health, logging, CORS, error envelope and migration gate behavior remain in place.

### Data model and provenance

Migration `0002_source_ingestion` adds three project-scoped tables; `0001_foundation` is unchanged:

- `sources`: UUID id, `project_id`, `source_type`, optional `original_filename`/`source_url`, `display_name`, extraction status (`pending|processing|completed|partial|failed`), metadata/warnings/errors JSONB, content hash, size, optional `idempotency_key` unique per project, timestamps.
- `source_blocks`: UUID id (`block_id` in API responses), source FK with `ON DELETE CASCADE`, `block_type`, canonical content, `order_index` unique per source, `heading_path` JSONB, block metadata JSONB, provenance JSONB, timestamp.
- `source_extraction_jobs`: UUID id, source FK with cascade, status, classified error code/message, warnings, duration and timestamps.

Blocks are not flattened: supported formats emit headings, paragraphs, lists, tables, code, quotes, notes, transcripts or image references with heading paths, metadata and format-specific provenance (pages, slides, sheets, line/paragraph/cue ranges, archive paths, URLs, OCR flags). Block IDs are deterministic UUID5 values over `source_id`, `order_index`, `block_type` and a SHA-256 content digest, so identical source content normalizes to stable IDs. Source type detection is content-first (magic bytes/container structure plus extension checks) and rejects disguised or malformed inputs.

Source types and extractors are registered in `app.ingestion.registry`: PDF (including OCR for scanned pages), DOCX, PPTX, TXT, Markdown, CSV, XLSX, SRT, VTT, plain transcripts, images (OCR or partial image reference), ZIP archives (safe recursive extraction), OpenAPI JSON/YAML, SQL, JSON, YAML, Dockerfile, Docker Compose, webpages and YouTube transcripts. OCR is behind `app.ingestion.ocr` with `PyTesseractProvider` as the default and an injectable test override.

### API and idempotency

Project-scoped routes live under `/api/v1/projects/{project_id}/sources`:

- Create: `POST /upload` (multipart file + optional display name), `POST /youtube`, `POST /webpage`, `POST /transcript`.
- Read: `GET ""` (limit/offset list with total), `GET /{source_id}`, `GET /{source_id}/status`, `GET /{source_id}/content`.
- Delete: `DELETE /{source_id}` returns 204 and cascades blocks/jobs.

All create endpoints accept an optional `Idempotency-Key`; replay within a project returns 200 with the existing source, while a unique constraint handles concurrent inserts. Every query filters by `project_id` so cross-project source access returns 404. Validation failures before persistence map to 4xx (413 oversize, 415 unsupported, 422 invalid/malformed); extraction-time failures persist the source as `failed` with a failed job and classified error, returning 201 so status/content endpoints can report it. There is no authentication in this phase; project IDs are not identity-verified.

### Security and limits

Uploads stream into a private temporary directory with cleanup and a configurable size cap (default 25 MiB). Archive extraction validates paths, rejects symlink entries, traversal, absolute/drive paths and duplicate/nested-unsafe entries, and enforces entry count, uncompressed size and depth limits. Extractors parse documents/configs without executing uploaded code or container commands; YAML uses safe loading and malformed content is rejected.

Webpage and YouTube URLs use a dedicated validator and fetch path: only HTTP(S), allowed ports 80/443, no credentials, blocklists for localhost/private/loopback/link-local/reserved/metadata addresses, DNS resolution checked for all addresses, redirects revalidated per hop, redirect/size timeouts and caps, content-type allowlist, and disabled environment proxy trust. DNS is rechecked before each request but the validated address is not pinned for the connection (documented DNS-rebinding TOCTOU limitation).

Limits and timeouts are settings-driven (`INGESTION_MAX_UPLOAD_BYTES`, `INGESTION_MAX_URL_BYTES`, archive limits, spreadsheet row cap, URL redirects, text/transcript character caps, extraction timeout, URL timeout). Structured JSON logs record request/source/job identifiers, source type, status, block count and error code without request bodies, query strings, credentials or raw exceptions. Error classes (`invalid_file`, `unsupported_format`, `too_large`, `invalid_url`, `blocked_url`, `malformed_content`, `network_error`, `extraction_timeout`, `ocr_unavailable`, `transcript_unavailable`, etc.) are persisted and mapped to safe API messages.

### Phase 2 scope boundaries

No embeddings, vector extension, retrieval/RAG, LLM provider calls, generation, diagrams, editor, exports, change-impact analysis, authentication, Celery workers or production hardening are included. Phase 2 verification evidence and measured limitations are in `docs/phase-2-verification.md`.

## Phase 1 architecture decisions

## Scope and isolation

DocuMind now lives at `D:\DocuMind` as a standalone Git repository, relocated from the originally empty subdirectory in Acemate. No Acemate application code, desktop windows, shortcuts, saved data or secrets are reused. A separate Compose project named `documind` owns its containers and named volumes; relocation preserves that project name and its data. Phase 1 introduces no document tables, processing pipelines, authentication, uploads, AI requests, embeddings or vector indexes.

## Modular monolith

One FastAPI application is organized into configuration/observability, shared database infrastructure and versioned API modules. Async SQLAlchemy 2.x with asyncpg provides bounded connection pooling, pre-ping, connect and command timeouts. Request-scoped sessions close and roll back uncommitted transactions; future business modules must commit explicitly. Engines and Redis clients are owned by application lifespan and disposed on shutdown. There is no per-request engine or Redis connection pool construction.

Next.js App Router renders the workspace frame as a server component. Service status and the interactive style gallery are small client components. Tailwind v4 and CSS tokens supply a responsive ink navigation rail, white canvas, iris controls and muted document palettes. Manrope is self-hosted through Next local font loading (24,532-byte Latin WOFF2, SIL Open Font License included), with Georgia used inside printed document samples. Icons and document artwork use local SVG/CSS rather than an icon library, animation library or remote image service. Decorative artwork is excluded from the accessibility tree. Future functionality is labeled by phase, with no nonfunctional upload/generation controls.

The four document styles are explicitly static samples, not generation templates or saved documents. Category filters operate locally. Native HTML dialogs provide focus containment, Escape dismissal and focus return. There is no document persistence, model request, editor or export behind previews. Playwright is a development-only dependency for browser regression tests; its artifacts are directed to the system temporary directory.

## Docker and persistence

PostgreSQL uses the explicitly requested `pgvector/pgvector:pg16` image with a named volume at the PostgreSQL 16 data path. Redis uses the official `redis:7.4-alpine` image with AOF and a named data volume. Host ports bind to loopback and are configurable independently from container ports. Compose requires credentials from environment interpolation; it contains no default database password. The database name is fixed to `documind`.

Application Dockerfiles are provided now so the entire foundation is reproducible without local language runtimes. This is packaging of Phase 1, not deployment implementation. Both apps run under non-root users. A one-shot migration service gates backend startup. Dependency images use major/minor tags for updates; Python and npm application dependencies are locked. Digest pinning, image scanning, production secrets and deployment policy remain future operational work.

## Migration baseline

`0001_foundation` intentionally contains no domain DDL. Alembic creates `alembic_version` and records the baseline. Creating unused placeholder tables would prematurely implement Phase 2. The pgvector binary is available in the database image, but `CREATE EXTENSION vector` must occur in a new explicit migration in Phase 5. Application startup never calls `create_all` or silently mutates the schema. Existing revisions must remain immutable once this phase is accepted.

## Health and errors

`/api/v1/health/live` verifies the API process independently of its dependencies. `/api/v1/health/ready` checks PostgreSQL (`SELECT 1`) and Redis (`PING`) concurrently with four-second individual deadlines. It returns 503 on degradation and exposes no connection details. Readiness verifies dependencies, while migration correctness is gated by Compose and separately checked by integration tests.

`/api/health` checks the frontend process. `/api/status` performs a bounded, uncached server-side request to backend readiness. Backend failures return explicit unavailable/unknown states; frontend liveness does not depend on backend availability. The dashboard fetches status on mount and manual refresh, avoiding idle polling and cached success claims.

Every backend request receives a generated request ID. Logs are JSON containing time, severity, event, sanitized request metadata and exception class. Request bodies, URL query strings, credentials and raw exception messages are omitted. Unexpected errors, HTTP errors and validation errors use a consistent envelope with a request ID. CORS allows only configured development origins.

## Providers and background tasks

The user's intended AI providers are Gemini and Groq. Phase 1 only documents optional environment placeholders; no SDK or provider abstraction is installed before it is needed. Later AI implementation should use these available providers and configurable models without requiring other paid keys. Redis is infrastructure for future Celery processing; no worker or orchestration framework is introduced until a phase needs it. LangGraph is deferred until conditional workflows justify it.

## Reference documentation

- [Next.js installation and supported runtime](https://nextjs.org/docs/app/getting-started/installation)
- [FastAPI settings](https://fastapi.tiangolo.com/advanced/settings/)
- [SQLAlchemy async engines and sessions](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- [Alembic async migration recipe](https://alembic.sqlalchemy.org/en/latest/cookbook.html#using-asyncio-with-alembic)
- [Official Redis image](https://hub.docker.com/_/redis)
- [pgvector image](https://hub.docker.com/r/pgvector/pgvector)
