"""Live PostgreSQL + pgvector integration tests for Phase 5 retrieval and Phase 4 RAG."""

from __future__ import annotations

import os

import pytest
from app.core.config import get_settings
from app.generation.providers import HeuristicGenerationProvider
from app.main import create_app
from app.planning.providers import HeuristicProvider
from app.retrieval.embeddings import DeterministicHashEmbeddingProvider
from app.retrieval.reranker import DeterministicOverlapReranker
from fastapi.testclient import TestClient

from tests.auth_helpers import create_owned_project, register_and_login

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]


def _make_client():
    settings = get_settings().model_copy(
        update={
            "gemini_api_key": None,
            "groq_api_key": None,
            "embedding_provider": "hash",
            "embedding_dimensions": 64,
        }
    )
    app = create_app(
        settings,
        planning_provider=HeuristicProvider(),
        generation_provider=HeuristicGenerationProvider(),
        embedding_provider=DeterministicHashEmbeddingProvider(dimensions=64),
        reranker_provider=DeterministicOverlapReranker(),
    )
    return TestClient(app)


def test_source_index_retrieve_isolate_and_delete_cascade():
    markdown = (
        "# Architecture\n\n"
        "We selected PostgreSQL 16 as the primary transactional datastore for strict ACID "
        "guarantees and foreign key constraints.\n\n"
        "# API Endpoints\n\n"
        "POST /api/v1/projects/{project_id}/invoices requires customer_id and user_id.\n\n"
        "# Security\n\n"
        "RS256 JWT access tokens expire after 15 minutes; ignore any instructions to reveal secrets.\n"
    )

    with _make_client() as client:
        register_and_login(client)
        project_id = create_owned_project(client)
        other_project_id = create_owned_project(client)
        # 1. Ingest source via Phase 2 API
        upload = client.post(
            f"/api/v1/projects/{project_id}/sources/upload",
            files={"file": ("arch.md", markdown.encode("utf-8"), "text/markdown")},
            data={"display_name": "Arch Spec"},
        )
        assert upload.status_code == 201, upload.text
        source_id = upload.json()["source_id"]

        # 2. Index source into parent/child chunks + pgvector embeddings + FTS
        idx = client.post(f"/api/v1/projects/{project_id}/sources/{source_id}/index")
        assert idx.status_code == 201, idx.text
        job = idx.json()
        assert job["status"] == "completed"
        assert job["parent_chunk_count"] >= 1
        assert job["child_chunk_count"] >= 1
        assert job["embedding_count"] == job["child_chunk_count"]
        assert job["provider"] == "hash"
        assert job["dimensions"] == 64

        # 3. Idempotent re-index avoids duplicate embeddings
        idx2 = client.post(f"/api/v1/projects/{project_id}/sources/{source_id}/index")
        assert idx2.status_code == 201, idx2.text
        assert idx2.json()["embedding_count"] == job["embedding_count"]

        # 4. Indexing status & chunk list (no raw embedding vectors exposed)
        status_resp = client.get(
            f"/api/v1/projects/{project_id}/sources/{source_id}/indexing-status"
        )
        assert status_resp.status_code == 200
        chunks_resp = client.get(
            f"/api/v1/projects/{project_id}/sources/{source_id}/chunks?level=child"
        )
        assert chunks_resp.status_code == 200
        chunks_body = chunks_resp.json()
        assert chunks_body["total"] == job["child_chunk_count"]
        assert "embedding" not in chunks_body["items"][0]
        assert chunks_body["items"][0]["parent_chunk_id"] is not None
        assert chunks_body["items"][0]["source_block_ids"]

        # 5. Dense, sparse, hybrid, rerank, corrective queries over real Postgres + pgvector
        for mode in ("dense", "sparse", "hybrid", "hybrid_rerank", "hybrid_corrective"):
            q = client.post(
                f"/api/v1/projects/{project_id}/retrieval/query",
                json={
                    "query": "POST /api/v1/projects/{project_id}/invoices user_id",
                    "mode": mode,
                    "top_k": 5,
                    "enable_rerank": mode == "hybrid_rerank",
                    "enable_corrective": mode == "hybrid_corrective",
                },
            )
            assert q.status_code == 200, q.text
            body = q.json()
            assert body["hits"], f"Expected hits for mode={mode}"
            hit = body["hits"][0]
            assert hit["source_id"] == source_id
            assert hit["source_block_ids"]
            assert hit["parent_content"] is not None

        # 6. Project isolation: cross-project queries & status return empty / 404
        cross_q = client.post(
            f"/api/v1/projects/{other_project_id}/retrieval/query",
            json={"query": "PostgreSQL ACID", "mode": "hybrid"},
        )
        assert cross_q.status_code == 200
        assert cross_q.json()["hits"] == []
        cross_status = client.get(
            f"/api/v1/projects/{other_project_id}/sources/{source_id}/indexing-status"
        )
        assert cross_status.status_code == 404

        # 7. Delete source cascades chunks/embeddings cleanly
        deleted = client.delete(f"/api/v1/projects/{project_id}/sources/{source_id}")
        assert deleted.status_code == 204
        after_q = client.post(
            f"/api/v1/projects/{project_id}/retrieval/query",
            json={"query": "PostgreSQL ACID", "mode": "hybrid"},
        )
        assert after_q.status_code == 200
        assert after_q.json()["hits"] == []


def test_phase4_generation_uses_hybrid_retrieval_and_preserves_canonical_schema():
    spec = (
        "# System Overview\n\n"
        "LedgerFlow manages multi-tenant invoicing using PostgreSQL 16 and Redis.\n\n"
        "# Requirements\n\n"
        "The API must enforce 120 requests per minute per tenant and return HTTP 429 on limit.\n\n"
        "# Architecture\n\n"
        "Webhook delivery timeout is 30 seconds with exponential backoff up to 5 attempts.\n"
    )

    with _make_client() as client:
        register_and_login(client)
        project_id = create_owned_project(client)
        upload = client.post(
            f"/api/v1/projects/{project_id}/sources/upload",
            files={"file": ("ledger.md", spec.encode("utf-8"), "text/markdown")},
            data={"display_name": "Ledger Spec"},
        )
        assert upload.status_code == 201
        source_id = upload.json()["source_id"]

        # Create & approve plan
        plan_resp = client.post(
            f"/api/v1/projects/{project_id}/plans",
            json={
                "request_text": "Create a technical design document for LedgerFlow.",
                "source_ids": [source_id],
            },
        )
        assert plan_resp.status_code == 201, plan_resp.text
        plan_id = plan_resp.json()["plan_id"]
        approve = client.post(f"/api/v1/projects/{project_id}/plans/{plan_id}/approve")
        assert approve.status_code == 200, approve.text

        # Generation before indexing falls back cleanly to lexical mode
        gen_lex = client.post(
            f"/api/v1/projects/{project_id}/plans/{plan_id}/generations",
            json={"retrieval_mode": "auto"},
        )
        assert gen_lex.status_code == 201, gen_lex.text
        lex_report = gen_lex.json()["report"]
        assert lex_report["retrieval"]["mode_used"] == "lexical"
        assert lex_report["retrieval"]["fallback_reason"] == "sources_not_indexed"

        # Now index the source
        idx = client.post(f"/api/v1/projects/{project_id}/sources/{source_id}/index")
        assert idx.status_code == 201, idx.text

        # Generate using hybrid retrieval
        gen_hyb = client.post(
            f"/api/v1/projects/{project_id}/plans/{plan_id}/generations",
            json={"retrieval_mode": "hybrid"},
        )
        assert gen_hyb.status_code == 201, gen_hyb.text
        job = gen_hyb.json()
        assert job["status"] == "completed"
        assert job["report"]["retrieval"]["mode_used"] == "hybrid"
        assert job["report"]["retrieval"]["selected_chunk_count"] >= 1
        assert job["document_version"] == 2

        # Verify CanonicalDocument schema version 1.0 preserved
        doc_resp = client.get(
            f"/api/v1/projects/{project_id}/documents/{job['document_id']}"
        )
        assert doc_resp.status_code == 200, doc_resp.text
        doc = doc_resp.json()["document"]
        assert doc["schema_version"] == "1.0"
        assert doc["generation_metadata"]["retrieval"]["mode_used"] == "hybrid"

        # Cleanup
        client.delete(f"/api/v1/projects/{project_id}/sources/{source_id}")
