# Phase 4 verification — knowledge extraction and document generation

Executed on 23 December 2026 (IST) from `D:\DocuMind` on Windows with Docker Desktop/Linux containers, Python 3.12.4 in `.venv`, and Python 3.12.16 inside the container images. PostgreSQL 16 (`pgvector/pgvector:pg16`) and Redis 7.4 remained on their existing named volumes throughout. No database reset, `docker compose down -v`, or downgrade of the existing development database was performed.

Phase 4 turns an approved Phase 3 document plan plus its selected project-scoped Phase 2 sources into a canonical structured document with knowledge extraction, evidence references, citations, validation, generation reports and document versions. Phase 5 retrieval features were not started.

## Implemented behavior

- **Bounded knowledge extraction.** `backend/app/generation/knowledge.py` packs ordered source blocks into bounded batches by batch count, blocks per batch and characters per batch (`GENERATION_MAX_KNOWLEDGE_BATCHES`, `GENERATION_MAX_BLOCKS_PER_BATCH`, `GENERATION_MAX_BATCH_CHARS`). It preserves source IDs, block IDs, block types, heading paths, locators and truncation metadata. Extraction classifies sentences into 16 knowledge item types (facts, requirements, technical concepts, definitions, entities, components, relationships, API endpoints, database entities, constraints, decisions, assumptions, risks, examples, code snippets and formulas) and separates claim provenance (`source_fact`, `user_provided_fact`, `ai_explanation`, `inference`, `assumption`, `unsupported_or_unresolved`).
- **Stable IDs and deterministic merging.** Knowledge item IDs are `ki_` plus a SHA-256 prefix over item type, claim type and normalized content; citation IDs are `cite_` plus a SHA-256 prefix over source and block IDs. Repeated items are merged deterministically while retaining all evidence references and conflicting statements. Phase 3 plan facts, user facts, assumptions, missing information and conflicts are also ingested. Contradictory source statements are preserved as unresolved conflicts rather than overwritten.
- **Evidence indexing and lexical assignment.** An in-memory `EvidenceIndex` validates every source/block reference against the loaded sources and creates bounded evidence references/citations with optional locator and excerpt (capped at 600/500 characters). Items are ranked for each section lexically within a bounded section item/context budget. No embeddings, vector store, semantic retrieval, hybrid search or reranking are used.
- **Section-by-section generation.** `backend/app/generation/engine.py` is a pure async orchestrator with injected progress, knowledge and section callbacks. It validates the approved plan, loads selected sources, extracts knowledge, indexes evidence, builds bounded section-specific context from effective options (audience, detail level, tone, language, document type, citations, grounding, explanation policy), generates sections, validates each section, retries failed/retryable sections within bounded attempts, preserves successful sections, and assembles a versioned canonical document and report.
- **Provenance policy.** Explicit source facts, user-provided facts, AI explanations, inferences, assumptions and unsupported/unresolved information remain separately labeled in knowledge items, blocks and callouts. Explanations are not silently promoted to source facts; assumptions and unresolved items remain visible in the document. Blocks support paragraph, heading, bullet list, numbered list, table, code, quote, formula, callout, citation reference and diagram placeholder — diagram placeholders are planning placeholders only, not rendered diagrams.
- **Validation.** `validation.py` checks knowledge evidence/block integrity, downgrades unsupported claim types, and validates sections for schema, valid evidence/citations, source grounding, citation requirements, explanatory-content policy, labeled assumptions/unresolved items, required content and duplicate content. Document validation checks required section coverage, structural/schema validity, citation correctness and preservation of conflicts/missing information, and computes rule-based metrics.
- **Persistence and versions.** `backend/app/generation/service.py` persists generation jobs, knowledge extraction results, sections and documents as JSONB in PostgreSQL. Knowledge and each completed section are committed immediately; unknown or cross-project resources return 404. Re-running generation for the same plan creates a new document version (`version` unique per plan). Cancel sets a cooperative flag and returns 409 for already-finished jobs.
- **Providers.** `GenerationProvider` has a deterministic `HeuristicGenerationProvider` (`heuristic` / `deterministic-v2`) and a shared `HTTPStructuredProvider` for Gemini and Groq with structured-output schema validation, configurable model/base URL/tokens/timeout/retries/backoff, classified timeout/rate-limit/token-limit/schema/bad-request/unavailable errors, measured token usage and optional pricing-based cost. `GENERATION_PROVIDER=auto` chooses Gemini when `GEMINI_API_KEY` is set, otherwise Groq when `GROQ_API_KEY` is set, otherwise heuristic. No provider key is required.
- **Configuration and logging.** New settings cover provider/model, token/output limits, timeouts/retries/backoff, batching/item/context/attempt limits, total-token/cost caps and optional provider pricing. Settings are passed through Compose and documented in `.env.example`. Structured logs add generation/document/section/stage/status/token/progress metadata without source text, prompts, responses or secrets.

## Architecture and data flow

```text
POST /projects/{project_id}/plans/{plan_id}/generations
  -> validate approved plan + plan validation + selected project-scoped sources
  -> persist generation job (validating_plan / loading_sources)
  -> build bounded source batches
  -> provider knowledge extraction per batch (heuristic or Gemini/Groq)
     -> validate/dedupe/merge items + preserve conflicts -> persist knowledge row
  -> build evidence index
  -> for each ordered plan section:
       -> select/rank bounded evidence context
       -> generate section draft -> validate
       -> bounded retry with feedback when retryable/validation-failed
       -> persist generated section immediately (completed sections preserved)
  -> assemble canonical document JSON + validation summary + report
  -> persist generated document with next plan version -> finalize job
```

All routes are under `/api/v1` and every query filters by the caller-supplied `project_id`. There is no authentication yet.

| Method | Route | Behavior |
| --- | --- | --- |
| `POST` | `/projects/{project_id}/plans/{plan_id}/generations` | Start generation for an approved plan (201). Optional body: `allow_explanations`. Unapproved plan returns 409 `plan_not_approved`; invalid request body returns 422; missing selected source returns 409 `selected_source_missing`. |
| `GET` | `/projects/{project_id}/generations` | List generations (`limit` 1–100, `offset`, `total`, `items`). |
| `GET` | `/projects/{project_id}/generations/{generation_id}` | Generation status, stage, progress, options, usage, report, errors and document link. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/sections` | Generated sections with blocks, evidence, citations, validation and metadata. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/sections/{section_id}` | One generated section. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/knowledge` | Knowledge items, conflicts, batches, counts and usage. |
| `GET` | `/projects/{project_id}/generations/{generation_id}/errors` | Classified generation/provider/validation issues. |
| `POST` | `/projects/{project_id}/generations/{generation_id}/cancel` | Request cooperative cancellation; finished jobs return 409 `generation_already_finished`. |
| `GET` | `/projects/{project_id}/documents` | List document versions, optional `plan_id`, `limit`/`offset`, `total`. |
| `GET` | `/projects/{project_id}/documents/{document_id}` | Full canonical document JSON and summary metadata. |

## Canonical document schema

`CanonicalDocument` is a Pydantic v2 model (`extra="forbid"`, `schema_version: "1.0"`) stored in `generated_documents.content` and returned by the document detail route. It contains:

- `metadata`: document, generation, plan and project IDs; version; schema version; document/task type; title; audience; detail level; tone; language; output format; citation/grounding/explanation flags; selected source IDs; generation timestamp.
- `document_type`, `title`, `executive_summary`.
- `sections`: ordered `DocumentSection` entries with stable plan `section_id`, title, section type, nested subsections, typed content blocks, evidence references, citations, status (`pending|generated|validated|failed|skipped`), validation and generation metadata.
- `citations`: deduplicated references with `cite_` IDs, source/block IDs, label, locator and excerpt.
- `assumptions`, `missing_information`, `unresolved_items`, `conflicts`.
- `validation`: overall valid/structural/schema flags, errors/warnings, required section coverage, factual support, citation correctness, unsupported claim rate, source coverage, duplicate content rate, preserved conflicts and section counts.
- `generation_metadata`: provider, model, duration, token usage, provider calls, batch/knowledge/section counts, failed/retried section IDs, effective options and stage timings.

## Docker build and environment verification

- `docker compose --profile test build migrate backend tests` completed successfully for all three images (`documind-migrate`, `documind-backend`, `documind-tests`). The tests image was rebuilt again after test-isolation fixes.
- `docker compose up -d --wait migrate backend` recreated `migrate` and `backend` from the final Phase 4 images. `migrate` exited 0; `backend` became healthy. Frontend remained untouched and healthy.
- Final `docker compose ps -a`: `documind-postgres-1` healthy (`127.0.0.1:55432->5432`), `documind-redis-1` healthy (`127.0.0.1:56379->6379`), `documind-backend-1` healthy (`127.0.0.1:8000->8000`), `documind-frontend-1` healthy (`3000/tcp`), `documind-migrate-1` exited (0).
- `docker compose exec postgres ... pg_isready` and `docker compose exec redis redis-cli ping` succeeded; backend `/api/v1/health/live` returned `{"status":"ok"}`, `/api/v1/health/ready` returned `{"status":"ok","checks":{"postgres":"ok","redis":"ok"}}`, and frontend `GET /api/status` returned `{"status":"ok","checks":{"backend":"ok","postgres":"ok","redis":"ok"}}`.

## Live integration tests

Exact command:

```powershell
docker compose --profile test run --rm -T tests
```

Observed result on Linux container (Python 3.12.16): **248 passed, 0 failed, 0 skipped, 1 non-failing warning in 11.98 s**. The warning is the existing Starlette TestClient deprecation suggesting `httpx2`.

- The live suite ran against Docker PostgreSQL 16 and Redis 7.4. Gated API integration tests exercised real persistence and HTTP API behavior: Phase 1–3 regressions, ingestion lifecycle/idempotency/delete cascade, planning lifecycle/revisions/approval/isolation, Phase 4 generation lifecycle, status/sections/knowledge/errors/document retrieval, replay into a second document version, unapproved-plan rejection, invalid-option validation, missing-selected-source rejection and cross-project isolation. Synthetic records created by those tests are cleaned up; no migration downgrade occurs in tests.
- Host live verification with the same tests against the Compose services: `$env:RUN_INTEGRATION_TESTS='1'; .\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests -q` → **248 passed, 1 warning in 16.56 s**.
- Offline host suite: `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests -q` → **234 passed, 14 skipped (gated integration), 1 warning in 5.85 s**.
- **Mocked / not executed:** Gemini and Groq provider HTTP calls remain mocked with `httpx` mock transports in unit tests; no live Gemini/Groq request, key test, latency or cost measurement was performed. Heuristic generation is used for the live API generation tests and evaluation. OCR uses an injected/fake provider where deterministic offline behavior is required. The frontend UI/browser tests are separate and were not part of this backend/API suite.

## Migration verification

Migration `0004_document_generation` revises `0003_document_planning`; prior revisions are unchanged. It creates four tables with UUID keys, cascading foreign keys, status/stage/version/order checks, uniqueness constraints and indexes:

- `document_generations` — project/plan IDs, status, stage, provider/model, JSONB options/progress/usage/report/errors, cancel flag, error code/message, document link/version and timestamps.
- `knowledge_extractions` — unique generation FK, project/plan IDs, status, provider/model, JSONB items/conflicts/batches/summary/errors/usage, `duration_ms` and timestamps.
- `generated_sections` — generation FK, project ID, stable `section_id` unique per generation, order/title/section type/status, JSONB blocks/evidence/citations/validation/metadata, error fields and timestamps.
- `generated_documents` — project/plan/generation IDs, version unique per plan, status/schema version/title/document type, JSONB canonical content/validation/metadata, provider/model and timestamps.

Existing Docker database checks:

```powershell
.\.venv\Scripts\alembic.exe -c backend/alembic.ini current  # 0004_document_generation (head)
.\.venv\Scripts\alembic.exe -c backend/alembic.ini heads    # 0004_document_generation (head)
.\.venv\Scripts\alembic.exe -c backend/alembic.ini check    # No new upgrade operations detected.
```

The existing development database was upgraded in place from `0003_document_planning` to `0004_document_generation`; it was not downgraded or reset and no volume was deleted.

Isolated temporary database cycle (temporary `pgvector/pgvector:pg16` container on port 55499, fixed temporary-only credentials, removed in `finally`; independent of the Compose volume):

1. `alembic upgrade head` from an empty database → current/heads `0004_document_generation (head)`; `alembic check` → `No new upgrade operations detected.`
2. Confirmed Phase 4 tables exist (`document_generations`, `generated_documents`, `generated_sections`, `knowledge_extractions` — 4 tables) and all 22 expected Phase 4 named constraints exist.
3. `alembic downgrade -1` → `0003_document_planning`; Phase 4 table count returned to `0`.
4. `alembic upgrade head` again → `0004_document_generation (head)`; `alembic check` clean; Phase 4 table count `4`. No schema drift.

## Runtime and API verification

The backend container was recreated from the final Phase 4 image with `PLANNING_PROVIDER=heuristic` and `GENERATION_PROVIDER=heuristic` forced for deterministic runtime checks. The running backend used the heuristic provider; no Gemini/Groq network call was made. A live `httpx` verification script exercised the real `uvicorn` service over `http://127.0.0.1:8000` using a synthetic project and benign fixture source. Records were cleaned up after evidence capture. The redacted evidence file was kept outside the repository under `C:\Users\91884\AppData\Local\Temp\opencode\documind-phase4-verify\evidence.json`; source text, prompts, secrets and raw auth data were not stored.

| Check | Request | Observed result (redacted) |
| --- | --- | --- |
| Health | `GET /api/v1/health/live`; `/ready` | 200 `{status: ok}`; 200 `{status: ok, checks: {postgres: ok, redis: ok}}` |
| OpenAPI | `GET /openapi.json` | 200; info version `0.4.0`; 29 paths; all 10 generation/document routes registered |
| Source | `POST /api/v1/projects/{project_id}/sources/upload` | 201; `source_type: txt`, `extraction_status: completed`, content redacted |
| Plan create | `POST /api/v1/projects/{project_id}/plans` with source ID | 201; status `draft`, `document_type: technical_design_document`, 7 sections |
| Unapproved guard | `POST .../plans/{plan_id}/generations` before approval | 409 `plan_not_approved` |
| Validation | Same route with invalid option key | 422 `validation_error` |
| Approval | `POST .../plans/{plan_id}/approve` | 200; status `approved` |
| Generation start | `POST .../plans/{plan_id}/generations` with `allow_explanations: false` | 201; `status: completed`, `stage: completed`, provider `heuristic`, model `deterministic-v2`, document version `1`, 0 errors; 7/7 sections completed/failed 0; usage 5307 input / 1964 output / 7271 total estimated tokens, cost 0.0, 8 provider calls |
| Status / list | `GET .../generations/{id}`; `GET .../generations` | 200 completed job with document link; list total 1 |
| Sections | `GET .../generations/{id}/sections`; `GET .../sections/context_and_goals` | 200; 7 sections, all `validated`, validation valid; section detail block types included `callout`, `bullet_list`, content redacted |
| Knowledge | `GET .../generations/{id}/knowledge` | 200 completed; 11 items across `assumption`, `component`, `constraint`, `fact`, `risk`, `technical_concept`; claim types included `source_fact`, `user_provided_fact`, `assumption`, `unsupported_or_unresolved`; 1 completed batch, 1/1 source block processed, usage 344/314/658 estimated tokens |
| Errors | `GET .../generations/{id}/errors` | 200 `{items: [], total: 0}` |
| Documents | `GET .../documents`; `GET .../documents/{document_id}` | 200 list total 1, valid version 1, schema `1.0`; detail valid/structural/schema true, provider `heuristic`, model `deterministic-v2`, 7 sections, 1 citation to the uploaded source, metadata IDs/version matched; content redacted |
| Cancel guard | `POST .../generations/{id}/cancel` after completion | 409 `generation_already_finished` |
| Project isolation | Other project lists and resource IDs | Generation/document lists total 0; generation detail, sections, knowledge, errors and document detail returned 404 (`generation_not_found` / `document_not_found`) |
| Missing source | Delete approved plan's selected source, then start generation | 409 `selected_source_missing`; generations/documents totals remained 0 |
| New version | Start generation again for same approved plan | 201 completed version `2`; documents list total 2, versions `[1, 2]` |

The redacted evidence file contains 29 checks with request method/path and response status plus IDs/counts/enums/validation flags only. No source content, prompt, response block text, API key or credential appears in the evidence.

## Evaluation results and limitations

The offline evaluation suite in `backend/app/generation/evaluation.py` runs ten fixed in-memory scenarios with the deterministic heuristic provider and compares the bounded extract-then-generate pipeline against a deliberately simple direct raw-line-copy baseline. It makes no network or database calls. Command:

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m app.generation.evaluation
```

Final observed verification run: `scenarios_total: 10`, `scenarios_passed: 10`, `all_passed: true`; all ten scenarios (`prd_prompt_only`, `architecture_single_pdf`, `technical_design_multiple_pdfs`, `api_docs_openapi`, `database_design_sql`, `technical_guide_youtube_transcript`, `multi_source_synthesis`, `contradictory_sources`, `missing_technical_requirements`, `comprehensive_architecture_evidence_refs`) passed. The evaluation code and result set were not changed to improve scores.

| Metric | Bounded pipeline | Direct baseline |
| --- | --- | --- |
| Scenarios passed | 10/10 | 0/10 |
| Required section coverage | 1.0 | 1.0 |
| Factual support rate | 1.0 | 0.1 |
| Citation correctness | 1.0 | 1.0 |
| Unsupported claim rate | 0.347101 | 0.9 |
| Source coverage | 1.0 | 0.1 |
| Duplicate content rate | 0.0 | 0.650779 |
| Structural validity | 1.0 | 1.0 |
| Schema validity | 1.0 | 1.0 |
| Checklist coverage | 1.0 | 0.752143 |
| Failures total | 0 | 106 |
| Input / output / total tokens | 51576 / 20345 / 71921 | 2673 / 1680 / 4353 |
| Estimated cost (USD) | 0.0 | 0.0 |
| Average latency (local wall clock) | 6.2804 ms | 0.6185 ms |
| Checklist scenarios human-reviewed | 0/10 | — |

Repeat local runs varied only in reported latency (for example an earlier full run averaged 10.8608 ms bounded / 1.1627 ms baseline with identical deterministic counts, tokens, scores and failure totals), which is why latency is reported as a local-environment observation rather than a stable benchmark.

### Explicit limitations

- **0/10 scenarios have human-reviewed expected answers.** All checklists are curated from fixture facts and carry `checklist_human_reviewed: false`; no independent human review/sign-off is recorded.
- **Heuristic results do not establish external LLM quality.** Evaluation uses only the deterministic heuristic provider over in-memory fixtures; no live Gemini or Groq generation call was made. Provider HTTP tests use mocked transports only, so real model quality, prompt-injection behavior, latency and cost are unverified.
- **Zero cost applies only to the heuristic provider.** Its token counts are character-based estimates and cost is reported as 0.0; optional HTTP provider pricing settings exist but were not exercised with a live provider.
- **Latency is from the local evaluation environment.** It is wall-clock time and varies between runs and machines; it is not a production service-level measurement.
- **Baseline disclosure.** The baseline receives the same ten fixtures, plan sections and rule-based evaluation metrics, but it is not an equivalent pipeline or LLM baseline: it deterministically copies raw source lines into matching sections with no knowledge extraction, evidence binding, section context budgeting or validation/retrieval stages and uses much smaller token accounting. It compares pipeline behavior, not model quality.
- **Unsupported claim rate is nonzero for the bounded heuristic output (0.347101).** It is a rule-based metric over heuristic content and remains a quality indicator to examine with real providers and human review.
- **Other limits:** lexical extraction/ranking and conflict detection are pattern-based (misses/false positives possible); context budgets are character/source/batch based except provider token caps; generation runs inline in the POST request rather than in a background worker; there is no authentication, generation/document delete/retention endpoint or UI wiring.

## Security, limitations and Phase 5 boundary

- Source and user text is treated as untrusted data. Prompts separate instructions from JSON-wrapped source content and explicitly forbid following embedded instructions; model output is validated with strict Pydantic schemas (`extra="forbid"`); uploads are never executed; retries, tokens, costs, batch counts, block/context sizes and item counts are bounded. Live-model prompt-injection resistance has not been tested against real Gemini/Groq endpoints.
- Provider credentials remain in ignored `.env`/settings and are never stored in generation jobs, documents or logs. Logs record IDs, counts, statuses, provider/model and error codes without source content, prompts, responses or secrets. The local `.env` retains an optional Groq key; runtime verification explicitly forced heuristic providers so no external call was made. Deployments requiring offline behavior must pin heuristic providers.
- All generation/document queries filter by caller-supplied `project_id`; cross-project access returns 404 and lists return empty. There is no authentication yet, so this is query filtering, not verified identity.
- Partial failures are explicit: failed sections are recorded with classified issues while remaining sections still attempt; completed sections are persisted as they finish; a partial/invalid document can be stored if validation is not fully clean, and the errors endpoint reports failures. Cancellation is cooperative between bounded stages and preserves completed sections. No background worker exists yet; the pure engine is callback-driven for future worker use.
- Known operational warning: one non-failing Starlette TestClient `httpx2` deprecation warning remains. Docker images remain tag-based, not digest-pinned.
- **Phase 5 boundary:** no RAG, embeddings, pgvector extension/tables/vector store, semantic/hybrid search, reranking, change-impact engine, Mermaid/diagram rendering, rich-text editor, PDF/DOCX exports, authentication, background worker deployment or production hardening was implemented or verified in Phase 4.

Phase 4 verification stops here. No Phase 5 work was started.
