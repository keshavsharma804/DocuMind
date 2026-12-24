"""Phase 9E tests: static PNG diagram rendering and DOCX/PDF export embedding."""

from __future__ import annotations

import io
from typing import Any

import pytest
from docx import Document

from app.diagrams import (
    MAX_IMAGE_HEIGHT,
    MAX_IMAGE_WIDTH,
    DiagramEdge,
    DiagramGroup,
    DiagramNode,
    DiagramSpec,
    render_diagram_png,
)
from app.exports.docx import render_document_docx
from app.exports.pdf import render_document_pdf


def _spec(diagram_type: str = "flowchart", **overrides: Any) -> DiagramSpec:
    data: dict[str, Any] = {
        "diagram_id": "diag_0123456789abcdef",
        "diagram_type": diagram_type,
        "title": "Sample Diagram",
        "description": "Description of the sample diagram.",
        "alt_text": "Sample diagram alt text.",
        "nodes": [
            DiagramNode(node_id="n_one", label="Start Step", kind="start_end"),
            DiagramNode(node_id="n_two", label="Process Step", kind="process"),
            DiagramNode(node_id="n_three", label="Finish Step", kind="start_end"),
        ],
        "edges": [
            DiagramEdge(edge_id="e_1", from_node="n_one", to_node="n_two", label="Next"),
            DiagramEdge(edge_id="e_2", from_node="n_two", to_node="n_three"),
        ],
    }
    data.update(overrides)
    return DiagramSpec(**data)


def _doc_with_blocks(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "executive_summary": "Summary for export test.",
        "sections": [
            {
                "section_id": "sec_1",
                "title": "Section One",
                "blocks": blocks,
            }
        ],
    }


def test_render_diagram_png_produces_valid_bounded_png() -> None:
    png, w, h = render_diagram_png(_spec())
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert 0 < w <= MAX_IMAGE_WIDTH
    assert 0 < h <= MAX_IMAGE_HEIGHT

    with pytest.raises(TypeError):
        render_diagram_png({"raw": "invalid"})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("scenario_id", "blocks"),
    [
        (
            "01_simple_flowchart",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Simple Flowchart",
                    "description": "Flowchart desc",
                    "diagram_spec": _spec("flowchart").model_dump(mode="json"),
                }
            ],
        ),
        (
            "02_architecture_diagram",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Architecture",
                    "description": "System arch",
                    "diagram_spec": _spec("architecture").model_dump(mode="json"),
                }
            ],
        ),
        (
            "03_concept_map",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Concept Map",
                    "description": "Concepts",
                    "diagram_spec": _spec("concept_map").model_dump(mode="json"),
                }
            ],
        ),
        (
            "04_long_labels",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Long Labels " * 4,
                    "description": "Long label truncation check",
                    "diagram_spec": _spec(
                        nodes=[
                            DiagramNode(node_id="n_a", label="A very long label that exceeds normal width"),
                            DiagramNode(node_id="n_b", label="Another very long label for wrapping"),
                        ],
                        edges=[DiagramEdge(edge_id="e_ab", from_node="n_a", to_node="n_b")],
                    ).model_dump(mode="json"),
                }
            ],
        ),
        (
            "05_multiple_diagrams",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "First",
                    "description": "One",
                    "diagram_spec": _spec("flowchart").model_dump(mode="json"),
                },
                {
                    "block_type": "diagram_placeholder",
                    "title": "Second",
                    "description": "Two",
                    "diagram_spec": _spec("timeline", diagram_id="diag_fedcba9876543210").model_dump(
                        mode="json"
                    ),
                },
            ],
        ),
        (
            "06_diagram_with_groups",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Grouped Architecture",
                    "description": "With group box",
                    "diagram_spec": _spec(
                        "architecture",
                        groups=[DiagramGroup(group_id="core", label="Core")],
                        nodes=[
                            DiagramNode(node_id="api", label="API", group_id="core"),
                            DiagramNode(node_id="db", label="DB", group_id="core"),
                        ],
                        edges=[DiagramEdge(edge_id="e_1", from_node="api", to_node="db")],
                    ).model_dump(mode="json"),
                }
            ],
        ),
        (
            "07_invalid_diagram_spec",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Invalid Spec",
                    "description": "Should fall back gracefully",
                    "diagram_spec": {"bad": True},
                }
            ],
        ),
        (
            "08_unsupported_diagram_type",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Unsupported Type",
                    "description": "Should fall back gracefully",
                    "diagram_spec": {
                        **_spec().model_dump(mode="json"),
                        "diagram_type": "unsupported_kind",
                    },
                }
            ],
        ),
        (
            "09_dangling_edge_failure",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Broken Edge",
                    "description": "Dangling edge should fail validation gracefully",
                    "diagram_spec": {
                        **_spec().model_dump(mode="json"),
                        "edges": [
                            {"edge_id": "e_bad", "from_node": "n_one", "to_node": "missing"}
                        ],
                    },
                }
            ],
        ),
        (
            "10_legacy_placeholder",
            [
                {
                    "block_type": "diagram_placeholder",
                    "title": "Legacy Placeholder",
                    "description": "No diagram_spec attached.",
                }
            ],
        ),
    ],
)
def test_phase9e_10_export_scenarios(scenario_id: str, blocks: list[dict[str, Any]]) -> None:
    payload = _doc_with_blocks(blocks)
    docx_bytes = render_document_docx(
        doc_payload=payload,
        title=f"Doc {scenario_id}",
        document_type="technical_design_document",
        version=1,
    )
    reopened = Document(io.BytesIO(docx_bytes))
    assert len(reopened.paragraphs) >= 2

    pdf_bytes = render_document_pdf(
        doc_payload=payload,
        title=f"Doc {scenario_id}",
        document_type="technical_design_document",
        version=1,
    )
    assert pdf_bytes.startswith(b"%PDF")
