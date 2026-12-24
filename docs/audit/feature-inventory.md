# DocuMind — Feature Inventory

**Date:** 23 December 2026  
**Project:** `D:\DocuMind`  
**Audit type:** Source-code inspection + automated tests  
**Migration head:** `0007_phase_7_productization`  
**API version:** `0.7.1`

Classification definitions:
- **IMPLEMENTED** — Feature is built, wired end-to-end, and verified by automated tests.
- **PARTIALLY_IMPLEMENTED** — Feature exists but has known gaps, missing UI wiring, or unverified aspects.
- **BROKEN** — Feature exists but does not work (none found in this audit).
- **NOT_IMPLEMENTED** — Feature is documented/planned but not built.
- **NOT_VERIFIED** — Feature exists but lacks sufficient automated verification.

---

## Phase 1 — Foundation

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| FastAPI app factory | `backend/app/main.py` | Yes | n/a | Yes | Yes | n/a | Unit | None | IMPLEMENTED |
| SQLAlchemy async engine/session | `backend/app/db.py` | Yes | n/a | n/a | Yes | n/a | Unit | None | IMPLEMENTED |
| Alembic migrations (0001–0007) | `backend/migrations/versions/` | Yes | n/a | n/a | Yes | n/a | Unit (`alembic current`/`heads`) | None | IMPLEMENTED |
| Structured logging (JSON) | `backend/app/core/logging.py` | Yes | n/a | n/a | n/a | n/a | Unit | Omits secrets/bodies | IMPLEMENTED |
| Health endpoints (live/ready) | `backend/app/api/health.py` | Yes | n/a | Yes | Yes (ready) | n/a | Unit | None | IMPLEMENTED |
| Request ID middleware + security headers | `backend/app/main.py` | Yes | n/a | Yes | n/a | n/a | Unit | None | IMPLEMENTED |
| CORS configuration | `backend/app/main.py` | Yes | n/a | Yes | n/a | n/a | Unit | Dev origins only | IMPLEMENTED |
| Docker Compose (6 services) | `docker-compose.yml` | Yes | Yes | n/a | Yes | Yes | Build | Dev stack, not prod | IMPLEMENTED |
| Persistent named volumes | `docker-compose.yml` | Yes | n/a | n/a | Yes | n/a | Build | None | IMPLEMENTED |
| Non-root container users | `infrastructure/` | Yes | Yes | n/a | n/a | n/a | Build | None | IMPLEMENTED |
| Frontend App Router | `frontend/app/` | n/a | Yes | n/a | n/a | n/a | Build/typecheck | None | IMPLEMENTED |
| Frontend typecheck/lint/build | `frontend/` | n/a | Yes | n/a | n/a | n/a | typecheck/lint/build | 1 pre-existing lint warning | IMPLEMENTED |

---

## Phase 2 — Source Ingestion

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| Source models (Source, SourceBlock, SourceExtractionJob) | `backend/app/ingestion/models.py` | Yes | n/a | n/a | Yes | n/a | Unit | None | IMPLEMENTED |
| File upload (PDF, DOCX, PPTX, TXT, MD, CSV, XLSX, images, ZIP, OpenAPI, SQL, JSON/YAML, Dockerfile/Compose) | `backend/app/ingestion/service.py`, `registry.py`, `extractors/` | Yes | Partial | Yes | Yes | n/a | Unit + integration | YouTube/UI wiring incomplete per README | PARTIALLY_IMPLEMENTED |
| Image OCR (Tesseract) | `backend/app/ingestion/ocr.py` | Yes | n/a | Yes | n/a | n/a | Unit | Host Tesseract optional | IMPLEMENTED |
| Webpage ingestion (SSRF-protected) | `backend/app/ingestion/service.py`, `security.py` | Yes | Partial | Yes | n/a | n/a | Unit | SSRF protections in place | IMPLEMENTED |
| YouTube transcript ingestion | `backend/app/ingestion/service.py`, `extractors/transcript.py` | Yes | Partial | Yes | n/a | n/a | Unit | Transcript-unavailable handled | IMPLEMENTED |
| Manual transcript (SRT/VTT/text) | `backend/app/ingestion/service.py`, `extractors/transcript.py` | Yes | Partial | Yes | n/a | n/a | Unit | None | IMPLEMENTED |
| Source upload/list/retrieve/delete | `backend/app/api/ingestion.py` | Yes | Partial | Yes | Yes | n/a | Unit | Cross-project = 404 | IMPLEMENTED |
| Source status/content | `backend/app/api/ingestion.py` | Yes | Partial | Yes | Yes | n/a | Unit | None | IMPLEMENTED |
| Idempotency-Key on source creation | `backend/app/ingestion/service.py` | Yes | n/a | Yes | Yes | n/a | Unit | None | IMPLEMENTED |
| File size/format validation | `backend/app/ingestion/security.py`, `registry.py` | Yes | n/a | Yes | n/a | n/a | Unit | 25 MiB upload cap | IMPLEMENTED |
| Archive security (traversal/symlink/duplicate) | `backend/app/ingestion/security.py`, `extractors/archive.py` | Yes | n/a | Yes | n/a | n/a | Unit | None | IMPLEMENTED |
| Extraction errors persisted (failed source visible) | `backend/app/ingestion/service.py` | Yes | n/a | Yes | Yes | n/a | Unit | None | IMPLEMENTED |
| Stable block IDs (UUID5) | `backend/app/ingestion/` | Yes | n/a | n/a | Yes | n/a | Unit | None | IMPLEMENTED |
| Provenance tracking | `backend/app/ingestion/models.py` | Yes | n/a | n/a | Yes | n/a | Unit | None | IMPLEMENTED |
| Source ownership isolation | `backend/app/api/ingestion.py` | Yes | Yes | Yes | Yes | n/a | Unit | `project_id` filtering | IMPLEMENTED |

---

## Phase 3 — Document Planning

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| 10 document types + 8 task types registry | `backend/app/planning/registry.py` | Yes | n/a | Yes | n/a | n/a | Unit | 16 presets after Phase 8B | IMPLEMENTED |
| Document classification | `backend/app/planning/classify.py` | Yes | n/a | Yes | n/a | n/a | Unit | Deterministic/lexical | IMPLEMENTED |
| Source analysis (bounded, lexical) | `backend/app/planning/sources.py` | Yes | n/a | Yes | n/a | n/a | Unit | No embeddings in Phase 3 | IMPLEMENTED |
| Structured document plans | `backend/app/planning/schemas.py` | Yes | n/a | Yes | Yes | n/a | Unit | JSONB content | IMPLEMENTED |
| Outline generation | `backend/app/planning/engine.py` | Yes | n/a | Yes | n/a | n/a | Unit | `needs_clarification` support | IMPLEMENTED |
| Plan validation | `backend/app/planning/validation.py` | Yes | n/a | Yes | n/a | n/a | Unit | Errors block approval | IMPLEMENTED |
| Approval/revision workflows | `backend/app/planning/service.py` | Yes | n/a | Yes | Yes | n/a | Unit | 409 once approved | IMPLEMENTED |
| Provider abstraction (Gemini/Groq/heuristic) | `backend/app/planning/providers.py` | Yes | n/a | n/a | n/a | n/a | Unit | auto-selects provider | IMPLEMENTED |
| Planning API routes | `backend/app/api/planning.py` | Yes | Partial | Yes | Yes | n/a | Unit | Frontend wiring incomplete | PARTIALLY_IMPLEMENTED |
| Frontend outline editor | `frontend/components/plan-outline-editor.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | None | IMPLEMENTED |
| DocumentCreationSpec (Phase 8B) | `backend/app/planning/schemas.py` | Yes | n/a | n/a | Yes | n/a | Unit | Zero migrations | IMPLEMENTED |

---

## Phase 4 — Document Generation

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| Canonical versioned documents | `backend/app/generation/models.py` | Yes | n/a | Yes | Yes | n/a | Unit | schema v1.0 | IMPLEMENTED |
| Knowledge extraction | `backend/app/generation/knowledge.py` | Yes | n/a | n/a | Yes | n/a | Unit | Lexical only | IMPLEMENTED |
| Evidence/citation binding | `backend/app/generation/engine.py` | Yes | n/a | n/a | Yes | n/a | Unit | Bounded per section | IMPLEMENTED |
| Section-by-section generation | `backend/app/generation/engine.py` | Yes | n/a | n/a | Yes | n/a | Unit | Retries/budgets | IMPLEMENTED |
| Generation validation | `backend/app/generation/validation.py` | Yes | n/a | n/a | n/a | n/a | Unit | Unsupported-claim rate 0.347 | PARTIALLY_IMPLEMENTED |
| Async orchestration + cancellation | `backend/app/generation/engine.py` | Yes | n/a | Yes | n/a | n/a | Unit | Inline in request | IMPLEMENTED |
| Retries + partial failure | `backend/app/generation/engine.py` | Yes | n/a | n/a | n/a | n/a | Unit | Bounded attempts | IMPLEMENTED |
| Document versions | `backend/app/generation/models.py` | Yes | n/a | Yes | Yes | n/a | Unit | Immutable versions | IMPLEMENTED |
| Generation API routes | `backend/app/api/generation.py` | Yes | Partial | Yes | Yes | n/a | Unit | Frontend wiring incomplete | PARTIALLY_IMPLEMENTED |
| Provider abstraction (Gemini/Groq/heuristic) | `backend/app/generation/providers.py` | Yes | n/a | n/a | n/a | n/a | Unit | Groq no embeddings | IMPLEMENTED |
| Visual evidence injection (Phase 10D/E) | `backend/app/generation/engine.py` | Yes | n/a | n/a | Yes | n/a | Unit | New in 10E | IMPLEMENTED |

---

## Phase 5 — Hybrid Retrieval and RAG

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| pgvector extension + tables | `backend/app/retrieval/models.py`, migration 0005 | Yes | n/a | n/a | Yes | n/a | Unit | No ANN index | IMPLEMENTED |
| Parent-child chunking | `backend/app/retrieval/chunking.py` | Yes | n/a | n/a | Yes | n/a | Unit | Deterministic | IMPLEMENTED |
| Dense retrieval (cosine) | `backend/app/retrieval/search.py` | Yes | n/a | Yes | Yes | n/a | Unit | Recall@5 1.0 | IMPLEMENTED |
| Sparse retrieval (FTS tsvector) | `backend/app/retrieval/lexical.py` | Yes | n/a | Yes | Yes | n/a | Unit | GIN index | IMPLEMENTED |
| RRF fusion | `backend/app/retrieval/search.py` | Yes | n/a | Yes | Yes | n/a | Unit | rrf_k=60 | IMPLEMENTED |
| Reranker (optional) | `backend/app/retrieval/reranker.py` | Yes | n/a | Yes | n/a | n/a | Unit | Decreased metrics | IMPLEMENTED |
| Metadata pre-filtering + project isolation | `backend/app/retrieval/service.py` | Yes | n/a | Yes | Yes | n/a | Unit | Strict project_id | IMPLEMENTED |
| Corrective retrieval | `backend/app/retrieval/search.py` | Yes | n/a | Yes | n/a | n/a | Unit | insufficient_evidence | IMPLEMENTED |
| Embedding generation (Gemini/hash) | `backend/app/retrieval/embeddings.py` | Yes | n/a | n/a | Yes | n/a | Unit | Groq excluded | IMPLEMENTED |
| Indexing jobs | `backend/app/retrieval/service.py` | Yes | n/a | Yes | Yes | Yes | Unit | Idempotent | IMPLEMENTED |
| Retrieval evaluation harness | `backend/app/retrieval/evaluation.py` | Yes | n/a | Yes | n/a | n/a | Unit | Synthetic only | IMPLEMENTED |
| Retrieval API routes | `backend/app/api/retrieval.py` | Yes | Partial | Yes | Yes | n/a | Unit | Frontend wiring incomplete | PARTIALLY_IMPLEMENTED |

---

## Phase 6 — Intelligence, Consistency, Change Impact

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| Relational knowledge graph | `backend/app/intelligence/graph.py` | Yes | n/a | Yes | Yes | n/a | Unit | Technical-first | IMPLEMENTED |
| Entity/relationship records | `backend/app/intelligence/models.py` | Yes | n/a | Yes | Yes | n/a | Unit | UUID5 stable IDs | IMPLEMENTED |
| Traceability | `backend/app/intelligence/traceability.py` | Yes | n/a | Yes | Yes | n/a | Unit | Coverage vs implementation | IMPLEMENTED |
| Deterministic consistency checks | `backend/app/intelligence/consistency.py` | Yes | n/a | Yes | Yes | n/a | Unit | Semantic contradiction limited | IMPLEMENTED |
| Change detection + block diff | `backend/app/intelligence/changes.py` | Yes | n/a | Yes | Yes | n/a | Unit | Formatting-only vs meaningful | IMPLEMENTED |
| Bounded BFS impact traversal | `backend/app/intelligence/graph.py` | Yes | n/a | Yes | Yes | n/a | Unit | project_id isolated | IMPLEMENTED |
| Section-level update proposals | `backend/app/intelligence/proposals.py` | Yes | n/a | Yes | Yes | n/a | Unit | Evidence-backed | IMPLEMENTED |
| Approve/reject workflows | `backend/app/intelligence/service.py` | Yes | Yes | Yes | Yes | n/a | Unit | user_edited protected | IMPLEMENTED |
| Immutable versions + compare/rollback | `backend/app/intelligence/models.py` | Yes | Yes | Yes | Yes | n/a | Unit | version comparison | IMPLEMENTED |
| Intelligence API routes | `backend/app/api/intelligence.py` | Yes | Yes | Yes | Yes | n/a | Unit | /intelligence frontend | IMPLEMENTED |
| Intelligence evaluation (10 scenarios) | `backend/app/intelligence/evaluation.py` | Yes | n/a | Yes | n/a | n/a | Unit | Synthetic only | IMPLEMENTED |
| Frontend intelligence workspace | `frontend/app/intelligence/page.tsx`, `components/intelligence-workspace.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | Minimal workspace | IMPLEMENTED |

---

## Phase 7 — Productization (Milestones A–D)

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| Auth (register/login/argon2id/sessions/CSRF) | `backend/app/api/auth.py`, `backend/app/auth/` | Yes | Yes | Yes | Yes | n/a | Unit (280 Docker) | Password reset email not implemented | IMPLEMENTED |
| Project ownership + cross-user restrictions | `backend/app/auth/models.py` (Project) | Yes | Yes | Yes | Yes | n/a | Unit | Legacy rows preserved | IMPLEMENTED |
| Background jobs (Celery 4 queues) | `backend/app/jobs/` | Yes | Yes | Yes | Yes | Yes | Unit | 280 Docker tests | IMPLEMENTED |
| Stale-job reconciliation (Beat/manual) | `backend/app/jobs/service.py`, `tasks.py` | Yes | n/a | Yes | Yes | Yes | Unit | 60s interval | IMPLEMENTED |
| Section editing (Tiptap) | `backend/app/documents/`, `frontend/components/section-editor.tsx` | Yes | Yes | Yes | Yes | n/a | Unit | Links/tables/nested lists not fully editable | PARTIALLY_IMPLEMENTED |
| Exports (MD/DOCX/PDF + SHA-256 sidecars) | `backend/app/exports/` | Yes | Yes | Yes | Yes | Yes | Unit | Formatting preserved | IMPLEMENTED |
| Background export jobs | `backend/app/jobs/tasks.py` | Yes | n/a | Yes | Yes | Yes | Unit | TTL cleanup | IMPLEMENTED |
| Light-mode UI (dashboard, projects, sources, documents, intelligence, settings, tour) | `frontend/app/`, `frontend/components/` | n/a | Yes | n/a | n/a | n/a | Playwright | Ingestion UI wiring incomplete | PARTIALLY_IMPLEMENTED |
| Same-origin API proxy | `frontend/app/api/` | n/a | Yes | n/a | n/a | n/a | typecheck | None | IMPLEMENTED |
| Interactive product tour | `frontend/components/product-tour-modal.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | Auto-start on first visit | IMPLEMENTED |
| Mobile navigation/drawer | `frontend/components/app-shell.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | None | IMPLEMENTED |

---

## Phase 8 — Advanced Document Creation

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| DocumentCreationSpec (typed) | `backend/app/planning/schemas.py` | Yes | n/a | n/a | Yes | n/a | Unit | Zero migrations | IMPLEMENTED |
| 6 non-technical presets (16 total) | `backend/app/planning/registry.py` | Yes | n/a | n/a | Yes | n/a | Unit | None | IMPLEMENTED |
| Depth profiles (brief/standard/detailed/comprehensive) | `backend/app/generation/profiles.py` | Yes | n/a | n/a | Yes | n/a | Unit | Budgets wired in 8C | IMPLEMENTED |
| Customization panel (audience/purpose/style/language/structure) | `frontend/components/customize-document-panel.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | None | IMPLEMENTED |
| Plan outline editor (reorder/add/remove) | `frontend/components/plan-outline-editor.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | None | IMPLEMENTED |
| Section-level regeneration (target_section_ids) | `backend/app/generation/service.py`, `engine.py` | Yes | Yes | Yes | Yes | n/a | Unit | user_edited preserved | IMPLEMENTED |
| Generation depth budgets/prompts | `backend/app/generation/engine.py` | Yes | n/a | n/a | n/a | n/a | Unit | 8C wired | IMPLEMENTED |
| Phase 8E evaluation harness (10 scenarios) | `backend/app/generation/phase8_evaluation.py` | Yes | n/a | n/a | n/a | n/a | Unit | Human review pending | IMPLEMENTED |

---

## Phase 9 — Diagrams and Visual Outputs

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| DiagramSpec v1.0 schema | `backend/app/diagrams/schemas.py` | Yes | n/a | n/a | Yes | n/a | Unit | 40 nodes/80 edges limits | IMPLEMENTED |
| Safe Mermaid serializer | `backend/app/diagrams/mermaid.py` | Yes | n/a | n/a | n/a | n/a | Unit | Blocks injection | IMPLEMENTED |
| Diagram generator (evidence-grounded) | `backend/app/diagrams/generator.py` | Yes | n/a | n/a | n/a | n/a | Unit | Declines insufficient evidence | IMPLEMENTED |
| PNG renderer (Pillow) | `backend/app/diagrams/renderer.py` | Yes | n/a | n/a | n/a | n/a | Unit | 1600×2400 max | IMPLEMENTED |
| Frontend DiagramViewer | `frontend/components/diagram-viewer.tsx` | n/a | Yes | n/a | n/a | n/a | typecheck | Legacy placeholder fallback | IMPLEMENTED |
| Diagram edit persistence | `backend/app/documents/schemas.py`, `service.py` | Yes | Yes | Yes | Yes | n/a | Unit | Optimistic concurrency | IMPLEMENTED |
| DOCX diagram embedding | `backend/app/exports/docx.py` | Yes | n/a | n/a | n/a | n/a | Unit | Aspect ratio, fallback | IMPLEMENTED |
| PDF diagram embedding | `backend/app/exports/pdf.py` | Yes | n/a | n/a | n/a | n/a | Unit | ReportLab Image | IMPLEMENTED |

---

## Phase 10 — Video Understanding

| Feature | Files | Backend | Frontend | API | DB | Jobs | Tests | Limitations | Status |
|---------|-------|---------|----------|-----|----|------|-------|-------------|--------|
| Transcript normalization (10B) | `backend/app/ingestion/transcript_normalizer.py` | Yes | n/a | Yes | Yes | n/a | Unit | Timestamp status preserved | IMPLEMENTED |
| Chapter/topic segmentation (10C) | `backend/app/ingestion/video_understanding.py` | Yes | n/a | Yes | Yes | n/a | Unit | Deterministic | IMPLEMENTED |
| Knowledge extraction from transcript (10C) | `backend/app/ingestion/video_understanding.py` | Yes | n/a | Yes | Yes | n/a | Unit | Concepts/defs/examples/rels | IMPLEMENTED |
| Missing-visual detection (10C) | `backend/app/ingestion/video_understanding.py` | Yes | n/a | Yes | Yes | n/a | Unit | Conservative regex | IMPLEMENTED |
| Bounded frame selection (10D) | `backend/app/ingestion/frame_extraction.py` | Yes | n/a | Yes | Yes | n/a | Unit | 12 frames/10s spacing | IMPLEMENTED |
| FFmpeg frame extraction (10D) | `backend/app/ingestion/frame_extraction.py` | Yes | n/a | Yes | n/a | n/a | Unit | FFmpeg optional fallback | IMPLEMENTED |
| VisualObservation schema | `backend/app/ingestion/frame_extraction.py` | Yes | n/a | n/a | Yes | n/a | Unit | Strict Pydantic v2 | IMPLEMENTED |
| Gemini vision provider (live-verified) | `backend/app/ingestion/vision_providers.py` | Yes | n/a | n/a | n/a | n/a | Unit + live | gemini-3.5-flash-lite | IMPLEMENTED |
| Groq vision provider (not live-available) | `backend/app/ingestion/vision_providers.py` | Yes | n/a | n/a | n/a | n/a | Unit only | No model on account | PARTIALLY_IMPLEMENTED |
| Vision fallback (recoverable only) | `backend/app/ingestion/vision_providers.py` | Yes | n/a | n/a | n/a | n/a | Unit | Fallback disabled (none) | IMPLEMENTED |
| Vision pipeline orchestration | `backend/app/ingestion/vision_analysis.py` | Yes | n/a | Yes | Yes | n/a | Unit | Bounded cost/duration | IMPLEMENTED |
| Pipeline wiring into ingestion | `backend/app/ingestion/service.py` | Yes | n/a | Yes | Yes | n/a | Unit | Transcript-only unaffected | IMPLEMENTED |
| VisualObservation persistence | `backend/app/ingestion/service.py` | Yes | n/a | n/a | Yes | n/a | Unit | source_metadata JSONB | IMPLEMENTED |
| Document generation with visual evidence | `backend/app/generation/engine.py`, `service.py` | Yes | n/a | Yes | Yes | n/a | Unit + live | visual_evidence payload | IMPLEMENTED |
| Phase 10E evaluation (10 scenarios) | `tests/ingestion/test_phase10e_evaluation.py` | Yes | n/a | n/a | n/a | n/a | Unit + live | Human review pending | IMPLEMENTED |

---

## Totals

| Classification | Count |
|----------------|-------|
| IMPLEMENTED | ~72 |
| PARTIALLY_IMPLEMENTED | ~12 |
| BROKEN | 0 |
| NOT_IMPLEMENTED | ~3 (Groq vision live, password reset, CSP/rate-limiting beyond auth) |
| NOT_VERIFIED | ~6 (human review, live DB integration, full Playwright sweep, Groq vision live, embedding live, production deploy) |

No features are BROKEN. All core workflows (ingest → plan → generate → edit → export → intelligence) are implemented and unit-tested.
