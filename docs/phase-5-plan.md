# Phase 5 Implementation Plan — Hybrid Retrieval and RAG

## 1. Existing Architecture Findings

From inspecting Phases 1–4 (`backend/app/ingestion/`, `backend/app/planning/`, `backend/app/generation/`, `backend/app/core/config.py`, `backend/migrations/versions/0001..0004`):

- **Source data model**: `sources` and `source_blocks` (with UUID5 deterministic `id`, `order_index`, `block_type`, `content`, `heading_path`, `metadata`, `provenance`).
- **Planning & Generation flow**: `DocumentPlan` (Phase 3) references selected `source_id` values and `block_id`s. `generation/service.py` loads `SourceSnapshot` + `BlockSnapshot` objects from PostgreSQL, then passes them to `generation/engine.py` (`GenerationRunner`).
- **Phase 4 baseline retrieval**: `generation/knowledge.py` builds an `EvidenceIndex` and ranks knowledge items per section using lexical token overlap (`rank_items_for_section` / `assign_items_to_sections`). There is no chunking table, no pgvector extension enabled, no full-text search index, and no embedding provider.
- **Database**: `pgvector/pgvector:pg16` is already running and `pg_available_extensions` confirms `vector` is available, not yet enabled. Migration head is `0004_document_generation`.
- **Providers**: `Gemini` supports embeddings natively via `v1beta/models/{model}:embedContent` and `:batchEmbedContents` with configurable `outputDimensionality` (e.g., `gemini-embedding-001` at 768 dims with L2 normalization for cosine similarity). **Groq does not support an embeddings endpoint** and will not be used for embeddings.

## 2. Reusable Components

- `SourceSnapshot`, `BlockSnapshot`, `_tokens` from `app/planning/sources.py`.
- `EvidenceIndex`, `EvidenceReference`, `Citation` from `app/generation/knowledge.py` and `schemas.py`.
- `Settings` and `JsonFormatter` from `app/core/config.py` and `logging.py`.
- Error envelope pattern and `create_app` dependency injection from `app/main.py`.
- `CanonicalDocument` schema version `1.0` preserved without breaking changes.

## 3. Implementation Sequence

1. **Evaluation FIRST**: Create `backend/app/retrieval/evaluation.py` with 18 synthetic technical retrieval test cases covering exact terms, semantic paraphrases, API endpoints/parameters, DB schema/relationships, architecture decisions, constraints, buried long-doc details, similar-but-distinct concepts, conflicting sources, repeated cross-doc info, multi-block synthesis, and absent-answer queries. Independently verify expected `source_block_id`s against fixture contents and mark `human_reviewed=False`. Run and record the Phase 4 lexical baseline before implementing retrieval upgrades.
2. **Core retrieval package (`backend/app/retrieval/`)**:
   - `errors.py`, `schemas.py`, `tokenizer.py` (explicitly labeled fallback estimator when `tiktoken` is not installed).
   - `chunking.py`: Parent-child chunking preserving technical structures (code, SQL, tables, API specs), heading paths, page/slide/timestamp provenance, overlap deduplication, and deterministic chunk IDs.
   - `embeddings.py`: `EmbeddingProvider` interface, `DeterministicHashEmbeddingProvider` (offline/test fallback), and `GeminiEmbeddingProvider` (REST `embedContent`/`batchEmbedContents`, L2 normalization, retries, timeouts, classified errors).
   - `reranker.py`: Replaceable `RerankerProvider` interface with deterministic lexical/structural reranker for offline use, bounded candidates, timeout, and safe fallback preserving hybrid order on failure.
   - `lexical.py`: Technical-identifier preserving tokenizer and PostgreSQL `tsquery` builder (`POST /api/v1/projects`, `user_id`, `PostgreSQL`, `JWT`, version strings).
3. **Database migration `0005_hybrid_retrieval`**:
   - `CREATE EXTENSION IF NOT EXISTS vector` (reversible on downgrade only when safe / documented).
   - Tables: `retrieval_configs`, `document_chunks` (with `parent_chunk_id`, `search_vector` GIN index, metadata filter indexes), `chunk_embeddings` (`vector` column, unique `(chunk_id, provider, model, dimensions)`), `source_indexing_jobs`.
   - Zero changes to migrations `0001`–`0004` or Phase 2 `sources`/`source_blocks`.
4. **Search & corrective retrieval (`search.py`, `service.py`)**:
   - Dense (pgvector cosine distance `<=>`), Sparse (PostgreSQL `ts_rank_cd` on `simple` config), Hybrid (Reciprocal Rank Fusion with configurable `k`), Metadata pre-filtering, Reranking, Bounded corrective retrieval with explicit `insufficient_evidence` status.
5. **APIs (`backend/app/api/retrieval.py`)**:
   - Project-scoped index, reindex, indexing status, chunk listing, retrieval query, and latest evaluation endpoint. No raw embedding vectors exposed.
6. **Phase 4 integration**:
   - Optional `retrieval_mode` on `GenerationStartRequest` (default `auto`, lexical fallback preserved).
   - Pass retrieved evidence chunks (with parent context and preserved source/block IDs) into Phase 4 knowledge extraction/section generation.
   - Record `retrieval_mode` and selected evidence summary in generation metadata/report while keeping `CanonicalDocument` `schema_version="1.0"`.
7. **Verification & docs**:
   - Unit + live PostgreSQL/pgvector Docker integration tests.
   - Full 6-mode retrieval evaluation report (per-case + aggregate).
   - Ruff check/format, Alembic current/heads/check + isolated upgrade/downgrade/upgrade.
   - Update `docs/architecture.md`, `README.md`, `TRACKER.md`, and write `docs/phase-5-verification.md`.
