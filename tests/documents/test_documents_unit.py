"""Offline unit tests for Milestone C section editing helpers & MD/DOCX/PDF exports.

Validates exported files by actually reopening and parsing them:
- Markdown: UTF-8 text parse & structural checks
- DOCX: reopened with python-docx
- PDF: reopened with PyMuPDF (page count, extracted text, headings, Unicode)
"""

from __future__ import annotations

import io
from uuid import uuid4

import pymupdf
from app.documents.service import merge_preserved_user_edited_sections
from app.exports.docx import render_document_docx
from app.exports.markdown import render_document_markdown
from app.exports.pdf import render_document_pdf
from app.exports.storage import cleanup_expired_exports, save_export_artifact
from docx import Document


def _sample_doc() -> dict:
    return {
        "schema_version": "1.0",
        "title": "Billing Platform Architecture",
        "document_type": "system_architecture_document",
        "summary": "Core architecture covering PostgreSQL storage, Redis queues, and APIs.",
        "sections": [
            {
                "section_id": "sec_overview",
                "order_index": 0,
                "title": "1. System Overview",
                "metadata": {"content_origin": "ai_generated"},
                "blocks": [
                    {
                        "block_type": "paragraph",
                        "text": "DocuMind processes requests with FastAPI & PostgreSQL 16.",
                        "citation_ids": ["cite_1111222233334444"],
                    },
                    {
                        "block_type": "list",
                        "ordered": False,
                        "items": ["ACID transactions", "pgvector cosine search"],
                    },
                ],
            },
            {
                "section_id": "sec_schema",
                "order_index": 1,
                "title": "2. Data Model & Unicode Notes",
                "metadata": {"content_origin": "user_edited"},
                "blocks": [
                    {
                        "block_type": "paragraph",
                        "text": "Café résumé — latency ≤ 120 ms, budget €500, arrows → ←.",
                    },
                    {
                        "block_type": "table",
                        "headers": ["Table", "Purpose"],
                        "rows": [
                            ["users", "Registered accounts"],
                            ["generated_documents", "Immutable versions"],
                        ],
                    },
                    {
                        "block_type": "code",
                        "language": "sql",
                        "code": "SELECT id, version FROM generated_documents WHERE version >= 1;",
                    },
                ],
            },
            {
                "section_id": "sec_empty",
                "order_index": 2,
                "title": "3. Open Questions",
                "blocks": [],
            },
        ],
        "citations": [
            {
                "citation_id": "cite_1111222233334444",
                "locator": "architecture.md §2",
                "excerpt": "PostgreSQL 16 provides relational and vector persistence.",
            }
        ],
    }


def test_markdown_export_preserves_structure_unicode_and_citations():
    raw = render_document_markdown(
        doc_payload=_sample_doc(),
        title="Billing Platform Architecture",
        document_type="system_architecture_document",
        version=2,
    )
    md = raw.decode("utf-8")
    assert "# Billing Platform Architecture" in md
    assert "**Version:** v2" in md
    assert "## 1. System Overview" in md
    assert "*Edited by user*" in md
    assert "- ACID transactions" in md
    assert "| users | Registered accounts |" in md
    assert "```sql" in md
    assert "Café résumé — latency ≤ 120 ms, budget €500" in md
    assert "*(No content)*" in md
    assert "cite_1111222233334444" in md


def test_docx_export_reopens_with_python_docx_and_preserves_content():
    raw = render_document_docx(
        doc_payload=_sample_doc(),
        title="Billing Platform Architecture",
        document_type="system_architecture_document",
        version=2,
    )
    reopened = Document(io.BytesIO(raw))
    full_text = "\n".join(p.text for p in reopened.paragraphs)
    assert "Billing Platform Architecture" in full_text
    assert "1. System Overview" in full_text
    assert "Edited by user" in full_text
    assert "Café résumé — latency ≤ 120 ms, budget €500" in full_text
    assert "SELECT id, version FROM generated_documents" in full_text
    assert "cite_1111222233334444" in full_text
    assert len(reopened.tables) == 1
    assert reopened.tables[0].rows[1].cells[0].text == "users"


def test_pdf_export_reopens_with_pymupdf_and_handles_unicode_and_large_docs():
    raw = render_document_pdf(
        doc_payload=_sample_doc(),
        title="Billing Platform Architecture",
        document_type="system_architecture_document",
        version=2,
    )
    pdf = pymupdf.open(stream=raw, filetype="pdf")
    try:
        assert pdf.page_count >= 1
        extracted = "\n".join(page.get_text() for page in pdf)
        assert "Billing Platform Architecture" in extracted
        assert "1. System Overview" in extracted
        assert "2. Data Model" in extracted
        assert "ACID transactions" in extracted
        assert "generated_documents" in extracted
        assert "cite_1111222233334444" in extracted
        assert "Café" in extracted
    finally:
        pdf.close()

    # Large multi-page document with long table
    large_doc = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": f"sec_{i}",
                "title": f"Section {i} — Extended Spec",
                "blocks": [
                    {
                        "block_type": "paragraph",
                        "text": f"Paragraph {i}: "
                        + ("Deterministic technical content. " * 25),
                    },
                    {
                        "block_type": "table",
                        "headers": ["Key", "Value"],
                        "rows": [[f"item_{i}_{r}", f"value_{r}"] for r in range(8)],
                    },
                ],
            }
            for i in range(6)
        ],
    }
    large_pdf_bytes = render_document_pdf(
        doc_payload=large_doc,
        title="Large Spec",
        document_type="technical_design_document",
        version=1,
    )
    large_pdf = pymupdf.open(stream=large_pdf_bytes, filetype="pdf")
    try:
        assert large_pdf.page_count >= 2
        text = "\n".join(p.get_text() for p in large_pdf)
        assert "Section 0 — Extended Spec" in text
        assert "Section 5 — Extended Spec" in text
    finally:
        large_pdf.close()


def test_empty_document_exports_all_formats_cleanly():
    empty = {"schema_version": "1.0", "sections": []}
    md = render_document_markdown(
        doc_payload=empty, title="Empty", document_type="notes", version=1
    ).decode("utf-8")
    assert "# Empty" in md

    docx_bytes = render_document_docx(
        doc_payload=empty, title="Empty", document_type="notes", version=1
    )
    assert Document(io.BytesIO(docx_bytes)).paragraphs[0].text == "Empty"

    pdf_bytes = render_document_pdf(
        doc_payload=empty, title="Empty", document_type="notes", version=1
    )
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        assert doc.page_count == 1
        assert "Empty" in doc[0].get_text()


def test_merge_preserved_user_edited_sections_keeps_manual_edits():
    prev = {
        "sections": [
            {
                "section_id": "sec_a",
                "title": "A",
                "metadata": {"content_origin": "ai_generated"},
                "blocks": [{"block_type": "paragraph", "text": "old AI"}],
            },
            {
                "section_id": "sec_b",
                "title": "B",
                "metadata": {"content_origin": "user_edited"},
                "blocks": [{"block_type": "paragraph", "text": "human curated text"}],
                "citation_ids": ["cite_aaaa1111bbbb2222"],
            },
        ]
    }
    fresh = {
        "sections": [
            {
                "section_id": "sec_a",
                "title": "A",
                "metadata": {"content_origin": "ai_generated"},
                "blocks": [{"block_type": "paragraph", "text": "new AI"}],
            },
            {
                "section_id": "sec_b",
                "title": "B",
                "metadata": {"content_origin": "ai_generated"},
                "blocks": [{"block_type": "paragraph", "text": "regenerated AI"}],
            },
        ]
    }
    merged, preserved = merge_preserved_user_edited_sections(
        previous_doc_payload=prev, new_doc_payload=fresh
    )
    assert preserved == ["sec_b"]
    assert merged["sections"][0]["blocks"][0]["text"] == "new AI"
    assert merged["sections"][1]["blocks"][0]["text"] == "human curated text"
    assert merged["sections"][1]["citation_ids"] == ["cite_aaaa1111bbbb2222"]


def test_export_storage_save_and_ttl_cleanup(tmp_path):
    from app.core.config import Settings

    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        exports_storage_dir=str(tmp_path),
        exports_ttl_hours=1,
    )
    meta = save_export_artifact(
        settings,
        project_id=uuid4(),
        document_id=uuid4(),
        document_version=1,
        fmt="md",
        filename="sample-v1.md",
        media_type="text/markdown; charset=utf-8",
        content=b"# Hello",
    )
    assert meta["size_bytes"] == 7
    assert len(str(meta["sha256"])) == 64
    assert cleanup_expired_exports(settings) == 0
