import asyncio
import os
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.db import create_engine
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


async def _cleanup_projects(project_ids):
    engine = create_engine(get_settings())
    try:
        async with engine.begin() as connection:
            for project_id in project_ids:
                await connection.execute(
                    delete(DocumentPlanRevision).where(
                        DocumentPlanRevision.project_id == project_id
                    )
                )
                await connection.execute(
                    delete(DocumentPlan).where(DocumentPlan.project_id == project_id)
                )
                await connection.execute(
                    delete(Source).where(Source.project_id == project_id)
                )
    finally:
        await engine.dispose()


@pytest.fixture
def client():
    with TestClient(create_app(planning_provider=HeuristicProvider())) as test_client:
        register_and_login(test_client)
        yield test_client


@pytest.fixture
def tracked_projects(client):
    project_ids: list[UUID] = []

    def register() -> UUID:
        project_id = UUID(create_owned_project(client))
        project_ids.append(project_id)
        return project_id

    register.project_ids = project_ids  # type: ignore[attr-defined]
    yield register
    if project_ids:
        asyncio.run(_cleanup_projects(project_ids))


def _plans_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/plans{suffix}"


def _sources_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/sources{suffix}"


def _upload_text(
    client: TestClient,
    project_id: UUID,
    *,
    filename: str,
    content: str,
    display_name: str | None = None,
) -> dict:
    data = {"display_name": display_name} if display_name else {}
    response = client.post(
        _sources_url(project_id, "/upload"),
        files={"file": (filename, content.encode("utf-8"), "text/plain")},
        data=data,
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["extraction_status"] == "completed", payload
    return payload


def test_document_types_endpoint_exposes_registry():
    with TestClient(create_app(planning_provider=HeuristicProvider())) as client:
        response = client.get("/api/v1/document-types")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["total"] == len(body["items"]) == 16
        assert set(body["task_types"]) == {
            "generate_from_prompt",
            "generate_from_sources",
            "transform_source",
            "summarize_source",
            "combine_sources",
            "technical_documentation",
            "research_report",
            "create_structured_deliverables",
        }
        identifiers = {item["identifier"] for item in body["items"]}
        assert identifiers == {
            "product_requirements_document",
            "software_architecture_document",
            "technical_design_document",
            "api_documentation",
            "database_design_document",
            "implementation_plan",
            "test_plan",
            "technical_research_report",
            "troubleshooting_guide",
            "deployment_runbook",
        }
        for item in body["items"]:
            assert item["display_name"]
            assert item["intended_audience"]
            assert item["required_sections"]
            assert item["validation_requirements"]

        detail = client.get("/api/v1/document-types/test_plan")
        assert detail.status_code == 200, detail.text
        assert detail.json()["identifier"] == "test_plan"
        unknown = client.get("/api/v1/document-types/not_a_type")
        assert unknown.status_code == 422
        assert unknown.json()["error"]["code"] == "unknown_document_type"


def test_plan_lifecycle_config_sections_approval_revisions_and_isolation(
    client, tracked_projects
):
    project_id = tracked_projects()
    other_project_id = tracked_projects()

    create_response = client.post(
        _plans_url(project_id),
        json={
            "request_text": (
                "Create a PRD for a mobile expense tracking app for small businesses."
            )
        },
    )
    assert create_response.status_code == 201, create_response.text
    plan = create_response.json()
    plan_id = plan["plan_id"]
    assert plan["project_id"] == str(project_id)
    assert plan["status"] == "draft"
    assert plan["provider"] == "heuristic"
    assert plan["model"] == "deterministic-v1"
    assert plan["task_type"] == "generate_from_prompt"
    assert plan["document_type"] == "product_requirements_document"
    assert plan["current_revision"] == 1
    assert plan["configuration"]["external_research_enabled"] is False
    assert plan["expected_output_format"] == "markdown"
    assert plan["target_audience"]
    assert plan["detail_level"] == "standard"
    required_section_ids = [
        "problem_and_objectives",
        "target_users",
        "scope",
        "functional_requirements",
        "success_metrics",
        "constraints_and_assumptions",
    ]
    assert [section["section_id"] for section in plan["sections"]] == (
        required_section_ids
    )
    assert any(
        item["item_id"] == "missing_success_metrics"
        for item in plan["missing_information"]
    )
    assert any(
        item["origin"] == "configuration_default" for item in plan["assumptions"]
    )
    assert plan["information_provenance"]["user_supplied"]
    assert plan["suggested_diagrams"]
    assert all(
        diagram["origin"] == "auto_suggested" for diagram in plan["suggested_diagrams"]
    )

    listing = client.get(_plans_url(project_id))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["plan_id"] == plan_id
    assert client.get(_plans_url(project_id, "?limit=1&offset=0")).status_code == 200
    assert client.get(_plans_url(project_id, "?limit=0")).status_code == 422

    detail = client.get(_plans_url(project_id, f"/{plan_id}"))
    assert detail.status_code == 200, detail.text
    assert detail.json()["plan_id"] == plan_id

    validation = client.get(_plans_url(project_id, f"/{plan_id}/validation"))
    assert validation.status_code == 200, validation.text
    validation_body = validation.json()
    assert validation_body["plan_id"] == plan_id
    assert validation_body["valid"] is True
    assert validation_body["errors"] == []
    assert validation_body["warnings"]

    config_response = client.patch(
        _plans_url(project_id, f"/{plan_id}/config"),
        json={
            "audience": "Product leadership",
            "detail_level": "detailed",
            "output_format": "html",
            "citation_required": True,
            "diagram_preference": "requested",
            "requested_diagram_types": ["er"],
            "external_research_enabled": True,
        },
    )
    assert config_response.status_code == 200, config_response.text
    config_plan = config_response.json()
    assert config_plan["current_revision"] == 2
    assert config_plan["target_audience"] == "Product leadership"
    assert config_plan["detail_level"] == "detailed"
    assert config_plan["expected_output_format"] == "html"
    assert config_plan["configuration"]["citation_required"] is True
    assert config_plan["configuration"]["diagram_preference"] == "requested"
    assert config_plan["configuration"]["external_research_enabled"] is True
    assert [
        diagram["diagram_type"] for diagram in config_plan["suggested_diagrams"]
    ] == ["er"]
    assert config_plan["suggested_diagrams"][0]["origin"] == "user_requested"
    assert any(
        item["item_id"] == "missing_external_research_not_performed"
        for item in config_plan["missing_information"]
    )
    validation_after_config = client.get(
        _plans_url(project_id, f"/{plan_id}/validation")
    ).json()
    assert validation_after_config["valid"] is True
    assert any(
        issue["code"] == "external_research_not_implemented"
        for issue in validation_after_config["warnings"]
    )

    edited_sections = list(config_plan["sections"])
    edited_sections[0] = {
        **edited_sections[0],
        "title": "Problem and Measurable Objectives",
    }
    edited_sections.append(
        {
            "section_id": "launch_checklist",
            "title": "Launch Checklist",
            "description": "Additional launch readiness checklist for reviewers.",
            "required": False,
            "required_content": ["Checklist items"],
            "expected_content_types": ["bulleted_list"],
            "source_references": [],
        }
    )
    sections_response = client.patch(
        _plans_url(project_id, f"/{plan_id}/sections"),
        json={
            "sections": edited_sections,
            "title": "Edited Expense Tracker PRD",
            "executive_summary": "Edited executive summary for the expense tracker plan.",
        },
    )
    assert sections_response.status_code == 200, sections_response.text
    sections_plan = sections_response.json()
    assert sections_plan["current_revision"] == 3
    assert sections_plan["title"] == "Edited Expense Tracker PRD"
    assert sections_plan["executive_summary"].startswith("Edited executive summary")
    assert sections_plan["sections"][0]["title"] == "Problem and Measurable Objectives"
    assert sections_plan["sections"][-1]["section_id"] == "launch_checklist"
    assert sections_plan["status"] == "draft"

    approve_response = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert approve_response.status_code == 200, approve_response.text
    approved_plan = approve_response.json()
    assert approved_plan["status"] == "approved"
    assert approved_plan["current_revision"] == 4

    revisions = client.get(_plans_url(project_id, f"/{plan_id}/revisions"))
    assert revisions.status_code == 200, revisions.text
    revisions_body = revisions.json()
    assert revisions_body["total"] == 4
    assert [item["revision_number"] for item in revisions_body["items"]] == [1, 2, 3, 4]
    assert [item["action"] for item in revisions_body["items"]] == [
        "created",
        "config_updated",
        "sections_updated",
        "approved",
    ]
    assert revisions_body["items"][0]["snapshot"]["current_revision"] == 1
    assert revisions_body["items"][-1]["snapshot"]["status"] == "approved"
    assert all(
        item["snapshot"]["project_id"] == str(project_id)
        for item in revisions_body["items"]
    )

    approved_edit = client.patch(
        _plans_url(project_id, f"/{plan_id}/config"),
        json={"tone": "concise"},
    )
    assert approved_edit.status_code == 409
    assert approved_edit.json()["error"]["code"] == "plan_approved"
    approved_sections_edit = client.patch(
        _plans_url(project_id, f"/{plan_id}/sections"),
        json={"sections": edited_sections},
    )
    assert approved_sections_edit.status_code == 409
    assert approved_sections_edit.json()["error"]["code"] == "plan_approved"
    second_approval = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert second_approval.status_code == 409
    assert second_approval.json()["error"]["code"] == "plan_already_approved"

    # Project isolation: every route filters by the caller-supplied project_id.
    assert client.get(_plans_url(other_project_id)).json()["total"] == 0
    cross_get = client.get(_plans_url(other_project_id, f"/{plan_id}"))
    assert cross_get.status_code == 404
    assert cross_get.json()["error"]["code"] == "plan_not_found"
    assert (
        client.get(_plans_url(other_project_id, f"/{plan_id}/validation")).status_code
        == 404
    )
    assert (
        client.get(_plans_url(other_project_id, f"/{plan_id}/revisions")).status_code
        == 404
    )
    cross_patch = client.patch(
        _plans_url(other_project_id, f"/{plan_id}/config"),
        json={"tone": "concise"},
    )
    assert cross_patch.status_code == 404
    assert cross_patch.json()["error"]["code"] == "plan_not_found"
    cross_approve = client.post(_plans_url(other_project_id, f"/{plan_id}/approve"))
    assert cross_approve.status_code == 404
    assert cross_approve.json()["error"]["code"] == "plan_not_found"

    unknown_plan = client.get(_plans_url(project_id, f"/{uuid4()}"))
    assert unknown_plan.status_code == 404
    assert unknown_plan.json()["error"]["code"] == "plan_not_found"


def test_validation_errors_block_approval_until_sections_are_restored(
    client, tracked_projects
):
    project_id = tracked_projects()
    create_response = client.post(
        _plans_url(project_id),
        json={
            "request_text": (
                "Create a PRD for a mobile expense tracking app for small businesses."
            )
        },
    )
    assert create_response.status_code == 201, create_response.text
    plan = create_response.json()
    plan_id = plan["plan_id"]
    original_sections = plan["sections"]

    broken_sections = [
        section for section in original_sections if section["section_id"] != "scope"
    ]
    patch_response = client.patch(
        _plans_url(project_id, f"/{plan_id}/sections"),
        json={"sections": broken_sections},
    )
    assert patch_response.status_code == 200, patch_response.text
    assert patch_response.json()["current_revision"] == 2

    validation = client.get(_plans_url(project_id, f"/{plan_id}/validation"))
    assert validation.status_code == 200
    body = validation.json()
    assert body["valid"] is False
    assert any(
        issue["code"] == "missing_required_section" and issue["section_id"] == "scope"
        for issue in body["errors"]
    )
    approve_response = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert approve_response.status_code == 422
    assert approve_response.json()["error"]["code"] == "plan_validation_failed"
    still_draft = client.get(_plans_url(project_id, f"/{plan_id}")).json()
    assert still_draft["status"] == "draft"
    assert still_draft["current_revision"] == 2

    restore_response = client.patch(
        _plans_url(project_id, f"/{plan_id}/sections"),
        json={"sections": original_sections},
    )
    assert restore_response.status_code == 200, restore_response.text
    approvals = client.post(_plans_url(project_id, f"/{plan_id}/approve"))
    assert approvals.status_code == 200, approvals.text
    assert approvals.json()["status"] == "approved"
    assert approvals.json()["current_revision"] == 4


def test_source_selection_provenance_and_cross_project_isolation(
    client, tracked_projects
):
    project_a = tracked_projects()
    project_b = tracked_projects()
    billing_text = (
        "Billing data model defines invoice and payment records. "
        "Interface contract exposes billing API endpoints. "
        "Validation test plan covers migration checks."
    )
    handbook_text = "Employee handbook describes vacation policy and office snacks."
    other_text = "Unrelated roadmap notes about marketing events."

    billing = _upload_text(
        client,
        project_a,
        filename="billing-design.txt",
        content=billing_text,
        display_name="Billing Data Model Design",
    )
    handbook = _upload_text(
        client,
        project_a,
        filename="handbook.txt",
        content=handbook_text,
        display_name="Employee Handbook",
    )
    project_b_source = _upload_text(
        client,
        project_b,
        filename="billing-design.txt",
        content=billing_text + " Project B variant.",
        display_name="Billing Data Model Design B",
    )
    _upload_text(
        client,
        project_b,
        filename="roadmap.txt",
        content=other_text,
        display_name="Marketing Roadmap",
    )

    explicit_response = client.post(
        _plans_url(project_a),
        json={
            "request_text": (
                "Create a technical design document from these sources about "
                "billing data model."
            ),
            "source_ids": [billing["source_id"]],
        },
    )
    assert explicit_response.status_code == 201, explicit_response.text
    explicit_plan = explicit_response.json()
    assert explicit_plan["task_type"] == "generate_from_sources"
    assert explicit_plan["document_type"] == "technical_design_document"
    selected_ids = [
        item["source_id"]
        for item in explicit_plan["source_analysis"]["selected_sources"]
    ]
    assert selected_ids == [billing["source_id"]]
    assert explicit_plan["source_analysis"]["source_types"] == ["txt"]
    block_ids = set()
    content_response = client.get(
        _sources_url(project_a, f"/{billing['source_id']}/content")
    )
    assert content_response.status_code == 200, content_response.text
    block_ids = {block["block_id"] for block in content_response.json()["blocks"]}
    assert block_ids
    refs = [
        reference
        for section in explicit_plan["sections"]
        for reference in section["source_references"]
    ]
    assert refs
    assert all(reference["source_id"] == billing["source_id"] for reference in refs)
    assert all(reference["block_id"] in block_ids for reference in refs)
    assert explicit_plan["information_provenance"]["source_supported"]
    assert all(
        fact["source_id"] == billing["source_id"] and fact["block_id"] in block_ids
        for fact in explicit_plan["information_provenance"]["source_supported"]
    )

    auto_response = client.post(
        _plans_url(project_a),
        json={
            "request_text": (
                "Create a technical design document from these sources about "
                "billing data model."
            )
        },
    )
    assert auto_response.status_code == 201, auto_response.text
    auto_plan = auto_response.json()
    auto_selected_ids = [
        item["source_id"] for item in auto_plan["source_analysis"]["selected_sources"]
    ]
    assert set(auto_selected_ids) == {billing["source_id"], handbook["source_id"]}
    auto_refs = [
        reference
        for section in auto_plan["sections"]
        for reference in section["source_references"]
    ]
    assert auto_refs
    assert all(reference["source_id"] in auto_selected_ids for reference in auto_refs)

    repeat_response = client.post(
        _plans_url(project_a),
        json={
            "request_text": (
                "Create a technical design document from these sources about "
                "billing data model."
            )
        },
    )
    assert repeat_response.status_code == 201, repeat_response.text
    repeat_plan = repeat_response.json()
    assert repeat_plan["plan_id"] != auto_plan["plan_id"]
    for field in (
        "task_type",
        "document_type",
        "title",
        "executive_summary",
        "sections",
        "suggested_diagrams",
        "missing_information",
        "assumptions",
        "information_provenance",
        "source_analysis",
        "configuration",
    ):
        assert repeat_plan[field] == auto_plan[field], field
    assert repeat_plan["provider"] == auto_plan["provider"] == "heuristic"

    cross_source = client.post(
        _plans_url(project_a),
        json={
            "request_text": "Create a technical design document from these sources.",
            "source_ids": [project_b_source["source_id"]],
        },
    )
    assert cross_source.status_code == 404
    assert cross_source.json()["error"]["code"] == "source_not_found"
    missing_source = client.post(
        _plans_url(project_a),
        json={
            "request_text": "Create a technical design document from these sources.",
            "source_ids": [str(uuid4())],
        },
    )
    assert missing_source.status_code == 404
    assert missing_source.json()["error"]["code"] == "source_not_found"

    insufficient = client.post(
        _plans_url(project_a),
        json={
            "request_text": (
                "Summarize the attached PDF into a technical design document."
            ),
            "source_ids": [],
        },
    )
    assert insufficient.status_code == 201, insufficient.text
    insufficient_plan = insufficient.json()
    assert insufficient_plan["status"] == "needs_clarification"
    assert any(
        item["item_id"] == "missing_source_material" and item["blocking"] is True
        for item in insufficient_plan["missing_information"]
    )
    assert insufficient_plan["clarification_questions"]
    insufficient_approve = client.post(
        _plans_url(project_a, f"/{insufficient_plan['plan_id']}/approve")
    )
    assert insufficient_approve.status_code == 422
    assert insufficient_approve.json()["error"]["code"] == "plan_validation_failed"
