"""Live PostgreSQL integration tests for Phase 6 document intelligence and versioning."""

from __future__ import annotations

import os

import pytest
from app.core.config import get_settings
from app.generation.providers import HeuristicGenerationProvider
from app.main import create_app
from app.planning.providers import HeuristicProvider
from app.retrieval.embeddings import DeterministicHashEmbeddingProvider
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
    )
    return TestClient(app)


def test_knowledge_traceability_consistency_impact_proposal_and_rollback():
    with _make_client() as client:
        register_and_login(client)
        project_id = create_owned_project(client)
        other_project_id = create_owned_project(client)
        # 1. Create knowledge entities & relationships
        r1 = client.post(
            f"/api/v1/projects/{project_id}/knowledge/entities",
            json={
                "entity_type": "requirement",
                "name": "REQ-1 Async Jobs",
                "description": "Use async queue",
            },
        )
        assert r1.status_code == 201, r1.text
        r1_id = r1.json()["entity_id"]

        api1 = client.post(
            f"/api/v1/projects/{project_id}/knowledge/entities",
            json={
                "entity_type": "api_endpoint",
                "name": "GET /api/v1/jobs",
                "attributes": {"method": "GET", "path": "/api/v1/jobs"},
            },
        )
        api2 = client.post(
            f"/api/v1/projects/{project_id}/knowledge/entities",
            json={
                "entity_type": "api_endpoint",
                "name": "POST /api/v1/jobs",
                "attributes": {"method": "POST", "path": "/api/v1/jobs"},
            },
        )
        assert api1.status_code == 201 and api2.status_code == 201

        rel = client.post(
            f"/api/v1/projects/{project_id}/knowledge/relationships",
            json={
                "from_entity_id": api1.json()["entity_id"],
                "to_entity_id": r1_id,
                "relationship_type": "implements",
                "origin": "declared",
            },
        )
        assert rel.status_code == 201, rel.text

        # 2. Project isolation check
        assert (
            client.get(f"/api/v1/projects/{other_project_id}/knowledge/entities").json()
            == []
        )

        # 3. Traceability & consistency
        tr = client.get(f"/api/v1/projects/{project_id}/traceability")
        assert tr.status_code == 200
        assert tr.json()["total_requirements"] == 1

        findings = client.post(f"/api/v1/projects/{project_id}/consistency/analyze")
        assert findings.status_code == 200
        assert any(f["category"] == "contradiction" for f in findings.json())
        fid = findings.json()[0]["finding_id"]
        upd = client.patch(
            f"/api/v1/projects/{project_id}/consistency/findings/{fid}",
            json={"status": "acknowledged"},
        )
        assert upd.status_code == 200 and upd.json()["status"] == "acknowledged"

        # 4. Ingest -> plan -> approve -> generate v1 -> change -> impact -> proposal -> approve v2 -> compare -> rollback v3
        spec = "# Overview\n\nSynchronous job execution.\n\n# Security\n\nRBAC protects routes.\n"
        up = client.post(
            f"/api/v1/projects/{project_id}/sources/upload",
            files={"file": ("jobs.md", spec.encode("utf-8"), "text/markdown")},
            data={"display_name": "Jobs Spec"},
        )
        assert up.status_code == 201
        source_id = up.json()["source_id"]

        plan = client.post(
            f"/api/v1/projects/{project_id}/plans",
            json={
                "request_text": "Create a technical design document for jobs.",
                "source_ids": [source_id],
            },
        )
        assert plan.status_code == 201
        plan_id = plan.json()["plan_id"]
        assert (
            client.post(
                f"/api/v1/projects/{project_id}/plans/{plan_id}/approve"
            ).status_code
            == 200
        )

        gen = client.post(
            f"/api/v1/projects/{project_id}/plans/{plan_id}/generations",
            json={"retrieval_mode": "lexical"},
        )
        assert gen.status_code == 201
        doc_v1_id = gen.json()["document_id"]
        doc_v1 = client.get(
            f"/api/v1/projects/{project_id}/documents/{doc_v1_id}"
        ).json()["document"]
        first_sec = doc_v1["sections"][0]["section_id"]

        # Register source change
        chg = client.post(
            f"/api/v1/projects/{project_id}/changes",
            json={
                "source_id": source_id,
                "new_content": "Asynchronous job execution via queue.",
            },
        )
        assert chg.status_code == 201 and chg.json()["meaningful"] is True

        # Impact analysis
        imp = client.post(
            f"/api/v1/projects/{project_id}/impact/analyze",
            json={"change_id": chg.json()["change_id"], "root_entity_ids": [r1_id]},
        )
        assert imp.status_code == 201

        # Generate selective proposal for first section only
        props = client.post(
            f"/api/v1/projects/{project_id}/proposals/generate",
            json={
                "document_id": doc_v1_id,
                "impact_report_id": imp.json()["report_id"],
                "section_ids": [first_sec],
                "reason": "Switch job processing description to async",
            },
        )
        assert props.status_code == 201
        prop_id = props.json()[0]["proposal_id"]

        # Approve creates v2 immutably
        app_resp = client.post(
            f"/api/v1/projects/{project_id}/proposals/{prop_id}/approve",
            json={"note": "Looks good"},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["resulting_document_version"] == 2

        docs = client.get(
            f"/api/v1/projects/{project_id}/documents?plan_id={plan_id}"
        ).json()["items"]
        doc_v2_id = next(d["document_id"] for d in docs if d["version"] == 2)

        # Compare v1 vs v2
        cmp_resp = client.get(
            f"/api/v1/projects/{project_id}/documents/compare",
            params={"from_document_id": doc_v1_id, "to_document_id": doc_v2_id},
        )
        assert cmp_resp.status_code == 200
        assert cmp_resp.json()["changed_sections"] == 1

        # Rollback creates v3 safely
        rb = client.post(
            f"/api/v1/projects/{project_id}/documents/{doc_v1_id}/rollback"
        )
        assert rb.status_code == 201
        assert rb.json()["version"] == 3
        assert rb.json()["schema_version"] == "1.0"

        # Evaluation endpoint
        ev = client.get(f"/api/v1/projects/{project_id}/intelligence/evaluation")
        assert ev.status_code == 200
        assert ev.json()["passed_scenarios"] == 10
