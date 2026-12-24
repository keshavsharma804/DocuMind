"""Offline unit tests for Milestone C formatting-preserving Tiptap JSON codec & exports."""

from __future__ import annotations

import io
from typing import Any

import pymupdf
import pytest
from app.documents.richtext import (
    RichDocument,
    blocks_to_tiptap_doc,
    tiptap_doc_to_canonical_blocks,
    tiptap_doc_to_plain_text,
)
from app.documents.schemas import SectionEditRequest
from app.documents.service import merge_preserved_user_edited_sections
from app.exports.docx import render_document_docx
from app.exports.markdown import render_document_markdown
from app.exports.pdf import render_document_pdf
from docx import Document
from pydantic import ValidationError


def _cell_text(cell_content: Any) -> str:
    """Extract plain text from canonical cell content (list of content dicts)."""
    if isinstance(cell_content, str):
        return cell_content
    if isinstance(cell_content, list):
        parts = []
        for entry in cell_content:
            if isinstance(entry, dict):
                runs = entry.get("runs") or []
                for r in runs:
                    parts.append(str(r.get("text", "")))
        return " ".join(parts)
    return str(cell_content)


def _mixed_rich_doc() -> dict:
    return {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Intro with "},
                    {"type": "text", "text": "bold", "marks": [{"type": "bold"}]},
                    {"type": "text", "text": ", "},
                    {"type": "text", "text": "italic", "marks": [{"type": "italic"}]},
                    {"type": "text", "text": ", and "},
                    {
                        "type": "text",
                        "text": "inline_code()",
                        "marks": [{"type": "code"}],
                    },
                    {"type": "text", "text": "."},
                ],
            },
            {"type": "paragraph"},
            {
                "type": "bulletList",
                "content": [
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Alpha",
                                        "marks": [{"type": "bold"}],
                                    },
                                    {"type": "text", "text": " bullet"},
                                ],
                            }
                        ],
                    },
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": "Beta bullet"}],
                            }
                        ],
                    },
                ],
            },
            {
                "type": "orderedList",
                "attrs": {"start": 1},
                "content": [
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": "First step"}],
                            }
                        ],
                    },
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [
                                    {"type": "text", "text": "Run "},
                                    {
                                        "type": "text",
                                        "text": "alembic upgrade",
                                        "marks": [{"type": "code"}],
                                    },
                                ],
                            }
                        ],
                    },
                ],
            },
            {
                "type": "codeBlock",
                "attrs": {"language": "sql"},
                "content": [{"type": "text", "text": "SELECT id FROM documents;"}],
            },
        ],
    }


def test_roundtrip_mixed_formatting_through_canonical_blocks():
    parsed = RichDocument.model_validate(_mixed_rich_doc())
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[{"source_id": "s1", "block_id": "b1"}],
        preserved_citations=["cite_1234567890abcdef"],
        existing_blocks=[],
    )
    assert [b["block_type"] for b in blocks] == [
        "paragraph",
        "paragraph",
        "bullet_list",
        "numbered_list",
        "code_block",
    ]
    assert blocks[0]["citation_ids"] == ["cite_1234567890abcdef"]
    assert blocks[1]["metadata"]["empty_paragraph"] is True

    reconstructed = blocks_to_tiptap_doc(blocks)
    assert reconstructed["type"] == "doc"
    node_types = [n["type"] for n in reconstructed["content"]]
    assert node_types == [
        "paragraph",
        "paragraph",
        "bulletList",
        "orderedList",
        "codeBlock",
    ]

    # Check inline marks preserved verbatim on first paragraph
    inline = reconstructed["content"][0]["content"]
    assert {"type": "text", "text": "bold", "marks": [{"type": "bold"}]} in inline
    assert {"type": "text", "text": "italic", "marks": [{"type": "italic"}]} in inline
    assert {
        "type": "text",
        "text": "inline_code()",
        "marks": [{"type": "code"}],
    } in inline
    assert reconstructed["content"][4]["attrs"] == {"language": "sql"}

    plain = tiptap_doc_to_plain_text(parsed)
    assert (
        "bold" in plain
        and "First step" in plain
        and "SELECT id FROM documents;" in plain
    )


def test_rejects_malformed_and_unsupported_nodes_and_marks():
    # Unsupported raw HTML / script node
    with pytest.raises(ValidationError):
        RichDocument.model_validate(
            {"type": "doc", "content": [{"type": "script", "text": "alert(1)"}]}
        )

    # Unsupported mark type (e.g. arbitrary link/style)
    with pytest.raises(ValidationError):
        RichDocument.model_validate(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": "click",
                                "marks": [{"type": "link"}],
                            }
                        ],
                    }
                ],
            }
        )

    # Duplicate mark on same text node
    with pytest.raises(ValidationError):
        RichDocument.model_validate(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": "dup",
                                "marks": [{"type": "bold"}, {"type": "bold"}],
                            }
                        ],
                    }
                ],
            }
        )

    # Request missing both content and rich_content
    with pytest.raises(ValidationError):
        SectionEditRequest(expected_version=1)


def test_legacy_plain_canonical_blocks_load_into_tiptap():
    legacy_blocks = [
        {"block_type": "paragraph", "text": "Plain line 1\nLine 2"},
        {"block_type": "list", "ordered": True, "items": ["One", "Two"]},
        {"block_type": "code", "language": "python", "code": "print('hi')"},
    ]
    doc = blocks_to_tiptap_doc(legacy_blocks)
    assert doc["type"] == "doc"
    assert [n["type"] for n in doc["content"]] == [
        "paragraph",
        "orderedList",
        "codeBlock",
    ]
    assert any(n["type"] == "hardBreak" for n in doc["content"][0]["content"])


def test_exports_preserve_rich_formatting_in_md_docx_and_pdf():
    parsed = RichDocument.model_validate(_mixed_rich_doc())
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=["cite_1234567890abcdef"],
        existing_blocks=[],
    )
    payload = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": "sec_fmt",
                "title": "Formatted Section",
                "metadata": {
                    "content_origin": "user_edited",
                    "tiptap_doc": _mixed_rich_doc(),
                },
                "blocks": blocks,
            }
        ],
        "citations": [
            {
                "citation_id": "cite_1234567890abcdef",
                "locator": "spec.md §1",
                "excerpt": "Canonical formatting evidence.",
            }
        ],
    }

    # Markdown preserves **bold**, *italic*, `code`, lists, and fenced code block
    md = render_document_markdown(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    ).decode("utf-8")
    assert "**bold**" in md
    assert "*italic*" in md
    assert "`inline_code()`" in md
    assert "- **Alpha** bullet" in md
    assert "2. Run `alembic upgrade`" in md
    assert "```sql\nSELECT id FROM documents;\n```" in md
    assert "cite_1234567890abcdef" in md

    # DOCX preserves run bold, italic, and Courier New inline code
    docx_bytes = render_document_docx(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    )
    reopened = Document(io.BytesIO(docx_bytes))
    all_runs = [r for p in reopened.paragraphs for r in p.runs]
    assert any(r.text == "bold" and r.bold for r in all_runs)
    assert any(r.text == "italic" and r.italic for r in all_runs)
    assert any(
        r.text == "inline_code()" and r.font.name == "Courier New" for r in all_runs
    )
    assert any("SELECT id FROM documents;" in r.text for r in all_runs)

    # PDF reopens cleanly with PyMuPDF and preserves text + lists + code block
    pdf_bytes = render_document_pdf(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    )
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        assert pdf.page_count >= 1
        text = "\n".join(p.get_text() for p in pdf)
        assert "bold" in text
        assert "italic" in text
        assert "inline_code()" in text
        assert "Alpha bullet" in text
        assert "First step" in text
        assert "SELECT id FROM documents;" in text
        assert "cite_1234567890abcdef" in text


def test_ai_regeneration_preserves_formatted_user_edited_section():
    rich = _mixed_rich_doc()
    prev = {
        "sections": [
            {
                "section_id": "sec_edited",
                "title": "Curated",
                "metadata": {"content_origin": "user_edited", "tiptap_doc": rich},
                "blocks": tiptap_doc_to_canonical_blocks(
                    RichDocument.model_validate(rich),
                    preserved_evidence=[],
                    preserved_citations=[],
                    existing_blocks=[],
                ),
            }
        ]
    }
    fresh = {
        "sections": [
            {
                "section_id": "sec_edited",
                "title": "Regenerated",
                "metadata": {"content_origin": "ai_generated"},
                "blocks": [{"block_type": "paragraph", "text": "overwritten"}],
            }
        ]
    }
    merged, preserved = merge_preserved_user_edited_sections(
        previous_doc_payload=prev, new_doc_payload=fresh
    )
    assert preserved == ["sec_edited"]
    assert merged["sections"][0]["metadata"]["tiptap_doc"] == rich
    assert merged["sections"][0]["blocks"][2]["block_type"] == "bullet_list"


def _rich_doc_with_link_strike_table() -> dict:
    return {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Visit "},
                    {
                        "type": "text",
                        "text": "DocuMind",
                        "marks": [{"type": "link", "attrs": {"href": "https://example.com"}}],
                    },
                    {"type": "text", "text": " and "},
                    {
                        "type": "text",
                        "text": "strikethrough",
                        "marks": [{"type": "strike"}],
                    },
                    {"type": "text", "text": " here."},
                ],
            },
            {
                "type": "table",
                "content": [
                    {
                        "type": "tableHeader",
                        "content": [
                            {
                                "type": "tableCell",
                                "attrs": {"header": True},
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "Key"}],
                                    }
                                ],
                            },
                            {
                                "type": "tableCell",
                                "attrs": {"header": True},
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "Value"}],
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "type": "tableRow",
                        "content": [
                            {
                                "type": "tableCell",
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "foo"}],
                                    }
                                ],
                            },
                            {
                                "type": "tableCell",
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "bar"}],
                                    }
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    }


def _rich_doc_with_nested_lists() -> dict:
    return {
        "type": "doc",
        "content": [
            {
                "type": "bulletList",
                "content": [
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": "Top level item"}],
                            },
                            {
                                "type": "bulletList",
                                "content": [
                                    {
                                        "type": "listItem",
                                        "content": [
                                            {
                                                "type": "paragraph",
                                                "content": [{"type": "text", "text": "Nested item"}],
                                            }
                                        ],
                                    }
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    }


def test_link_and_strike_marks_roundtrip():
    parsed = RichDocument.model_validate(_rich_doc_with_link_strike_table())
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    para = blocks[0]
    assert para["block_type"] == "paragraph"
    runs = para["metadata"]["runs"]
    link_runs = [r for r in runs if any(m.get("type") == "link" for m in (r.get("marks") or []))]
    strike_runs = [r for r in runs if any(m.get("type") == "strike" for m in (r.get("marks") or []))]
    assert len(link_runs) == 1
    assert link_runs[0]["marks"][0]["href"] == "https://example.com"
    assert len(strike_runs) == 1

    reconstructed = blocks_to_tiptap_doc(blocks)
    inline = reconstructed["content"][0]["content"]
    link_marks = [n for n in inline if any(m.get("type") == "link" for m in (n.get("marks") or []))]
    assert len(link_marks) == 1
    assert link_marks[0]["marks"][0]["attrs"]["href"] == "https://example.com"


def test_unsafe_link_rejected():
    with pytest.raises(ValidationError):
        RichDocument.model_validate(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": "evil",
                                "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}],
                            }
                        ],
                    }
                ],
            }
        )

    with pytest.raises(ValidationError):
        RichDocument.model_validate(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": "evil",
                                "marks": [{"type": "link", "attrs": {"href": "data:text/html,<b>x</b>"}}],
                            }
                        ],
                    }
                ],
            }
        )


def test_table_roundtrip():
    parsed = RichDocument.model_validate(_rich_doc_with_link_strike_table())
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    table_blocks = [b for b in blocks if b["block_type"] == "table"]
    assert len(table_blocks) == 1
    # Headers are now lists of content dicts (backward-compatible change)
    header_cells = table_blocks[0]["headers"]
    assert len(header_cells) == 2
    assert _cell_text(header_cells[0]) == "Key"
    assert _cell_text(header_cells[1]) == "Value"
    row_cells = table_blocks[0]["rows"][0]
    assert len(row_cells) == 2
    assert _cell_text(row_cells[0]) == "foo"
    assert _cell_text(row_cells[1]) == "bar"

    reconstructed = blocks_to_tiptap_doc(blocks)
    table_nodes = [n for n in reconstructed["content"] if n["type"] == "table"]
    assert len(table_nodes) == 1
    header_row = table_nodes[0]["content"][0]
    assert header_row["type"] == "tableHeader"
    data_row = table_nodes[0]["content"][1]
    assert data_row["type"] == "tableRow"


def test_nested_lists_roundtrip():
    parsed = RichDocument.model_validate(_rich_doc_with_nested_lists())
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    list_blocks = [b for b in blocks if b["block_type"] == "bullet_list"]
    assert len(list_blocks) == 1
    assert len(list_blocks[0]["items"]) == 1
    # Top-level item is now a dict with text, runs, and optional nested items
    top_item = list_blocks[0]["items"][0]
    assert isinstance(top_item, dict)
    assert "Top level item" in top_item["text"]
    # Nested item is preserved
    nested_items = top_item.get("items")
    assert nested_items is not None
    assert len(nested_items) == 1
    assert "Nested item" in nested_items[0]["text"]

    reconstructed = blocks_to_tiptap_doc(blocks)
    list_nodes = [n for n in reconstructed["content"] if n["type"] == "bulletList"]
    assert len(list_nodes) == 1
    items = list_nodes[0]["content"]
    assert len(items) == 1


def test_exports_preserve_link_strike_table_nested_lists():
    rich = _rich_doc_with_link_strike_table()
    parsed = RichDocument.model_validate(rich)
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    payload = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": "sec_fmt",
                "title": "Formatted Section",
                "metadata": {
                    "content_origin": "user_edited",
                    "tiptap_doc": rich,
                },
                "blocks": blocks,
            }
        ],
        "citations": [],
    }

    md = render_document_markdown(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    ).decode("utf-8")
    assert "[DocuMind](https://example.com)" in md
    assert "~~strikethrough~~" in md
    assert "| Key | Value |" in md
    assert "| foo | bar |" in md

    docx_bytes = render_document_docx(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    )
    reopened = Document(io.BytesIO(docx_bytes))
    # Check the link text appears in the document
    docx_xml = reopened.element.xml
    assert "DocuMind" in docx_xml
    # The URL is stored in document relationships
    rels = reopened.part.rels
    targets = [str(getattr(r, "_target", "")) for r in rels.values()]
    assert "https://example.com" in targets

    pdf_bytes = render_document_pdf(
        doc_payload=payload, title="Fmt Doc", document_type="tdd", version=2
    )

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        assert pdf.page_count >= 1
        text = "\n".join(p.get_text() for p in pdf)
        assert "DocuMind" in text
        assert "strikethrough" in text
        assert "Key" in text
        assert "Value" in text
        assert "foo" in text
        assert "bar" in text

    rich_nested = _rich_doc_with_nested_lists()
    parsed_nested = RichDocument.model_validate(rich_nested)
    blocks_nested = tiptap_doc_to_canonical_blocks(
        parsed_nested,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    payload_nested = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": "sec_nested",
                "title": "Nested Lists",
                "metadata": {
                    "content_origin": "user_edited",
                    "tiptap_doc": rich_nested,
                },
                "blocks": blocks_nested,
            }
        ],
        "citations": [],
    }
    md_nested = render_document_markdown(
        doc_payload=payload_nested, title="Nested", document_type="tdd", version=1
    ).decode("utf-8")
    assert "Top level item" in md_nested
    assert "Nested item" in md_nested


def _rich_doc_mixed_nested_lists() -> dict:
    """Bullet -> numbered (start=3) -> bullet, with inline formatting inside nested items."""
    return {
        "type": "doc",
        "content": [
            {
                "type": "bulletList",
                "content": [
                    {
                        "type": "listItem",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [
                                    {"type": "text", "text": "Parent ", "marks": []},
                                    {"type": "text", "text": "bullet", "marks": [{"type": "bold"}]},
                                ],
                            },
                            {
                                "type": "orderedList",
                                "attrs": {"start": 3},
                                "content": [
                                    {
                                        "type": "listItem",
                                        "content": [
                                            {
                                                "type": "paragraph",
                                                "content": [
                                                    {
                                                        "type": "text",
                                                        "text": "Ordered child A",
                                                        "marks": [{"type": "italic"}],
                                                    }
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
                                                                "content": [
                                                                    {
                                                                        "type": "text",
                                                                        "text": "Grandchild",
                                                                        "marks": [
                                                                            {
                                                                                "type": "link",
                                                                                "attrs": {
                                                                                    "href": "https://example.org/deep"
                                                                                },
                                                                            }
                                                                        ],
                                                                    }
                                                                ],
                                                            }
                                                        ],
                                                    }
                                                ],
                                            },
                                        ],
                                    },
                                    {
                                        "type": "listItem",
                                        "content": [
                                            {
                                                "type": "paragraph",
                                                "content": [
                                                    {
                                                        "type": "text",
                                                        "text": "Ordered child B",
                                                        "marks": [{"type": "strike"}],
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }


def _rich_doc_complex_table() -> dict:
    """Table with multiple paragraphs, bold/italic/strike/link, and bullet/numbered lists in cells."""
    return {
        "type": "doc",
        "content": [
            {
                "type": "table",
                "content": [
                    {
                        "type": "tableHeader",
                        "content": [
                            {
                                "type": "tableCell",
                                "attrs": {"header": True},
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "Topic"}],
                                    }
                                ],
                            },
                            {
                                "type": "tableCell",
                                "attrs": {"header": True},
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [{"type": "text", "text": "Details"}],
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "type": "tableRow",
                        "content": [
                            {
                                "type": "tableCell",
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": "First para",
                                                "marks": [{"type": "bold"}],
                                            }
                                        ],
                                    },
                                    {
                                        "type": "paragraph",
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": "Second para ",
                                            },
                                            {
                                                "type": "text",
                                                "text": "old",
                                                "marks": [{"type": "strike"}],
                                            },
                                        ],
                                    },
                                ],
                            },
                            {
                                "type": "tableCell",
                                "content": [
                                    {
                                        "type": "paragraph",
                                        "content": [
                                            {"type": "text", "text": "See "},
                                            {
                                                "type": "text",
                                                "text": "docs",
                                                "marks": [
                                                    {
                                                        "type": "link",
                                                        "attrs": {"href": "https://example.com/docs"},
                                                    }
                                                ],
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
                                                        "content": [
                                                            {"type": "text", "text": "Cell bullet"}
                                                        ],
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                    {
                                        "type": "orderedList",
                                        "attrs": {"start": 1},
                                        "content": [
                                            {
                                                "type": "listItem",
                                                "content": [
                                                    {
                                                        "type": "paragraph",
                                                        "content": [
                                                            {
                                                                "type": "text",
                                                                "text": "Cell step",
                                                                "marks": [{"type": "italic"}],
                                                            }
                                                        ],
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                ],
                            },
                        ],
                    },
                ],
            }
        ],
    }


def test_b2_1_mixed_nested_lists_roundtrip_and_exports():
    rich = _rich_doc_mixed_nested_lists()
    parsed = RichDocument.model_validate(rich)
    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    top = blocks[0]["items"][0]
    assert top["list_type"] == "numbered_list"
    assert top["start"] == 3
    assert len(top["items"]) == 2
    assert top["items"][0]["list_type"] == "bullet_list"
    assert len(top["items"][0]["items"]) == 1

    # Reconstructed Tiptap preserves hierarchy, list types, start=3, and sibling grouping
    reconstructed = blocks_to_tiptap_doc(blocks)
    top_ul = reconstructed["content"][0]
    assert top_ul["type"] == "bulletList"
    child_ol = top_ul["content"][0]["content"][1]
    assert child_ol["type"] == "orderedList"
    assert child_ol["attrs"]["start"] == 3
    assert len(child_ol["content"]) == 2
    grandchild_ul = child_ol["content"][0]["content"][1]
    assert grandchild_ul["type"] == "bulletList"
    assert grandchild_ul["content"][0]["content"][0]["content"][0]["marks"] == [
        {"type": "link", "attrs": {"href": "https://example.org/deep"}}
    ]

    # Validate reconstructed JSON passes strict Pydantic schema
    RichDocument.model_validate(reconstructed)

    payload = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": "sec_mixed_nested",
                "title": "Mixed Nested",
                "metadata": {"content_origin": "user_edited", "tiptap_doc": rich},
                "blocks": blocks,
            }
        ],
        "citations": [],
    }

    md = render_document_markdown(
        doc_payload=payload, title="Mixed", document_type="tdd", version=1
    ).decode("utf-8")
    assert "- Parent **bullet**" in md
    assert "    3. *Ordered child A*" in md
    assert "        - [Grandchild](https://example.org/deep)" in md
    assert "    4. ~~Ordered child B~~" in md

    docx_bytes = render_document_docx(
        doc_payload=payload, title="Mixed", document_type="tdd", version=1
    )
    reopened = Document(io.BytesIO(docx_bytes))
    rels = [str(getattr(r, "_target", "")) for r in reopened.part.rels.values()]
    assert "https://example.org/deep" in rels
    assert any(p.text == "Ordered child A" and p.style.name == "List Number" for p in reopened.paragraphs)
    assert any(p.text == "Grandchild" and p.style.name == "List Bullet" for p in reopened.paragraphs)

    pdf_bytes = render_document_pdf(
        doc_payload=payload, title="Mixed", document_type="tdd", version=1
    )
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        text = "\n".join(p.get_text() for p in pdf)
        assert "Parent bullet" in text
        assert "Ordered child A" in text
        assert "Grandchild" in text
        assert "Ordered child B" in text


def test_b2_1_complex_table_roundtrip_and_exports():
    rich = _rich_doc_complex_table()
    parsed = RichDocument.model_validate(rich)

    # Plain-text flattening must not crash on tables containing lists
    plain = tiptap_doc_to_plain_text(parsed)
    assert "First para" in plain
    assert "Cell bullet" in plain
    assert "Cell step" in plain

    blocks = tiptap_doc_to_canonical_blocks(
        parsed,
        preserved_evidence=[],
        preserved_citations=[],
        existing_blocks=[],
    )
    reconstructed = blocks_to_tiptap_doc(blocks)
    # Must be valid strict Tiptap JSON
    RichDocument.model_validate(reconstructed)
    row_cells = reconstructed["content"][0]["content"][1]["content"]
    assert len(row_cells[0]["content"]) == 2  # two paragraphs
    assert [n["type"] for n in row_cells[1]["content"]] == [
        "paragraph",
        "bulletList",
        "orderedList",
    ]

    payload = {
        "schema_version": "1.0",
        "sections": [
            {
                "section_id": "sec_tbl",
                "title": "Rich Table",
                "metadata": {"content_origin": "user_edited", "tiptap_doc": rich},
                "blocks": blocks,
            }
        ],
        "citations": [],
    }

    md = render_document_markdown(
        doc_payload=payload, title="Tables", document_type="tdd", version=1
    ).decode("utf-8")
    assert "**First para**" in md
    assert "~~old~~" in md
    assert "[docs](https://example.com/docs)" in md
    assert "Cell bullet" in md
    assert "Cell step" in md

    docx_bytes = render_document_docx(
        doc_payload=payload, title="Tables", document_type="tdd", version=1
    )
    reopened = Document(io.BytesIO(docx_bytes))
    assert len(reopened.tables) == 1
    cell_text = reopened.tables[0].rows[1].cells[1].text
    assert "Cell bullet" in cell_text
    assert "Cell step" in cell_text
    assert "https://example.com/docs" in [
        str(getattr(r, "_target", "")) for r in reopened.part.rels.values()
    ]

    pdf_bytes = render_document_pdf(
        doc_payload=payload, title="Tables", document_type="tdd", version=1
    )
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        text = "\n".join(p.get_text() for p in pdf)
        assert "First para" in text
        assert "Cell bullet" in text
        assert "Cell step" in text


def test_b2_1_backward_compat_legacy_lists_and_tables():
    legacy_blocks = [
        {
            "block_type": "bullet_list",
            "items": [
                "Legacy flat string",
                {
                    "text": "Legacy B2 dict",
                    "runs": [{"text": "Legacy B2 dict", "marks": []}],
                    "items": [
                        {
                            "text": "Nested without list_type",
                            "runs": [{"text": "Nested without list_type", "marks": []}],
                            "items": None,
                        }
                    ],
                },
            ],
        },
        {
            "block_type": "table",
            "headers": ["Col A", "Col B"],
            "rows": [["Cell 1", "Cell 2"]],
        },
    ]
    reconstructed = blocks_to_tiptap_doc(legacy_blocks)
    RichDocument.model_validate(reconstructed)
    assert reconstructed["content"][0]["type"] == "bulletList"
    nested = reconstructed["content"][0]["content"][1]["content"][1]
    assert nested["type"] == "bulletList"  # safe default for legacy dict without list_type
    assert reconstructed["content"][1]["type"] == "table"
