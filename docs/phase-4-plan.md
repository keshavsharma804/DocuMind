# Phase 4 implementation plan — knowledge extraction and document generation

Date: 2026-12-23 (IST)
Scope owner: DocuMind Phase 4. Phase 1 foundation, Phase 2 ingestion and Phase 3 planning remain operational and unchanged in behavior.

## 1. Goal and hard boundaries

Turn an approved Phase 3 document plan plus its selected project-scoped Phase 2
sources into a complete canonical structured document with evidence references,
citations, content blocks, generation metadata, validation results and a
generation report.

In scope:

- Structured, bounded knowledge extraction with stable knowledge item IDs,
  item types (facts, requirements, technical concepts, definitions, entities,
  components, relationships, API endpoints, database entities, constraints,
  decisions, assumptions, risks, examples, code snippets and formulas), source
  and block references, evidence references, confidence, verification status
  and metadata.
- Explicit provenance separation: explicit source facts, user-provided facts,
  AI-generated explanations, inferences, assumptions, and unsupported or
  unresolved information. Assumptions and inferences are never silently
  promoted to verified facts.
- Bounded source processing: source blocks processed in controlled batches with
  document/heading context, truncation metadata, hierarchy/batch accounting,
  deterministic deduplication of repeated knowledge, preservation of
  conflicting evidence, token/cost budgets and usage tracking. Lexical source
  understanding only; no embeddings, vector store, semantic retrieval, hybrid
  search or reranking.
- Section-by-section generation from the approved plan with stable section IDs,
  supported content blocks (paragraph, heading, bullet list, numbered list,
  table, code block, quote, formula, callout, citation reference and diagram
  placeholder), nested subsection support, evidence references, generation
  status, validation results and generation metadata.
- Model-independent generation provider abstraction with structured output
  validation, timeout, bounded retries/backoff, rate-limit and error
  classification, token accounting, model metadata, optional pricing/cost
  tracking and configurable provider/model selection. Existing Gemini/Groq
  configuration is reused; deterministic heuristic provider is the offline
  default. No live API calls in automated tests.
- Controlled generation workflow: validate approved plan, load selected
  sources, extract knowledge, build evidence index, generate/validate sections,
  bounded per-section retries, assemble canonical document JSON, produce final
  generation report. Persist jobs, sections, extraction results and document
  versions. No LangGraph dependency; the workflow is a plain async
  orchestrator with persisted progress and injected callbacks so a background
  worker can call the same workflow later.
- Project-scoped APIs for starting generation, status, generated documents,
  generated sections, knowledge extraction results, generation errors and
  cooperative cancellation.
- Versioned canonical Pydantic document schema suitable for later diagram,
  editor, renderer, versioning and change-impact consumers without binding to
  a frontend editor.
- Offline generation evaluation suite with at least ten required cases,
  metrics, deterministic bounded-vs-direct baseline comparison and
  author-reviewed expected answer checklists.

Out of scope (later phases): RAG, embeddings, pgvector retrieval, hybrid
search, reranking, Mermaid rendering, advanced diagram editing, rich-text
editor, PDF/DOCX exports, change-impact engine, public deployment,
authentication. The caller-supplied `project_id` is the only isolation key and
every query filters by it.

## 2. Reused Phase 1–3 components

- FastAPI app factory, lifespan engine/session, request IDs, JSON logs and
  classified error envelope (`backend/app/main.py`, `app/core/logging.py`).
- Settings pattern (`app/core/config.py`) and async SQLAlchemy session pattern.
- Phase 2 `Source`/`SourceBlock` persistence and stable block IDs
  (`app/ingestion/models.py`); generation reads project-scoped source blocks
  only and never modifies ingestion data.
- Phase 3 `DocumentPlan`/`DocumentPlanRevision` persistence, approved-plan
  validation (`app/planning/validation.py`), `DocumentPlanContent`,
  `SourceReference`, `SourceConflict`, registry and bounded lexical helpers in
  `app/planning/sources.py`.
- Existing Gemini/Groq configuration keys (`GEMINI_API_KEY`, `GROQ_API_KEY`,
  `GEMINI_MODEL`, `GROQ_MODEL`, base URLs) and httpx retry/error-classification
  patterns from `app/planning/providers.py`.
- Existing Alembic async environment, migration head `0003_document_planning`
  (kept immutable) and Docker Compose test profile.

## 3. New backend package `backend/app/generation/`

- `errors.py`: `GenerationError(code, message, status_code)` mapped to the
  existing error envelope; classified provider failures reused from a new
  generation provider error type.
- `schemas.py`: Pydantic v2 models with `extra="forbid"` for requests and
  provider drafts:
  - Provenance/status literals, `EvidenceReference`, `Citation`,
    `KnowledgeItem`, `KnowledgeConflict`, `KnowledgeExtractionResult`,
    `TokenUsage`.
  - Discriminated content block union: paragraph, heading, bullet list,
    numbered list, table, code, quote, formula, callout, citation reference,
    diagram placeholder. Each block carries stable ID, order, provenance kind
    and evidence references.
  - `DocumentSection` with stable plan section ID, title, section type, blocks,
    recursive subsections, aggregated evidence, generation status, validation
    summary and generation metadata.
  - Versioned `CanonicalDocument` (`schema_version: "1.0"`) with document
    metadata, type, title, executive summary, ordered sections/subsections,
    citations, assumptions, missing/unresolved information, preserved
    conflicts, validation results, generation metadata/report summary.
  - API request/response schemas for generation jobs, options, report,
    metrics, errors, generated sections, knowledge extraction and document
    versions.
  - Provider structured-output draft models for batch knowledge extraction and
    section generation.
- `knowledge.py`: deterministic heuristic extraction from source blocks
  (sentence/block classification into item types), batching/chunking with
  preserved document and heading context, stable SHA-256 based knowledge item
  IDs, deterministic dedupe merging evidence while retaining conflicting
  statements, plan user facts/assumptions/missing-info/conflict ingestion,
  evidence index and lexical relevance scoring (no embeddings).
- `providers.py`: `GenerationProvider` abstraction with deterministic
  `HeuristicGenerationProvider` and shared HTTP structured provider for Gemini
  and Groq. Supports configurable provider/model/base URL, structured output
  validation, timeout, bounded retries/backoff, classified HTTP failures,
  response token usage parsing, optional pricing-based cost calculation,
  estimated token accounting for the heuristic provider and measured latency.
  Factory uses `GENERATION_PROVIDER=auto` -> Gemini key if set, else Groq key
  if set, else heuristic; optional `GENERATION_MODEL` overrides the provider's
  configured model.
- `validation.py`: knowledge validation (source/block integrity, claim-type
  downgrade for unsupported evidence), section validation (schema, valid
  evidence/citations, source grounding, citation requirement, explanatory
  content policy, labeled assumptions/unresolved items, required content,
  duplicate-content detection), document validation (required section
  coverage, structural validity, citation correctness, conflicts/missing info
  preserved) and metric helpers.
- `engine.py`: pure async orchestrator with injected progress/knowledge/section
  callbacks and cancellation check. Builds bounded batches, calls provider for
  extraction, deduplicates and indexes evidence, constructs section-specific
  bounded context (respecting audience, detail level, tone, language, document
  type, citations, grounding and explanation policy, prior-section usage),
  builds deterministic heuristic drafts, calls provider per section, validates,
  retries failed sections within bounded attempts, preserves successful
  sections on failure, assembles canonical document JSON and report.
- `models.py`: SQLAlchemy models for `document_generations`,
  `knowledge_extractions`, `generated_sections` and `generated_documents`.
- `service.py`: database-backed start/status/list/cancel/errors/sections/
  knowledge/document-version lifecycle, approved-plan enforcement, project
  isolation, per-section commits, document version numbering, callbacks for
  progress, structured logging without source content or secrets.
- `evaluation.py`: offline deterministic evaluation suite with at least the ten
  required scenarios, author-reviewed expected answer checklists for a
  representative subset, bounded-vs-direct-baseline comparison, and metrics
  for required section coverage, factual support, citation correctness,
  unsupported claim rate, source coverage, duplicate content, structural/schema
  validity, failures, token usage, latency and estimated cost.

`backend/app/api/generation.py` exposes project-scoped routes; `main.py`
registers the router/error handler and bumps API version; `migrations/env.py`
imports generation models.

## 4. Database migration

New Alembic revision `0004_document_generation` revising
`0003_document_planning`; existing revisions and volumes are untouched:

- `document_generations`: UUID PK, project/plan IDs, plan FK cascade, status
  and stage check constraints, JSONB options/progress/usage/report/errors,
  provider/model, error code/message, cancel flag, timestamps, indexes.
- `knowledge_extractions`: UUID PK, unique generation FK cascade, project/plan
  IDs, status check, JSONB items/conflicts/summary/errors/usage, provider/model,
  timestamps, indexes.
- `generated_sections`: UUID PK, generation FK cascade, project ID, stable
  plan section ID, unique per generation, order/title/section type/status,
  JSONB content/evidence/validation/metadata, timestamps, checks and indexes.
- `generated_documents`: UUID PK, project/plan IDs, unique generation FK,
  positive version number unique per plan, status check, schema version, JSONB
  canonical content/validation/metadata, provider/model, timestamp, indexes.

## 5. Configuration

New generation settings (defaults): `GENERATION_PROVIDER=auto`,
`GENERATION_MODEL` (optional override), `GENERATION_MAX_TOKENS=3072`,
`GENERATION_TIMEOUT_SECONDS=30`, `GENERATION_MAX_RETRIES=2`,
`GENERATION_RETRY_BACKOFF_SECONDS=0.25`, `GENERATION_MAX_KNOWLEDGE_BATCHES=60`,
`GENERATION_MAX_BLOCKS_PER_BATCH=12`, `GENERATION_MAX_BATCH_CHARS=6000`,
`GENERATION_MAX_KNOWLEDGE_ITEMS=500`, `GENERATION_MAX_SECTION_ITEMS=16`,
`GENERATION_MAX_SECTION_CONTEXT_CHARS=8000`,
`GENERATION_SECTION_MAX_ATTEMPTS=2`, `GENERATION_MAX_TOTAL_TOKENS=200000`,
`GENERATION_MAX_COST_USD` (optional), and optional provider token price
settings (`GEMINI_INPUT_COST_USD_PER_MILLION`,
`GEMINI_OUTPUT_COST_USD_PER_MILLION`,
`GROQ_INPUT_COST_USD_PER_MILLION`,
`GROQ_OUTPUT_COST_USD_PER_MILLION`). All are passed through Compose and
documented in `.env.example`. Log fields add generation/document/section/stage/
status/token-count metadata without content or secrets.

## 6. APIs (all under `/api/v1`)

- `POST /projects/{project_id}/plans/{plan_id}/generations` — validate approved
  plan, create and run bounded generation, return 201 with job (completed,
  partial or failed state) and document link when produced.
- `GET /projects/{project_id}/generations` — list generations (`limit`,
  `offset`, `total`).
- `GET /projects/{project_id}/generations/{generation_id}` — status/progress.
- `GET /projects/{project_id}/generations/{generation_id}/sections` and
  `/{section_id}` — generated sections with validation/metadata.
- `GET /projects/{project_id}/generations/{generation_id}/knowledge` —
  knowledge extraction items, conflicts and batch/usage summary.
- `GET /projects/{project_id}/generations/{generation_id}/errors` —
  classified generation/provider/validation errors.
- `POST /projects/{project_id}/generations/{generation_id}/cancel` —
  cooperative cancellation flag/status; completed/failed/cancelled jobs return
  409.
- `GET /projects/{project_id}/documents` and `/documents/{document_id}` —
  persisted canonical document versions (detail returns the full structured
  document JSON).

Cross-project/unknown resources return 404. Validation/state errors use
classified codes (e.g. `plan_not_approved`, `plan_validation_failed`,
`selected_source_missing`, `generation_not_found`, `document_not_found`,
`generation_already_finished`).

## 7. Security and reliability

- Source/user text is treated as untrusted data: prompts separate instructions
  from JSON-wrapped source content, explicitly forbid following embedded
  instructions, never execute uploaded code, validate every model output
  schema with `extra="forbid"`, and bound lengths, batch counts, context
  characters, retries, tokens and costs.
- Provider credentials remain in settings/`.env` and are never logged or stored
  in jobs/documents. Logs include IDs, counts, status, provider/model and error
  codes only—never source text, prompts or responses.
- Assumptions, inferences, AI explanations and unresolved information remain
  explicitly labeled and are measured by validation/evaluation. Contradictory
  source statements are preserved.
- Partial failures: each section is persisted as it completes; failed sections
  are recorded and remaining sections still attempt; a partial canonical
  document is persisted if at least one section succeeds. Cancellation is
  cooperative between bounded stages/sections and preserves completed sections.

## 8. Tests, evaluation and verification

- Offline deterministic tests under `tests/generation/`: schemas/roundtrip,
  knowledge extraction/dedupe/conflicts/bounds, mocked providers and retries/
  usage/cost/error classification, engine/validation/partial/retry/cancel/
  prompt-injection/explanation policy, evaluation suite.
- Gated live API integration tests (`RUN_INTEGRATION_TESTS=1`) for plan
  approval -> generation -> status/sections/knowledge/document/errors,
  project isolation, unapproved-plan 409, missing-source handling and multiple
  document versions; update root integration migration checks for `0004`.
- Run ruff, full offline and live test suites, Docker test profile, Alembic
  current/check and isolated temporary migration cycle, rebuild/restart Docker
  stack, verify health/OpenAPI and evaluation CLI output. Record actual results,
  observed baseline-vs-bounded differences, provider/live-call limitations and
  known risks in `docs/phase-4-verification.md`, update `docs/architecture.md`,
  `README.md` and `TRACKER.md`, then stop before Phase 5.
