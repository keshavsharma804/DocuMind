# Phase 5 Verification Report — Hybrid Retrieval and RAG

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**API Version:** `0.5.0`  
**Migration Head:** `0005_hybrid_retrieval`  
**Decision:** `PHASE_5_ACCEPTED_WITH_LIMITATIONS`

## 1. Evaluation-First Baseline (Before Phase 5 Implementation)

Executed `app.retrieval.evaluation --baseline` over 18 synthetic technical cases (17 answerable, 1 absent; `top_k=5`; **0/18 human-reviewed**, labels verified programmatically against fixtures) before implementing chunking, embeddings, or pgvector:

- `lexical_baseline`: Recall@5 = **0.8529**, Precision@5 = **0.2118**, MRR = **0.8059**, nDCG@5 = **0.8085**, Source Coverage = **0.8529**, Absent Abstentions = **1/1**, Empty Result Rate = **0.0556**, Failure Rate = **0.0**, Avg Latency = **0.3004 ms**.
- Known lexical failure cases: `semantic_how_users_sign_in` (`0.00/0.00`), `semantic_too_many_calls` (`0.50/0.20`).

## 2. Full 6-Mode Retrieval Evaluation (Offline Deterministic Harness)

Uses `DeterministicHashEmbeddingProvider` (`128` dims, feature-hashing n-gram vectors — **not** a live neural embedding model), `DeterministicOverlapReranker`, `rrf_k=60`, `top_k=5`.

| Mode | Recall@5 | Precision@5 | MRR | nDCG@5 | SrcCov | BlkCov | Absent | Empty | Fail | Avg Cand | Avg Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `lexical_baseline` | 0.8529 | 0.2118 | 0.8059 | 0.8085 | 0.8529 | 0.8529 | 1/1 | 0.0556 | 0.0000 | 6.06 | 0.426 ms |
| `dense` (hash offline) | 0.8824 | 0.2118 | 0.8431 | 0.8353 | 0.8824 | 0.8824 | 1/1 | 0.0000 | 0.0000 | 20.00 | 1.611 ms |
| `sparse` (IDF tech-tok) | 0.8824 | 0.2118 | 0.8824 | 0.8824 | 0.8824 | 0.8824 | 1/1 | 0.0556 | 0.0000 | 7.28 | 0.440 ms |
| `hybrid` (RRF k=60) | 0.8824 | 0.2118 | 0.8529 | 0.8559 | 0.8824 | 0.8824 | 1/1 | 0.0000 | 0.0000 | 20.00 | 2.065 ms |
| `hybrid_rerank` | 0.9118 | 0.2235 | 0.8206 | 0.8364 | 0.9118 | 0.9118 | 1/1 | 0.0000 | 0.0000 | 20.00 | 5.265 ms |
| `hybrid_corrective` | 0.9412 | 0.2235 | 0.8824 | 0.8930 | 0.9412 | 0.9412 | 1/1 | 0.0000 | 0.0000 | 20.00 | 2.464 ms |

### Per-Case Recall@5 / MRR

| Case ID | Lexical | Dense | Sparse | Hybrid | Hybrid+Rerank | Hybrid+Corrective |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `exact_jwt_rs256` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `exact_user_id_column` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `semantic_how_users_sign_in` | 0.00/0.00 | 0.00/0.00 | 0.00/0.00 | 0.00/0.00 | 0.00/0.00 | 1.00/0.50 |
| `semantic_too_many_calls` | 0.50/0.20 | 0.00/0.00 | 0.00/0.00 | 0.00/0.00 | 0.50/0.20 | 0.00/0.00 |
| `api_create_invoice_params` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `api_get_invoice_isolation` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `db_fk_cascade_items` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `db_composite_index` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `arch_why_postgres` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `arch_async_pdf` | 0.00/0.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/0.25 | 1.00/1.00 |
| `constraint_upload_cap` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `buried_dr_rpo_rto` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `distinct_authz_vs_authn` | 1.00/0.50 | 1.00/0.33 | 1.00/1.00 | 1.00/0.50 | 1.00/0.50 | 1.00/0.50 |
| `distinct_cache_vs_revocation` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `conflict_webhook_timeout` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `repeated_rate_limit_sources` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `multi_block_retention_and_tax` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |
| `absent_graphql_subscription` | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 | 1.00/1.00 |

### Honest Analysis of Evaluation Results
- Offline `sparse` outperformed offline `dense` (`hash-ngram-v1`) on MRR (`0.8824` vs `0.8431`) and nDCG@5 (`0.8824` vs `0.8353`).
- `hybrid` (RRF) eliminated empty results on answerable queries compared to `lexical_baseline`, while preserving exact-identifier recall.
- `hybrid_rerank` improved Recall@5 (`0.8824 → 0.9118`) and Precision@5 (`0.2118 → 0.2235`) by recovering `semantic_too_many_calls`, but slightly lowered MRR (`0.8529 → 0.8206`) due to `arch_async_pdf`.
- `hybrid_corrective` achieved the highest Recall@5 (`0.9412`), nDCG@5 (`0.8930`), and MRR (`0.8824`) by recovering `semantic_how_users_sign_in` via bounded synonym expansion.

## 3. Verification Commands & Observed Results

- **Ruff check**: `.\.venv\Scripts\python.exe -m ruff check backend tests` → `All checks passed!`
- **Ruff format**: `.\.venv\Scripts\python.exe -m ruff format --check backend tests` → `103 files already formatted`
- **Offline pytest**: `251 passed, 16 skipped, 1 warning in 7.87s`
- **Docker build**: `docker compose --profile test build migrate backend tests` → succeeded (`documind-migrate`, `documind-backend`, `documind-tests`)
- **Docker stack**: `docker compose up -d --wait migrate backend` → `migrate` exited 0; `postgres`, `redis`, `backend`, `frontend` all healthy.
- **Alembic (live DB)**: `alembic current`/`heads` → `0005_hybrid_retrieval (head)`; `alembic check` → `No new upgrade operations detected.` (1 harmless `SAWarning: Did not recognize type 'vector'` from the dependency-free custom `PgVector` type).
- **Live Docker integration tests**: `docker compose --profile test run --rm -T tests` → **`267 passed, 0 failed, 0 skipped, 2 warnings in 8.77s`** on Linux against real PostgreSQL 16 + `pgvector` + Redis.
- **Isolated migration cycle** (`documind-migtest-p5` on port 55498, removed afterward): `upgrade head` → `0005_hybrid_retrieval (head)` → `downgrade -1` → `0004_document_generation` → `upgrade head` → `0005_hybrid_retrieval (head)` → `check` clean.
- **Health & OpenAPI**: `/api/v1/health/live` and `/ready` returned `ok` (`postgres: ok`, `redis: ok`); OpenAPI version **`0.5.0`**, **35 paths**, including all 6 Phase 5 routes:
  - `POST /api/v1/projects/{project_id}/sources/{source_id}/index`
  - `POST /api/v1/projects/{project_id}/sources/{source_id}/reindex`
  - `GET /api/v1/projects/{project_id}/sources/{source_id}/indexing-status`
  - `GET /api/v1/projects/{project_id}/sources/{source_id}/chunks`
  - `POST /api/v1/projects/{project_id}/retrieval/query`
  - `GET /api/v1/projects/{project_id}/retrieval/evaluation`

## 4. Known Limitations & Honest Scope Notes

1. **0/18 evaluation cases human-reviewed** — labels were checked programmatically against synthetic fixtures.
2. **Live Gemini embedding API verified** (updated 2026-12-23 04:43 IST — see Section 5 below). Offline evaluation still uses `DeterministicHashEmbeddingProvider` for zero-key repeatability.
3. **Groq has no native embeddings endpoint** — intentionally excluded from embedding providers.
4. **No cross-encoder model downloaded** — `DeterministicOverlapReranker` is used by default; `RerankerProvider` supports plug-in cross-encoders later.
5. **Token counting uses `tiktoken==0.14.0`** (installed in `.venv`, `backend/pyproject.toml`, `backend/requirements.lock`, and Docker images), with automatic `lru_cache` encoding and safe offline fallback to `heuristic_word_estimate` only if BPE vocabulary download fails.
6. **Corrective retrieval uses conservative bounded synonym expansion**, not an LLM query reformulator.
7. **Authentication remains unimplemented** — `project_id` isolation is query filtering only, not verified identity.
8. **Indexing runs inline inside POST** (no Celery/background worker yet), and unparameterized `vector` column avoids dimension lock-in across models but has no HNSW/IVFFlat ANN index yet (appropriate for small/medium local datasets; add a dimension-specific HNSW index when corpus size warrants it).
9. **Harmless warnings**: Starlette `httpx2` deprecation warning and SQLAlchemy `SAWarning: Did not recognize type 'vector'` during `alembic check`.

## 5. Live Gemini Embedding Verification (`gemini-embedding-001`, 768 dims)

Executed against the live Gemini `v1beta` REST API (key loaded from ignored `.env`, never printed) and against the recreated Docker `backend` container + PostgreSQL 16 `pgvector`:

- **Smoke test (`embedContent` + `batchEmbedContents`)**: `dims=768`, L2 norm `1.000000`, `single_ms=1795.8`, semantic sanity `sim_relevant=0.6946` vs `sim_irrelevant=0.5283`.
- **Live embedding latency**: 33 child chunks + 18 queries embedded in `3244.8 ms` (est `1889` tokens).
- **Live 18-case evaluation (`min_similarity=0.35`, `top_k=5`, `rrf_k=60`, 0/18 human-reviewed)**:

| Mode | Recall@5 | Precision@5 | MRR | nDCG@5 | SrcCov | Absent | Empty | Fail | Avg Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `lexical_baseline` | 0.8529 | 0.2118 | 0.8059 | 0.8085 | 0.8529 | 1/1 | 0.0556 | 0.0000 | 0.25 ms |
| `dense` (`gemini-embedding-001`) | **1.0000** | **0.2471** | **1.0000** | **1.0000** | **1.0000** | 1/1 | 0.0000 | 0.0000 | 3.68 ms |
| `sparse` (IDF tech-tok) | 0.8824 | 0.2118 | 0.8824 | 0.8824 | 0.8824 | 1/1 | 0.0556 | 0.0000 | 0.32 ms |
| `hybrid` (RRF `k=60`) | **1.0000** | **0.2471** | 0.9412 | 0.9603 | **1.0000** | 1/1 | 0.0000 | 0.0000 | 4.00 ms |
| `hybrid_rerank` (lexical overlap) | 0.9706 | 0.2353 | 0.8618 | 0.8846 | 0.9706 | 1/1 | 0.0000 | 0.0000 | 5.75 ms |
| `hybrid_corrective` | **1.0000** | **0.2471** | 0.9412 | 0.9603 | **1.0000** | 1/1 | 0.0000 | 0.0000 | 4.11 ms |

- **Honest insight**: The lightweight `DeterministicOverlapReranker` **hurt** live Gemini hybrid results (`MRR 0.9412 → 0.8618`, `nDCG 0.9603 → 0.8846`, `Recall 1.0000 → 0.9706`) because lexical overlap down-ranked paraphrased semantic matches. Keep reranking optional until a neural cross-encoder is plugged in.
- **Live Docker HTTP end-to-end check** (`http://127.0.0.1:8000/api/v1`, synthetic source deleted afterward):
  - `POST /index`: `status=completed`, `provider=gemini`, `model=gemini-embedding-001`, `dims=768`, `chunks=6` (`p=3, c=3`), `embs=3`, `duration_ms=1600`.
  - `POST /retrieval/query` (`"How long before a logged-in client must renew its credentials?"`):
    - `dense`: top hit `['Authentication']`, `dense_score=0.725866`, `sparse_score=None`, `479.6 ms`.
    - `hybrid`: top hit `['Authentication']`, `dense_score=0.725812`, `sparse_score=None`, `749.8 ms`.

