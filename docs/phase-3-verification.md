# Phase 3 verification — request understanding and document planning

Executed on 23 December 2026 (IST) from `D:\DocuMind` on Windows with Docker Desktop/Linux containers, Python 3.12.4 in `.venv`, and Python 3.12.16 inside the container images. PostgreSQL 16 (pgvector image) and Redis 7.4 remained on their existing named volumes throughout.

Phase 3 converts a natural-language request and optional Phase 2 source blocks into a validated, editable document plan. It stops before document generation. Document generation, RAG, embeddings, vector/hybrid retrieval, reranking, Mermaid rendering, diagram generation, a rich-text editor, PDF/DOCX export, change-impact analysis and authentication remain out of scope.

## Implemented planning behavior

- **Task and document type registry.** Eight task types are supported: `generate_from_prompt`, `generate_from_sources`, `transform_source`, `summarize_source`, `combine_sources`, `technical_documentation`, `research_report` and `create_structured_deliverables`.
- **Ten registered document types:** Product Requirements Document, Software Architecture Document, Technical Design Document, API Documentation, Database Design Document, Implementation Plan, Test Plan, Technical Research Report, Troubleshooting Guide and Deployment Runbook. Each registry entry defines identifier, display name, description, intended audience, ordered required and optional sections (with descriptions, required content and expected content types), validation requirements and suggested diagrams. The registry is extensible and validates duplicate identifiers and unknown section references.
- **Request configuration.** Plans record audience, detail level (`brief|standard|detailed`), tone, language, document type, output format (`markdown|html|json|docx|pdf`), citation requirement, diagram preference (`auto|none|requested`) with requested diagram types, source-grounding requirement and external research flag. External research defaults to disabled; enabling it only records the flag and emits a warning plus a missing-information item because Phase 3 performs no external research calls.
- **Deterministic classification.** Task and document type are inferred from explicit overrides, request wording and document hints. Ambiguous requests set `needs_clarification` and include clarification questions; unsupported requests return HTTP 422 with `unsupported_request`. Updating configuration with an explicit `document_type` resolves classification ambiguity.
- **Bounded source understanding.** Planning reads project-scoped Phase 2 source metadata and blocks without modifying ingestion data. Explicit `source_ids` are validated within the caller's project; omitted source IDs use deterministic metadata relevance ranking. Relevant blocks are selected lexically within configurable source/block/character caps; excerpts are allocated round-robin with fair-share context allocation across sources. Source IDs, block IDs, heading paths, block types and excerpts are preserved. No embeddings or vector retrieval are used.
- **Conflicts and missing information.** Feasible lexical conflict detection covers numeric/unit statements (for example timeouts, retention and rate limits), opposite-state statements and technology choices, with source/block references. Missing information distinguishes source material, configuration, document content, conflicts and research; essential missing source material blocks approval. Assumptions, missing information and clarification questions are explicit; no facts are silently invented.
- **Plan structure and provenance.** Each plan contains plan/project IDs, task/document type, title, executive summary, target audience, detail level, effective configuration, ordered sections with stable IDs, descriptions, required content, expected content types and source references, expected output format, diagram suggestions, missing information, assumptions, validation rules, classification summary and separate `user_supplied` versus `source_supported` provenance. Plans are Pydantic-validated.
- **Diagram planning only.** Seven diagram types are planned: architecture, flowchart, sequence, ER, class, data flow and deployment. Suggestions include type, title, intended section, concepts, rationale, required source references and `user_requested` versus `auto_suggested` origin. No diagrams are rendered or generated.
- **Editable lifecycle.** Text, summary, section and diagram edits create persisted revision snapshots with actions `created|config_updated|sections_updated|approved`. Approved plans reject further config/section edits with HTTP 409 (`plan_approved`), and repeat approval returns 409 (`plan_already_approved`). Validation errors block approval with 422 (`plan_validation_failed`); warnings remain non-blocking.

## Provider abstraction and failure handling

- `PlanningProvider` is model-independent. `HeuristicProvider` (`heuristic`, model `deterministic-v1`) is the deterministic default and requires no credentials.
- Gemini and Groq use the shared `HTTPStructuredProvider` with `httpx`, JSON-structured output validation, configurable model/base URL, timeout, retries with backoff and bounded output tokens. `PLANNING_PROVIDER=auto` selects Gemini when `GEMINI_API_KEY` is set, otherwise Groq when `GROQ_API_KEY` is set, otherwise the heuristic provider. No provider key is required for offline development or tests.
- Classified provider failures map to safe API errors: timeout 504, rate limit 503, token limit 422, invalid JSON/schema 502, unavailable/not configured 503 and bad request 422. Retry behavior covers timeout, 429, 5xx and invalid/schema responses as implemented in `backend/app/planning/providers.py`.
- The engine builds a deterministic baseline draft, sends a bounded structured payload, merges provider refinements, restores registry required sections, discards unknown source references and independently validates the result. Provider failure is surfaced rather than silently accepted.

## API and isolation verification

All routes use the existing classified error envelope and request IDs. There is no authentication: the caller-supplied `project_id` is the sole isolation key, and every plan query filters by both `project_id` and plan ID.

| Method | Route | Verification |
| --- | --- | --- |
| `GET` | `/api/v1/document-types` | Returns 10 registered types and 8 task types. |
| `GET` | `/api/v1/document-types/{document_type}` | Returns one spec; unknown type returns 422 `unknown_document_type`. |
| `POST` | `/api/v1/projects/{project_id}/plans` | Creates draft or `needs_clarification` plan (201); invalid/unsupported requests are classified. |
| `GET` | `/api/v1/projects/{project_id}/plans` | Lists plans with `limit`/`offset` and total; limit validation enforced. |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}` | Returns full plan; unknown/cross-project plan returns 404 `plan_not_found`. |
| `PATCH` | `/api/v1/projects/{project_id}/plans/{plan_id}/config` | Updates effective configuration, rebuilds dependent sections/assumptions/diagrams/missing info and records a revision; approved plan returns 409. |
| `PATCH` | `/api/v1/projects/{project_id}/plans/{plan_id}/sections` | Replaces ordered sections and optional title/summary/diagrams, validates uniqueness and records a revision; approved plan returns 409. |
| `POST` | `/api/v1/projects/{project_id}/plans/{plan_id}/approve` | Records `approved` only when validation has no errors; validation failure 422, already approved 409. |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}/validation` | Returns current errors and warnings without mutating the plan. |
| `GET` | `/api/v1/projects/{project_id}/plans/{plan_id}/revisions` | Returns persisted revision snapshots in revision order. |

Live integration tests verified plan lifecycle, config and section edits, revision contents, approval blocking/restoration, approved-plan 409 guards, explicit and automatic source selection, source/block IDs in references, provenance, deterministic repeat output, missing source material clarification, unknown/cross-project 404s and cross-project source rejection (`source_not_found`).

## Deterministic evaluation results

`backend/app/planning/evaluation.py` runs eleven fixed in-memory scenarios through the pure planning engine with the heuristic provider and no network/database access. Ten are the required scenarios; `unsupported_request` is an additional rejection check.

Scenarios: `prd_from_prompt`, `architecture_document_from_multiple_pdfs`, `technical_documentation_from_repo_and_openapi`, `transform_existing_document`, `combine_overlapping_sources`, `conflicting_sources`, `insufficient_information`, `explicit_architecture_diagram`, `automatic_diagram_suggestions`, `ambiguous_request`, `unsupported_request`.

Command:

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m app.planning.evaluation
```

Observed result: `scenarios_total: 11`, `scenarios_passed: 11`, `all_passed: true`, and all eight metrics equal to `1.0`: task accuracy, document type accuracy, required section coverage, source reference correctness, missing information detection, assumption correctness, schema validity and repeatability. `tests/planning/test_evaluation.py` asserts each metric, scenario pass, required scenario presence, and byte-for-byte repeatability of two complete runs.

These metrics are rule-based checks over deterministic fixtures. They demonstrate the implemented contract and deterministic behavior, not general semantic quality on arbitrary real-world requests.

## Test, lint and runtime results

| Check | Command | Observed result |
| --- | --- | --- |
| Python lint | `.\.venv\Scripts\python.exe -m ruff check backend tests` | `All checks passed!` |
| Python format | `.\.venv\Scripts\python.exe -m ruff format --check backend tests` | `64 files already formatted` |
| Offline suite | `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests -q` | 165 passed, 11 skipped (gated integration), 1 non-failing Starlette `httpx2` deprecation warning, 10.23 s final run (earlier 6.38 s) |
| Live integration suite | `$env:RUN_INTEGRATION_TESTS='1'` then the same pytest command | 176 passed, 1 warning, 7.67 s |
| Container test profile | `docker compose --profile test run --rm -T tests` | Exit 0; 176 passed on Linux, 1 warning, 10.33 s |
| Container stack | `docker compose up -d --wait`; `docker compose ps -a` | postgres/redis/backend/frontend healthy; migrate exited 0 |
| Migration head | `.\.venv\Scripts\alembic.exe -c backend/alembic.ini current`; `docker compose exec -T backend alembic current` | `0003_document_planning (head)` |
| Schema drift | Host and container `alembic check` | `No new upgrade operations detected.` |
| Health | `GET /api/v1/health/live`, `/api/v1/health/ready`, frontend `/api/status` | Live `ok`; readiness PostgreSQL/Redis `ok`; frontend status backend/PostgreSQL/Redis `ok` |
| OpenAPI | `GET /openapi.json` and `GET /api/v1/document-types` | Version `0.3.0`; 7 OpenAPI path entries containing `/plans`; 10 document types and 8 task types |
| Whitespace | `git diff --check` | Exit 0 (repository files are currently untracked; no whitespace errors reported) |

`tests/planning/` contains deterministic tests for registry/classification, source understanding, providers, engine/validation and evaluation, plus four gated live API integration tests. `tests/test_integration.py` now asserts migration head `0003_document_planning`, the two planning tables, indexes and constraints. Phase 1 and Phase 2 tests remain in the same suites and passed unchanged in behavior.

## Migration and database verification

- `0003_document_planning` creates `document_plans` and `document_plan_revisions` only; `0001_foundation` and `0002_source_ingestion` are unchanged.
- `document_plans` includes UUID PK, indexed `project_id`, project/update composite index, positive `current_revision` and status check constraints, JSONB plan content and provider/model/timestamp fields.
- `document_plan_revisions` includes UUID PK, cascading plan FK, indexed `plan_id`/`project_id`, unique `(plan_id, revision_number)`, positive revision check, action check and JSONB snapshot.
- The running Compose database was upgraded from `0002_source_ingestion` to `0003_document_planning` in place. Existing Phase 1/2 data and named volumes were preserved; no database reset or `docker compose down -v` occurred.
- During verification, SQLAlchemy naming produced double-prefixed check-constraint names. The migration was corrected to short names (`status`, `current_revision_positive`, `action`, `revision_number_positive`). Because the newly created planning tables were empty, the 0003 tables were downgraded and re-upgraded to apply the correct names (`ck_document_plans_status`, `ck_document_plans_current_revision_positive`, `ck_document_plan_revisions_action`, `ck_document_plan_revisions_revision_number_positive`). `alembic check` is now clean.
- An isolated temporary PostgreSQL 16 container outside the project volume (`documind-pg-migration-test`, port 55499) passed `upgrade head` → `alembic check` → `downgrade base` → `upgrade head` → `alembic current`/`check`; the container was removed afterward.

## Issues found and corrected during implementation

- Provider refinement lookup used `SourceReference` objects as dictionary keys, which are unhashable Pydantic models; lookups now key on `(source_id, block_id)`.
- Tight context budgets could discard the most relevant block under lexical ordering; candidates are now ranked before truncation.
- Multi-source context allocation could starve later sources under a global cap; excerpts are now round-robin with fair-share remaining budget.
- Generic `authentication` conflict detection duplicated two-factor/2FA/MFA conflicts; negative lookbehind excludes those phrases.
- Nested document-type keywords (for example `design document` inside `database design document`) caused false ambiguity; nested matches are suppressed.
- Diagram request detection covers plural forms for all seven diagram types.
- Stale Phase 2 Docker images could not locate revision `0003_document_planning`; `migrate`, `backend` and `tests` images were rebuilt and the stack recreated. The container test profile and migration check then passed.
- Planning integration test module was renamed from `test_api_integration.py` to `test_planning_api_integration.py` to avoid pytest module-basename collision with the Phase 2 integration test module.
- Lint/format and deterministic test expectation issues were corrected (line lengths, an extraneous f-string, `model_dump(mode="json")` for UUID serialization, and the plural `missing_environments` item ID).

## Limitations and notes

- No authentication or authorization exists. `project_id` is caller-supplied and isolation is enforced only by query filtering; this must be addressed before multi-user exposure.
- External research is never executed in Phase 3. The flag is recorded honestly, with a validation warning and missing-information item when enabled.
- Source understanding is lexical and pattern-based, not semantic. Relevance uses metadata/lexical overlap; conflict detection uses bounded numeric/opposite-state/technology patterns. Subtle contradictions, synonyms, cross-sentence inferences and novel conflict forms may be missed, and pattern matches may produce false positives.
- Context bounding uses source/block/character limits (`PLANNING_MAX_*`) rather than a model tokenizer; provider output tokens are separately capped with `PLANNING_MAX_TOKENS`.
- Ambiguity detection is keyword/pattern-driven with explicit overrides. Unusual wording may be misclassified or require clarification.
- Provider implementations were verified with mocked HTTP transports only; no live Gemini or Groq call, latency or cost measurement was performed. Model quality on open-ended requests is therefore not evaluated here.
- Clarification questions and non-blocking missing-information items are validation warnings; approval is blocked by validation errors such as missing required sections, invalid source references or blocking missing source material. There is no separate interactive clarification-answer endpoint; configuration/section updates resolve ambiguity.
- Plans and revision snapshots are stored as full JSON documents. List/revision endpoints are unpaginated, plan list endpoints return full plans, and there is no plan-delete or retention endpoint. Source deletion does not rewrite existing plan snapshots; validation checks stored plan context, not live source blocks.
- Plan creation has no idempotency key; repeated submissions intentionally create distinct plans and deterministic providers produce identical content.
- The frontend was not changed or wired to planning APIs in Phase 3.
- Docker images remain tag-based, not digest-pinned. No load, soak, fuzz, penetration or production deployment testing was performed.
- One non-failing Starlette TestClient deprecation warning recommending `httpx2` remains.

Phase 3 stops here. No Phase 4 document generation or later-phase functionality has been started.
