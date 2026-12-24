# Phase 6 Implementation Plan — Document Intelligence, Consistency & Change Impact

## 1. Existing Implementation & Connections

From inspecting Phases 1–5 (`backend/app/{ingestion,planning,generation,retrieval}/`, migrations `0001`–`0005`):

- **Sources**: `sources` + `source_blocks` (deterministic UUID5 `id`, `order_index`, `block_type`, `content`, `heading_path`, `metadata`, `provenance`).
- **Plans**: `document_plans` + `document_plan_revisions` referencing `selected_sources` and `source_references`.
- **Generation**: `document_generations`, `knowledge_extractions`, `generated_sections`, `generated_documents` (`CanonicalDocument` schema version `1.0`, `version` unique per plan).
- **Retrieval**: `document_chunks` (parent/child + GIN `search_vector`), `chunk_embeddings` (pgvector `gemini-embedding-001` 768 dims or offline `hash-ngram-v1`), `source_indexing_jobs`.
- **Reusable components**: `Settings`, `JsonFormatter`, error envelope, `GenerationProvider` / `HeuristicGenerationProvider` / `Gemini` / `Groq` abstractions, `query_project_chunks` (Phase 5 retrieval), `CanonicalDocument` `1.0`.

## 2. Phase 6 Architecture (`backend/app/intelligence/`)

1. **Evaluation FIRST (`evaluation.py`)**: 10 deterministic synthetic scenarios covering every required case (requirement propagation, contradictory API method, DB schema inconsistency, outdated architecture, missing traceability, conflicting constraints, selective updates, unsupported claims, zero-impact change, multi-document dependency chain). Programmatically verified against fixtures; `human_reviewed=False` explicitly recorded.
2. **Project Knowledge Graph (`models.py`, `schemas.py`, `graph.py`)**:
   - Relational graph in PostgreSQL (no Neo4j): `knowledge_entities` (stable SHA-256-derived UUID5 IDs per project/type/name, attributes, provenance, verification status, version) and `knowledge_relationships` (`derives_from`, `implements`, `depends_on`, `constrains`, `documents`, `tested_by`, `contradicts`, `supersedes`, `references`), explicitly classifying `origin` (`declared`, `source_extracted`, `ai_inferred`, `unresolved`) with evidence & confidence.
   - Bounded deterministic BFS traversal with cycle detection, max depth, project isolation, and evidence-backed dependency paths.
3. **Requirement Traceability (`traceability.py`)**:
   - Builds traceability matrix linking requirements to architecture components, APIs, DB entities, test cases, and document sections.
   - Flags uncovered requirements, orphaned components, unmapped tests, and assumption-only requirements. Keeps documentation coverage distinct from implementation status.
4. **Cross-Document Consistency Engine (`consistency.py`)**:
   - Deterministic checks for API method/path contradictions, SQL schema field mismatches, conflicting auth/timeout/retry constraints, missing design/schema/test documentation, stale superseded references, and unsupported claims (no evidence / assumption-only / superseded source).
   - Structured `ConsistencyFinding` with severity (`critical`, `high`, `medium`, `low`, `informational`), affected docs/sections, claims, evidence refs, explanation, confidence, suggested resolution, and resolution status.
5. **Change Detection & Impact Analysis (`changes.py`)**:
   - Compares old/new source block snapshots (`source_versions` / `source_changes`): added, modified, removed blocks with stable IDs preserved where unchanged.
   - Maps changed blocks -> entities -> bounded dependency traversal -> affected document sections with impact classification (`direct`, `indirect`, `potential`, `none`) and exact relationship path.
6. **Selective Update Proposals & Safe Versioning (`proposals.py`)**:
   - Section-level replacement/patch proposals with evidence refs, change explanation, and citation validation.
   - Explicit approval workflow: `pending` → `approved` (creates new immutable `generated_documents` version with preserved `CanonicalDocument` `1.0`, preserving unaffected sections and `user_edited` sections!) or `rejected`.
   - Section version history + version comparison + safe rollback (creates new version pointing to historical snapshot so history is never destroyed).
7. **Database Migration `0006_document_intelligence`**:
   - New tables: `knowledge_entities`, `knowledge_relationships`, `consistency_findings`, `source_changes`, `impact_reports`, `document_update_proposals`, `section_version_history`.
   - Existing migrations `0001`–`0005` untouched.
8. **Project-Scoped APIs (`backend/app/api/intelligence.py`)**:
   - Knowledge entities/relationships, traceability matrix/report, consistency analyze/list/get/update-status, source changes/compare/impact/dependency-paths, proposals generate/list/get/approve/reject, document version compare/rollback.
9. **Minimal Frontend (`/intelligence`)**:
   - Single focused Next.js client workspace backed by a same-origin proxy route (`/api/intelligence/[...path]`) displaying Knowledge & Traceability, Consistency Findings, Change Impact Report, Proposed Updates (with evidence + approve/reject controls), and Version Comparison/Rollback.
