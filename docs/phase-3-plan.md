# Phase 3 implementation plan — request understanding and document planning

Date: 2026-12-23 (IST)
Scope owner: DocuMind Phase 3. Phase 1 foundation and Phase 2 ingestion remain operational and unchanged in behavior.

## 1. Goal and hard boundaries

Convert a natural-language request and selected Phase 2 source blocks into a
structured, validated, editable document plan. Stop before document generation.

In scope:

- Explicit task types and a deterministic/extensible document type registry for
  the ten required document types.
- Request configuration (audience, detail level, tone, language, document type,
  output format, citation requirement, diagram preference, source grounding,
  external research flag defaulting to disabled).
- Bounded source understanding from Phase 2 metadata/blocks with preserved
  source/block IDs, relevant sections, missing information and feasible conflict
  detection. No embeddings or vector retrieval.
- Pydantic plan schema with stable section IDs, assumptions, missing info,
  provenance distinction, diagram planning only (user-requested vs auto), and
  validation rules.
- Model-independent structured provider interface with deterministic heuristic
  implementation plus replaceable Gemini and Groq HTTP implementations, retries,
  timeouts and classified failures. No live credentials required for tests.
- Persistence of plans and revision snapshots; project-scoped APIs for create,
  list, get, config update, section update, approval, validation, revisions and
  document types.
- Deterministic evaluation suite with at least ten required scenarios and
  deterministic checks (not LLM-as-judge).

Out of scope (later phases): document generation, RAG, embeddings, vector or
hybrid search, reranking, Mermaid rendering, diagram generation, rich-text
editor, PDF/DOCX export, change-impact analysis, authentication. There is no
authentication yet; the caller-supplied `project_id` is the only isolation key
and every query filters by it.

## 2. Reused Phase 1/2 components

- FastAPI app factory, lifespan engine/session factory, request ID and JSON log
  middleware, consistent `{"error": {"code", "message"}, "request_id"}` envelope
  (`backend/app/main.py`, `backend/app/core/logging.py`).
- Settings pattern (`backend/app/core/config.py`), async SQLAlchemy engine and
  request-scoped session dependency (`backend/app/db.py`).
- Project-scoped router/error conventions (`backend/app/api/ingestion.py`).
- Phase 2 source/block persistence and stable IDs (`app.ingestion.models`,
  `app.ingestion.service`, `app.ingestion.normalizer`). Planning reads only
  project-scoped sources/blocks; it does not modify ingestion data.
- Alembic async environment and migration conventions; `0001_foundation` and
  `0002_source_ingestion` remain immutable. New head: `0003_document_planning`.
- Existing offline/integration test conventions and Docker test profile.

## 3. New backend modules

`backend/app/planning/` (modular monolith package, no new dependency; uses
existing `httpx` and Pydantic):

- `errors.py`: `PlanningError(code, message, status_code)` and mapping for
  unsupported/ambiguous requests, unknown document types, missing sources/plans,
  approved-plan conflicts, provider timeout (504), rate limit (503), token limit
  (422), invalid/schema response (502), unavailable/not configured (503).
- `registry.py`: `DocumentTypeSpec` / `SectionSpec` / `DiagramTemplate` and a
  registry of the ten document types. Each spec defines identifier, display name,
  description, intended audience, ordered required/optional sections with
  descriptions, required content, expected content types, validation requirements
  and suggested diagrams. Extensible via registration; no giant conditional.
- `schemas.py`: Pydantic v2 models with `extra="forbid"` on requests:
  - `TaskType` literal with the eight required task types.
  - Request config and plan schema: plan/project IDs, task/document type, title,
    executive summary, audience, detail level, configuration, ordered sections
    (`section_id`, title, description, required flag, required content, expected
    content types, source references), expected output format, diagram
    suggestions (type, title, section, concepts, reason, required source refs,
    `origin: user_requested|auto_suggested`), missing information (impact,
    blocking, clarification question), assumptions, user-supplied vs
    source-supported provenance, source analysis summary, validation rules,
    classification notes, output format and timestamps for API responses.
- `classify.py`: deterministic task and document type classification from explicit
  overrides, request wording and source hints; unsupported rejection and
  ambiguity detection with clarification questions.
- `sources.py`: pure source-understanding functions operating on bounded source
  snapshots; relevant block/section selection by lexical overlap with the request
  and document type; excerpt/block/context caps; metadata/type summary; missing
  evidence signals; feasible lexical conflict detection (numeric/unit statements,
  opposite-state statements, technology choices) with source/block references.
- `providers.py`: model-independent `PlanningProvider` protocol, `StructuredRequest`
  / `StructuredResponse`, `ProviderPlanDraft` response schema, `HeuristicProvider`
  (default, deterministic), `GeminiPlanningProvider` and `GroqPlanningProvider`
  built on shared `HTTPStructuredProvider` (httpx, JSON mode, API-key header,
  configurable base URLs/models, bounded retries/backoff, timeout/rate/token/
  invalid/schema/unavailable classification) and factory selection:
  explicit setting, or `auto` -> Gemini key, else Groq key, else heuristic.
- `engine.py`: pure planning orchestration. Builds classification, bounded source
  context, deterministic section skeleton and diagram candidates, invokes the
  provider with a bounded structured payload, merges provider refinements, adds
  registry-required sections, validates/discards unknown source refs, attaches
  diagrams/missing info/assumptions/validation rules, and produces a Pydantic
  `DocumentPlanContent`. Also applies config/section edits deterministically.
- `validation.py`: plan validation rules: schema-level checks, document type
  existence, unique stable section IDs, document-type required section coverage,
  diagram section references, source reference validity against selected source
  blocks, grounding requirement, required sources for source-oriented tasks,
  missing info/conflict/external-research warnings. Errors block approval;
  warnings do not.
- `models.py`: `DocumentPlan`, `DocumentPlanRevision` SQLAlchemy models.
- `service.py`: DB orchestration: validate/select project sources, load blocks,
  create plan + revision 1, list/get, config update, sections update, approval,
  revision history, validation, project isolation, approved-plan 409 guard,
  logging.
- `backend/app/api/planning.py`: project-scoped plan routes plus
  `GET /api/v1/document-types`.

## 4. Database changes

New Alembic revision `0003_document_planning` revising `0002_source_ingestion`
(no existing revision or volumes modified/reset):

- `document_plans`: UUID PK, `project_id` UUID indexed, `task_type` string,
  `document_type` string, `title`, status (`draft|needs_clarification|approved`
  check constraint), `current_revision` positive integer, full plan `content`
  JSONB, `provider`, `model`, created/updated timestamps; project/update index.
- `document_plan_revisions`: UUID PK, `plan_id` FK cascade, `project_id`,
  `revision_number` (unique per plan), action
  (`created|config_updated|sections_updated|approved` check constraint),
  `snapshot` JSONB, `provider`, `model`, `created_at`; indexes on plan/project.

`migrations/env.py` imports planning models. Plans/revisions are removed when a
project's plan is deleted only via explicit future operation; source deletion does
not invalidate persisted plans (plan stores selected excerpts and IDs for audit;
validation flags references absent from selected/available sources).

## 5. Configuration and security

New optional settings: `PLANNING_PROVIDER` (`auto|heuristic|gemini|groq`,
default `auto`), `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL`,
`GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`,
`PLANNING_MAX_SOURCES` (5), `PLANNING_MAX_BLOCKS_PER_SOURCE` (12),
`PLANNING_MAX_BLOCK_CHARS` (800), `PLANNING_MAX_CONTEXT_CHARS` (12000),
`PLANNING_MAX_TOKENS` (4096), `PLANNING_TIMEOUT_SECONDS` (30),
`PLANNING_MAX_RETRIES` (2), `PLANNING_RETRY_BACKOFF_SECONDS` (0.25).
External research is disabled by default in config and no external research
fetch is implemented in Phase 3; enabling it is recorded as a plan config value
and validation warning. CORS adds `PATCH`; headers remain compatible. Logs add
`plan_id`, `task_type`, `document_type`, `plan_status`, `revision`, `provider`
without bodies/keys.

## 6. APIs

- `GET /api/v1/document-types` — registry list with sections/diagrams/validation
  requirements.
- `POST /api/v1/projects/{project_id}/plans` — submit request (201).
- `GET /api/v1/projects/{project_id}/plans` — list (limit/offset/total).
- `GET /api/v1/projects/{project_id}/plans/{plan_id}` — retrieve full plan.
- `PATCH /api/v1/projects/{project_id}/plans/{plan_id}/config` — update
  configuration, revision snapshot; 409 once approved.
- `PATCH /api/v1/projects/{project_id}/plans/{plan_id}/sections` — replace/edit
  ordered sections (and optional title/summary/diagrams), revision snapshot; 409
  once approved.
- `POST /api/v1/projects/{project_id}/plans/{plan_id}/approve` — full validation;
  422 on validation errors, 409 if already approved; else status `approved` and
  revision snapshot.
- `GET /api/v1/projects/{project_id}/plans/{plan_id}/validation` — current
  validation errors/warnings.
- `GET /api/v1/projects/{project_id}/plans/{plan_id}/revisions` — persisted
  revisions with snapshots.

Cross-project/unknown plans or sources return 404. All endpoints follow the
existing error envelope with classified `error.code`.

## 7. Evaluation and tests

Offline deterministic tests under `tests/planning/`:

- Registry completeness/extensibility and classification rules.
- Source understanding: bounded context on large input, relevance selection,
  preserved IDs, missing info, numeric/opposite-state conflicts.
- Providers: heuristic deterministic output; mocked Gemini/Groq success; timeout,
  429, token limit, invalid JSON, schema error, 5xx, retries exhausted and
  not-configured mapped to classified errors.
- Validation and edit/approval logic.
- Evaluation suite (`evaluation.py`) with eleven scenarios covering all ten
  required cases plus unsupported/ambiguous handling; deterministic metrics for
  task accuracy, document type accuracy, required section coverage, source
  reference correctness, missing info detection, assumption correctness, schema
  validity and repeatability.

Gated live integration tests (`RUN_INTEGRATION_TESTS=1`) under
`tests/planning/test_api_integration.py`: plan lifecycle, revisions, config and
section edits, approval/validation, source selection/isolation, 404 cross-project,
409 approved edit, document types endpoint. Update `tests/test_integration.py`
for migration `0003_document_planning` and new tables/indexes/constraints.

Regression: run ruff, offline tests, live integration tests, Alembic
current/check and temporary upgrade/downgrade/upgrade cycle outside the project
DB volume, Docker test profile, and verify Phase 1/2 endpoints and tests remain
green. Document actual results and limitations in
`docs/phase-3-verification.md`, update `docs/architecture.md`, `README.md` and
`TRACKER.md`, then stop for review.
