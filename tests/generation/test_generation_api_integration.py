from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.db import create_engine
from app.generation.models import (
    DocumentGeneration,
    GeneratedDocument,
    GeneratedSection,
    KnowledgeExtraction,
)
from app.generation.providers import HeuristicGenerationProvider
from app.ingestion.models import Source
from app.main import create_app
from app.planning.models import DocumentPlan, DocumentPlanRevision
from app.planning.providers import HeuristicProvider
from fastapi.testclient import TestClient
from sqlalchemy import delete

from tests.auth_helpers import create_owned_project, register_and_login

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]

_SOURCE_TEXT = (
    "The platform uses FastAPI services behind Nginx. PostgreSQL stores invoice "
    "records and Redis caches sessions. The API requires JWT authentication and "
    "enforces a 200 ms latency limit."
)


async def _cleanup_projects(project_ids: list[UUID]) -> None:
    engine = create_engine(get_settings())
    try:
        async with engine.begin() as connection:
            for project_id in project_ids:
                for model in (
                    GeneratedDocument,
                    GeneratedSection,
                    KnowledgeExtraction,
                    DocumentGeneration,
                    DocumentPlanRevision,
                    DocumentPlan,
                    Source,
                ):
                    await connection.execute(
                        delete(model).where(model.project_id == project_id)
                    )
    finally:
        await engine.dispose()


async def _insert_running_generation(project_id: UUID, plan_id: UUID) -> UUID:
    engine = create_engine(get_settings())
    generation_id = uuid4()
    now = datetime.now(UTC)
    options = {
        "audience": "Product and engineering teams",
        "detail_level": "standard",
        "tone": "professional",
        "language": "en",
        "document_type": "product_requirements_document",
        "output_format": "markdown",
        "citation_required": False,
        "source_grounding_required": True,
        "allow_explanations": True,
        "diagram_preference": "auto",
        "requested_diagram_types": [],
    }
    try:
        async with engine.begin() as connection:
            await connection.execute(
                DocumentGeneration.__table__.insert().values(
                    id=generation_id,
                    project_id=project_id,
                    plan_id=plan_id,
                    status="running",
                    stage="extracting_knowledge",
                    provider="heuristic",
                    model="deterministic-v2",
                    options=options,
                    progress={},
                    usage={},
                    report=None,
                    errors=[],
                    cancel_requested=False,
                    created_at=now,
                    started_at=now,
                    updated_at=now,
                )
            )
    finally:
        await engine.dispose()
    return generation_id


@pytest.fixture
def client():
    with TestClient(
        create_app(
            planning_provider=HeuristicProvider(),
            generation_provider=HeuristicGenerationProvider(),
        )
    ) as test_client:
        register_and_login(test_client)
        yield test_client


@pytest.fixture
def tracked_projects(client):
    project_ids: list[UUID] = []

    def register() -> UUID:
        project_id = UUID(create_owned_project(client))
        project_ids.append(project_id)
        return project_id

    yield register

    if project_ids:
        asyncio.run(_cleanup_projects(project_ids))


def _plans_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/plans{suffix}"


def _sources_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/sources{suffix}"


def _generations_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/generations{suffix}"


def _documents_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/documents{suffix}"


def _upload_source(client: TestClient, project_id: UUID) -> dict:
    response = client.post(
        _sources_url(project_id, "/upload"),
        files={
            "file": (
                "architecture-notes.txt",
                _SOURCE_TEXT.encode("utf-8"),
                "text/plain",
            )
        },
        data={"display_name": "Architecture Notes"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["extraction_status"] == "completed", payload
    return payload


def _create_plan(client: TestClient, project_id: UUID, source_id: UUID) -> dict:
    response = client.post(
        _plans_url(project_id),
        json={
            "request_text": (
                "Create a technical design document from these sources about "
                "the platform architecture."
            ),
            "source_ids": [str(source_id)],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_generation_lifecycle_versions_isolation_and_error_endpoints(
    client, tracked_projects
):
    project_id = tracked_projects()
    other_project_id = tracked_projects()

    source = _upload_source(client, project_id)
    plan = _create_plan(client, project_id, UUID(source["source_id"]))
    plan_id = plan["plan_id"]

    # An unapproved plan cannot start generation.
    unapproved = client.post(_plans_url(project_id, f"/{plan_id}/generations"))
    assert unapproved.status_code == 409, unapproved.text
    assert unapproved.json()["error"]["code"] == "plan_not_approved"

    approval = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert approval.status_code == 200, approval.text
    assert approval.json()["status"] == "approved"

    started = client.post(
        _plans_url(project_id, f"/{plan_id}/generations"),
        json={"allow_explanations": False},
    )
    assert started.status_code == 201, started.text
    job = started.json()
    generation_id = job["generation_id"]
    assert job["project_id"] == str(project_id)
    assert job["plan_id"] == plan_id
    assert job["status"] == "completed"
    assert job["stage"] == "completed"
    assert job["provider"] == "heuristic"
    assert job["model"] == "deterministic-v2"
    assert job["error_code"] is None
    assert job["error_message"] is None
    assert job["cancel_requested"] is False
    assert job["document_id"]
    assert job["document_version"] == 1
    assert job["options"]["allow_explanations"] is False
    assert job["options"]["document_type"] == plan["document_type"]
    assert job["progress"]["completed_sections"] == len(plan["sections"])
    assert job["progress"]["failed_sections"] == 0
    assert job["usage"]["calls"] == job["report"]["batch_count"] + len(plan["sections"])
    assert job["usage"]["total_tokens"] == (
        job["usage"]["input_tokens"] + job["usage"]["output_tokens"]
    )
    assert job["usage"]["cost_usd"] == 0
    assert job["report"]["status"] == "completed"
    assert job["report"]["validation"]["valid"] is True
    assert job["report"]["failed_sections"] == []
    assert job["report"]["skipped_section_ids"] == []
    assert job["report"]["document_id"] == job["document_id"]
    assert job["report"]["document_version"] == 1
    assert job["report"]["selected_source_ids"] == [source["source_id"]]
    assert job["errors"] == []

    fetched = client.get(_generations_url(project_id, f"/{generation_id}"))
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["generation_id"] == generation_id
    assert fetched.json()["status"] == "completed"

    listing = client.get(_generations_url(project_id))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["generation_id"] == generation_id
    assert client.get(_generations_url(project_id, "?limit=0")).status_code == 422

    sections = client.get(_generations_url(project_id, f"/{generation_id}/sections"))
    assert sections.status_code == 200, sections.text
    section_items = sections.json()["items"]
    assert sections.json()["total"] == len(plan["sections"])
    assert [item["section_id"] for item in section_items] == [
        section["section_id"] for section in plan["sections"]
    ]
    assert all(item["status"] == "validated" for item in section_items)
    first_section = section_items[0]
    assert first_section["generation_id"] == generation_id
    assert first_section["project_id"] == str(project_id)
    assert first_section["blocks"]
    assert first_section["evidence_refs"]
    assert first_section["citation_ids"]
    assert first_section["validation"]["valid"] is True
    assert first_section["metadata"]["provider"] == "heuristic"
    assert first_section["metadata"]["model"] == "deterministic-v2"

    section_detail = client.get(
        _generations_url(
            project_id, f"/{generation_id}/sections/{first_section['section_id']}"
        )
    )
    assert section_detail.status_code == 200, section_detail.text
    assert section_detail.json()["section_id"] == first_section["section_id"]
    assert section_detail.json()["blocks"] == first_section["blocks"]
    missing_section = client.get(
        _generations_url(project_id, f"/{generation_id}/sections/unknown_section")
    )
    assert missing_section.status_code == 404
    assert missing_section.json()["error"]["code"] == "section_not_found"

    knowledge = client.get(_generations_url(project_id, f"/{generation_id}/knowledge"))
    assert knowledge.status_code == 200, knowledge.text
    knowledge_body = knowledge.json()
    assert knowledge_body["generation_id"] == generation_id
    assert knowledge_body["project_id"] == str(project_id)
    assert knowledge_body["status"] == "completed"
    assert knowledge_body["provider"] == "heuristic"
    assert knowledge_body["model"] == "deterministic-v2"
    assert knowledge_body["items"]
    assert knowledge_body["batches"]
    assert all(batch["status"] == "completed" for batch in knowledge_body["batches"])
    assert knowledge_body["usage"]["calls"] == len(knowledge_body["batches"])
    assert knowledge_body["usage"]["calls"] == job["report"]["batch_count"]
    assert knowledge_body["source_block_count"] >= 1
    assert (
        knowledge_body["processed_block_count"] <= knowledge_body["source_block_count"]
    )
    assert all(
        item["item_id"] and item["item_type"] and item["claim_type"]
        for item in knowledge_body["items"]
    )
    assert any(
        ref["source_id"] == source["source_id"]
        for item in knowledge_body["items"]
        for ref in item["evidence_refs"]
    )

    errors = client.get(_generations_url(project_id, f"/{generation_id}/errors"))
    assert errors.status_code == 200, errors.text
    assert errors.json() == {"items": [], "total": 0}

    documents = client.get(_documents_url(project_id))
    assert documents.status_code == 200, documents.text
    assert documents.json()["total"] == 1
    summary = documents.json()["items"][0]
    assert summary["document_id"] == job["document_id"]
    assert summary["version"] == 1
    assert summary["status"] == "valid"
    assert summary["schema_version"] == "1.0"
    assert summary["valid"] is True
    assert summary["section_count"] == len(plan["sections"])
    filtered_documents = client.get(_documents_url(project_id, f"?plan_id={plan_id}"))
    assert filtered_documents.json()["total"] == 1
    other_plan_documents = client.get(_documents_url(project_id, f"?plan_id={uuid4()}"))
    assert other_plan_documents.json()["total"] == 0

    document = client.get(_documents_url(project_id, f"/{job['document_id']}"))
    assert document.status_code == 200, document.text
    document_body = document.json()
    assert document_body["document_id"] == job["document_id"]
    assert document_body["generation_id"] == generation_id
    assert document_body["version"] == 1
    canonical = document_body["document"]
    assert canonical["schema_version"] == "1.0"
    assert canonical["metadata"]["document_id"] == job["document_id"]
    assert canonical["metadata"]["generation_id"] == generation_id
    assert canonical["metadata"]["project_id"] == str(project_id)
    assert canonical["metadata"]["plan_id"] == plan_id
    assert canonical["metadata"]["version"] == 1
    assert canonical["generation_metadata"]["provider"] == "heuristic"
    assert canonical["generation_metadata"]["model"] == "deterministic-v2"
    assert canonical["generation_metadata"]["section_count"] == len(plan["sections"])
    assert canonical["validation"]["valid"] is True
    assert canonical["validation"]["structural_valid"] is True
    assert canonical["validation"]["schema_valid"] is True
    assert canonical["citations"]
    assert all(
        citation["source_id"] == source["source_id"]
        for citation in canonical["citations"]
    )
    assert [section["section_id"] for section in canonical["sections"]] == [
        section["section_id"] for section in plan["sections"]
    ]
    assert all(
        section["status"] == "validated" and section["blocks"]
        for section in canonical["sections"]
    )

    finished_cancel = client.post(
        _generations_url(project_id, f"/{generation_id}/cancel")
    )
    assert finished_cancel.status_code == 409, finished_cancel.text
    assert finished_cancel.json()["error"]["code"] == "generation_already_finished"

    # Every generation/document route filters by the caller-supplied project.
    assert client.get(_generations_url(other_project_id)).json()["total"] == 0
    assert client.get(_documents_url(other_project_id)).json()["total"] == 0
    assert (
        client.get(_generations_url(other_project_id, f"/{generation_id}")).status_code
        == 404
    )
    assert (
        client.get(
            _generations_url(other_project_id, f"/{generation_id}/sections")
        ).status_code
        == 404
    )
    assert (
        client.get(
            _generations_url(
                other_project_id,
                f"/{generation_id}/sections/{first_section['section_id']}",
            )
        ).status_code
        == 404
    )
    assert (
        client.get(
            _generations_url(other_project_id, f"/{generation_id}/knowledge")
        ).status_code
        == 404
    )
    assert (
        client.get(
            _generations_url(other_project_id, f"/{generation_id}/errors")
        ).status_code
        == 404
    )
    cross_cancel = client.post(
        _generations_url(other_project_id, f"/{generation_id}/cancel")
    )
    assert cross_cancel.status_code == 404
    assert cross_cancel.json()["error"]["code"] == "generation_not_found"
    cross_document = client.get(
        _documents_url(other_project_id, f"/{job['document_id']}")
    )
    assert cross_document.status_code == 404
    assert cross_document.json()["error"]["code"] == "document_not_found"
    assert (
        client.get(_generations_url(project_id, f"/{uuid4()}")).json()["error"]["code"]
        == "generation_not_found"
    )
    assert (
        client.get(_documents_url(project_id, f"/{uuid4()}")).json()["error"]["code"]
        == "document_not_found"
    )

    # Re-running generation for the same plan creates a new document version.
    second = client.post(_plans_url(project_id, f"/{plan_id}/generations"))
    assert second.status_code == 201, second.text
    second_job = second.json()
    assert second_job["status"] == "completed"
    assert second_job["generation_id"] != generation_id
    assert second_job["document_id"] != job["document_id"]
    assert second_job["document_version"] == 2
    assert client.get(_generations_url(project_id)).json()["total"] == 2
    versions = client.get(_documents_url(project_id, f"?plan_id={plan_id}")).json()
    assert versions["total"] == 2
    assert {item["version"] for item in versions["items"]} == {1, 2}
    second_document = client.get(
        _documents_url(project_id, f"/{second_job['document_id']}")
    )
    assert second_document.status_code == 200, second_document.text
    second_canonical = second_document.json()
    assert second_canonical["version"] == 2
    assert second_canonical["generation_id"] == second_job["generation_id"]
    assert second_canonical["document"]["metadata"]["version"] == 2
    assert (
        second_canonical["document"]["metadata"]["generation_id"]
        == (second_job["generation_id"])
    )
    original_document = client.get(_documents_url(project_id, f"/{job['document_id']}"))
    assert original_document.json()["version"] == 1


def test_generation_rejects_missing_selected_source(client, tracked_projects):
    project_id = tracked_projects()
    source = _upload_source(client, project_id)
    plan = _create_plan(client, project_id, UUID(source["source_id"]))
    plan_id = plan["plan_id"]
    approval = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert approval.status_code == 200, approval.text

    deleted = client.delete(_sources_url(project_id, f"/{source['source_id']}"))
    assert deleted.status_code == 204, deleted.text

    missing = client.post(_plans_url(project_id, f"/{plan_id}/generations"))
    assert missing.status_code == 409, missing.text
    assert missing.json()["error"]["code"] == "selected_source_missing"
    assert client.get(_generations_url(project_id)).json()["total"] == 0
    assert client.get(_documents_url(project_id)).json()["total"] == 0


def test_cancel_running_generation_sets_flag_and_isolates_projects(
    client, tracked_projects
):
    project_id = tracked_projects()
    other_project_id = tracked_projects()
    create_plan = client.post(
        _plans_url(project_id),
        json={
            "request_text": (
                "Create a PRD for a mobile expense tracking app for small businesses."
            )
        },
    )
    assert create_plan.status_code == 201, create_plan.text
    plan_id = create_plan.json()["plan_id"]
    generation_id = asyncio.run(_insert_running_generation(project_id, UUID(plan_id)))

    cross_cancel = client.post(
        _generations_url(other_project_id, f"/{generation_id}/cancel")
    )
    assert cross_cancel.status_code == 404
    assert cross_cancel.json()["error"]["code"] == "generation_not_found"

    cancelled = client.post(_generations_url(project_id, f"/{generation_id}/cancel"))
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["generation_id"] == str(generation_id)
    assert body["status"] == "running"
    assert body["stage"] == "extracting_knowledge"
    assert body["cancel_requested"] is True
    assert body["document_id"] is None
    assert body["document_version"] is None
    assert body["usage"]["calls"] == 0
    assert body["progress"]["stage"] == "extracting_knowledge"
    fetched = client.get(_generations_url(project_id, f"/{generation_id}"))
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["cancel_requested"] is True
