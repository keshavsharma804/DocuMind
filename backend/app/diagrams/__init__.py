"""Phase 9B DiagramSpec v1.0 schemas and deterministic safe Mermaid serializer."""

from app.diagrams.generator import (
    generate_diagram_spec,
    infer_diagram_type,
    should_generate_diagram,
)
from app.diagrams.mermaid import serialize_diagram_to_mermaid
from app.diagrams.renderer import MAX_IMAGE_HEIGHT, MAX_IMAGE_WIDTH, render_diagram_png
from app.diagrams.schemas import (
    MAX_DESCRIPTION_LENGTH,
    MAX_EDGES,
    MAX_EVIDENCE_REFS,
    MAX_GROUPS,
    MAX_ID_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_NODES,
    MAX_SERIALIZED_BYTES,
    DiagramEdge,
    DiagramGroup,
    DiagramLayout,
    DiagramNode,
    DiagramSpec,
    DiagramSpecType,
)

__all__ = [
    "DiagramEdge",
    "DiagramGroup",
    "DiagramLayout",
    "DiagramNode",
    "DiagramSpec",
    "DiagramSpecType",
    "MAX_DESCRIPTION_LENGTH",
    "MAX_EDGES",
    "MAX_EVIDENCE_REFS",
    "MAX_GROUPS",
    "MAX_ID_LENGTH",
    "MAX_LABEL_LENGTH",
    "MAX_NODES",
    "MAX_SERIALIZED_BYTES",
    "serialize_diagram_to_mermaid",
]
