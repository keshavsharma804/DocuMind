"""Live Docker integration tests for Milestone C section editing & exports.

Covers all Milestone C scenarios against real PostgreSQL 16 + Redis + Celery worker:
- Single section edit creates new immutable version, preserves unrelated sections & citations
- Section revision history, version comparison, rollback preserving history
- Stale concurrent edit rejection (409), cross-user (404) and cross-project (404) isolation
- Synchronous & background Celery export_document jobs for MD, DOCX, and PDF
- File reopening validation (Markdown parse, python-docx, PyMuPDF)
- Historical immutable version export, idempotency replay, and failed export classification
"""

from __future__ import annotations

import io
import os
import time
from uuid import uuid4

import pymupdf
import pytest
from app.core.config import get_settings
from app.main import create_app
from docx import Document
from fastapi.testclient import TestClient

from tests.auth_helpers import create_owned_project, register_and_login

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]


def _client() -> TestClient:
    settings = get_settings().model_copy(
        update={
            "auth_rate_limit_per_minute": 500,
            "gemini_api_key": None,
            "groq_api_key": None,
            "embedding_provider": "hash",
            "embedding_dimensions": 64,
        }
    )
    return TestClient(create_app(settings))


def _wait_for_job(
    client: TestClient, project_id: str, job_id: str, *, timeout_seconds: float = 30.0
) -> dict:
    deadline = time.monotonic() + timeout_seconds
    last = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/projects/{project_id}/jobs/{job_id}")
        assert resp.status_code == 200, resp.text
        last = resp.json()
        if last["status"] in {"completed", "failed", "cancelled"}:
            return last
        time.sleep(0.25)
    raise AssertionError(
        f"Job {job_id} did not finish within {timeout_seconds}s: {last}"
    )


def _seed_document(client: TestClient, project_id: str) -> tuple[str, str]:
    src = client.post(
        f"/api/v1/projects/{project_id}/sources/transcript",
        json={
            "display_name": "Architecture Notes",
            "format": "text",
            "content": (
                "The billing service uses FastAPI and PostgreSQL 16. "
                "Redis 7.4 handles asynchronous Celery job queues. "
                "Invoice IDs are immutable UUIDv4 values."
            ),
        },
    )
    assert src.status_code in (200, 201), src.text
    source_id = src.json()["source_id"]

    plan = client.post(
        f"/api/v1/projects/{project_id}/plans",
        json={
            "request_text": "Create a concise system overview from the architecture notes.",
            "source_ids": [source_id],
        },
    )
    assert plan.status_code in (200, 201), plan.text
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
    assert gen.status_code == 201, gen.text
    doc_id = gen.json()["document_id"]
    assert doc_id
    return plan_id, doc_id


def test_section_editing_versioning_isolation_and_exports():
    with _client() as client_a, _client() as client_b:
        register_and_login(client_a)
        register_and_login(client_b)
        proj_a = create_owned_project(client_a)
        proj_other = create_owned_project(client_a)

        _plan_id, doc_v1_id = _seed_document(client_a, proj_a)

        # 1. Read sections
        secs_resp = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections"
        )
        assert secs_resp.status_code == 200, secs_resp.text
        secs = secs_resp.json()["items"]
        assert len(secs) >= 2
        target = secs[0]
        untouched = secs[1]
        original_cites = list(target["citation_ids"])

        # 2. Edit one section -> creates immutable v2, preserves unrelated section & citations
        edited_text = (
            "User-curated architecture note: PostgreSQL 16 + Café résumé ≤ 120 ms."
        )
        edit_resp = client_a.patch(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections/{target['section_id']}",
            json={
                "expected_version": 1,
                "content": edited_text,
                "change_summary": "Clarify SLA and Unicode text",
            },
        )
        assert edit_resp.status_code == 200, edit_resp.text
        edit_data = edit_resp.json()
        doc_v2_id = edit_data["document_id"]
        assert doc_v2_id != doc_v1_id
        assert edit_data["previous_version"] == 1
        assert edit_data["version"] == 2
        assert edit_data["content_origin"] == "user_edited"
        assert edit_data["preserved_sections"] == len(secs) - 1
        assert edit_data["section"]["citation_ids"] == original_cites

        # Verify v1 remained immutable & v2 preserved untouched section
        v1_sec = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections/{target['section_id']}"
        ).json()
        assert v1_sec["text"] != edited_text
        v2_untouched = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/sections/{untouched['section_id']}"
        ).json()
        assert v2_untouched["text"] == untouched["text"]

        # 6. Section revision history
        revs = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/sections/{target['section_id']}/revisions"
        )
        assert revs.status_code == 200, revs.text
        rev_items = revs.json()["items"]
        assert len(rev_items) >= 2
        assert rev_items[0]["origin"] == "user_edited"
        assert rev_items[0]["document_version"] == 2

        # 7. Version comparison
        cmp_resp = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/compare",
            params={"from_document_id": doc_v1_id, "to_document_id": doc_v2_id},
        )
        assert cmp_resp.status_code == 200, cmp_resp.text
        assert cmp_resp.json()["changed_sections"] >= 1

        # 9. Stale concurrent edit rejected (409)
        stale = client_a.patch(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections/{target['section_id']}",
            json={"expected_version": 1, "content": "Conflicting stale write"},
        )
        assert stale.status_code == 409, stale.text

        # 10 & 11. Cross-user & cross-project isolation (404)
        assert (
            client_b.patch(
                f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/sections/{target['section_id']}",
                json={"expected_version": 2, "content": "Hijack"},
            ).status_code
            == 404
        )
        assert (
            client_a.patch(
                f"/api/v1/projects/{proj_other}/documents/{doc_v2_id}/sections/{target['section_id']}",
                json={"expected_version": 2, "content": "Wrong project"},
            ).status_code
            == 404
        )

        # 12, 13, 14. Synchronous exports validated by reopening MD, DOCX, PDF
        md_resp = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "md"},
        )
        assert md_resp.status_code == 200
        assert edited_text in md_resp.content.decode("utf-8")
        assert md_resp.headers["X-Document-Version"] == "2"

        docx_resp = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "docx"},
        )
        assert docx_resp.status_code == 200
        reopened_docx = Document(io.BytesIO(docx_resp.content))
        assert edited_text in "\n".join(p.text for p in reopened_docx.paragraphs)

        pdf_resp = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "pdf"},
        )
        assert pdf_resp.status_code == 200
        with pymupdf.open(stream=pdf_resp.content, filetype="pdf") as pdf_doc:
            assert pdf_doc.page_count >= 1
            pdf_text = "\n".join(p.get_text() for p in pdf_doc)
            assert "PostgreSQL 16" in pdf_text

        # 18. Export historical immutable v1 does NOT contain v2 edit
        md_v1 = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/export",
            params={"format": "md"},
        )
        assert md_v1.status_code == 200
        assert edited_text not in md_v1.content.decode("utf-8")

        # 15 & 16. Background Celery export_document job + idempotency replay
        idem = f"export-pdf-{uuid4().hex[:8]}"
        sub1 = client_a.post(
            f"/api/v1/projects/{proj_a}/jobs",
            json={
                "job_type": "export_document",
                "idempotency_key": idem,
                "payload": {"document_id": doc_v2_id, "format": "pdf"},
            },
        )
        assert sub1.status_code == 201, sub1.text
        sub2 = client_a.post(
            f"/api/v1/projects/{proj_a}/jobs",
            json={
                "job_type": "export_document",
                "idempotency_key": idem,
                "payload": {"document_id": doc_v2_id, "format": "pdf"},
            },
        )
        assert sub2.status_code == 200
        assert sub2.json()["job_id"] == sub1.json()["job_id"]

        done = _wait_for_job(client_a, proj_a, sub1.json()["job_id"])
        assert done["status"] == "completed", done
        assert done["progress_percent"] == 100
        dl_url = done["result"]["download_url"]
        dl_resp = client_a.get(dl_url)
        assert dl_resp.status_code == 200
        assert len(dl_resp.content) == done["result"]["size_bytes"]
        # Cross-user cannot download exported artifact
        assert client_b.get(dl_url).status_code == 404

        # 17. Failed export job classified cleanly
        bad_job = client_a.post(
            f"/api/v1/projects/{proj_a}/jobs",
            json={"job_type": "export_document", "payload": {"format": "pdf"}},
        )
        assert bad_job.status_code == 201
        bad_done = _wait_for_job(client_a, proj_a, bad_job.json()["job_id"])
        assert bad_done["status"] == "failed"
        assert bad_done["error_code"] == "missing_payload_field"

        # 8. Rollback preserves history (creates v3 from v1)
        rb = client_a.post(f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/rollback")
        assert rb.status_code == 201, rb.text
        assert rb.json()["version"] == 3


def test_rich_formatting_roundtrip_exports_and_validation():
    with _client() as client_a:
        register_and_login(client_a)
        proj_a = create_owned_project(client_a)
        _plan_id, doc_v1_id = _seed_document(client_a, proj_a)

        secs = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections"
        ).json()["items"]
        target = secs[0]
        # Existing plain-text CanonicalDocument 1.0 returns reconstructed Tiptap doc
        assert target["rich_content"]["type"] == "doc"

        rich_payload = {
            "type": "doc",
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {"type": "text", "text": "Summary: "},
                        {
                            "type": "text",
                            "text": "strict SLA",
                            "marks": [{"type": "bold"}],
                        },
                        {"type": "text", "text": " and "},
                        {
                            "type": "text",
                            "text": "zero drift",
                            "marks": [{"type": "italic"}],
                        },
                        {"type": "text", "text": " via "},
                        {
                            "type": "text",
                            "text": "pgvector",
                            "marks": [{"type": "code"}],
                        },
                    ],
                },
                {
                    "type": "bulletList",
                    "content": [
                        {
                            "type": "listItem",
                            "content": [
                                {
                                    "type": "paragraph",
                                    "content": [{"type": "text", "text": "Item A"}],
                                }
                            ],
                        }
                    ],
                },
                {
                    "type": "orderedList",
                    "content": [
                        {
                            "type": "listItem",
                            "content": [
                                {
                                    "type": "paragraph",
                                    "content": [{"type": "text", "text": "Step 1"}],
                                }
                            ],
                        }
                    ],
                },
                {
                    "type": "codeBlock",
                    "attrs": {"language": "sql"},
                    "content": [{"type": "text", "text": "SELECT 1;"}],
                },
            ],
        }

        # Reject unsupported HTML/script node
        bad = client_a.patch(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections/{target['section_id']}",
            json={
                "expected_version": 1,
                "rich_content": {
                    "type": "doc",
                    "content": [
                        {"type": "rawHtml", "text": "<script>alert(1)</script>"}
                    ],
                },
            },
        )
        assert bad.status_code == 422, bad.text

        # Save formatted rich_content -> v2
        saved = client_a.patch(
            f"/api/v1/projects/{proj_a}/documents/{doc_v1_id}/sections/{target['section_id']}",
            json={
                "expected_version": 1,
                "rich_content": rich_payload,
                "change_summary": "Rich formatting round-trip",
            },
        )
        assert saved.status_code == 200, saved.text
        doc_v2_id = saved.json()["document_id"]
        assert saved.json()["version"] == 2

        # Reload from PostgreSQL and assert exact structured marks/nodes survived
        reloaded = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/sections/{target['section_id']}"
        )
        assert reloaded.status_code == 200, reloaded.text
        rc = reloaded.json()["rich_content"]
        assert [n["type"] for n in rc["content"]] == [
            "paragraph",
            "bulletList",
            "orderedList",
            "codeBlock",
        ]
        inline = rc["content"][0]["content"]
        assert {
            "type": "text",
            "text": "strict SLA",
            "marks": [{"type": "bold"}],
        } in inline
        assert {
            "type": "text",
            "text": "zero drift",
            "marks": [{"type": "italic"}],
        } in inline
        assert {
            "type": "text",
            "text": "pgvector",
            "marks": [{"type": "code"}],
        } in inline

        # Verify Markdown, DOCX, PDF exports preserve formatting
        md = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "md"},
        ).content.decode("utf-8")
        assert "**strict SLA**" in md
        assert "*zero drift*" in md
        assert "`pgvector`" in md
        assert "```sql\nSELECT 1;\n```" in md

        docx_bytes = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "docx"},
        ).content
        reopened = Document(io.BytesIO(docx_bytes))
        runs = [r for p in reopened.paragraphs for r in p.runs]
        assert any(r.text == "strict SLA" and r.bold for r in runs)
        assert any(r.text == "zero drift" and r.italic for r in runs)
        assert any(r.text == "pgvector" and r.font.name == "Courier New" for r in runs)

        pdf_bytes = client_a.get(
            f"/api/v1/projects/{proj_a}/documents/{doc_v2_id}/export",
            params={"format": "pdf"},
        ).content
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
            txt = "\n".join(p.get_text() for p in pdf)
            assert "strict SLA" in txt
            assert "pgvector" in txt
            assert "SELECT 1;" in txt
