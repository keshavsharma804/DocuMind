"""Phase 9C evidence-grounded diagram selection and DiagramSpec generation."""

from __future__ import annotations

import hashlib
import re
from typing import Sequence

from app.diagrams.mermaid import serialize_diagram_to_mermaid
from app.diagrams.schemas import (
    MAX_EDGES,
    MAX_LABEL_LENGTH,
    MAX_NODES,
    DiagramEdge,
    DiagramEvidenceRef,
    DiagramNode,
    DiagramSpec,
    DiagramSpecType,
)

_AUTO_KEYWORDS: tuple[tuple[DiagramSpecType, tuple[str, ...]], ...] = (
    ("sequence", ("sequence", "interaction", "handoff", "message")),
    ("decision_tree", ("decision", "branch", "criteria", "condition")),
    ("timeline", ("timeline", "roadmap", "milestone", "phase", "schedule")),
    ("architecture", ("architecture", "system", "component", "deployment", "service")),
    ("concept_map", ("concept", "relationship", "glossary", "taxonomy")),
    ("flowchart", ("workflow", "process", "procedure", "pipeline", "step", "flow")),
)

_NODE_ID_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def infer_diagram_type(section_title: str, explicit_type: DiagramSpecType | None = None) -> DiagramSpecType | None:
    if explicit_type is not None:
        return explicit_type
    lower = section_title.lower()
    for dtype, keywords in _AUTO_KEYWORDS:
        if any(kw in lower for kw in keywords):
            return dtype
    return None


def should_generate_diagram(
    *,
    section_title: str,
    diagram_preference: str,
    concept_count: int,
    explicit_type: DiagramSpecType | None = None,
) -> bool:
    """Decide whether a diagram should be generated without inflating counts."""
    if diagram_preference == "none":
        return False
    if concept_count < 2:
        return False
    if diagram_preference == "requested":
        return True
    return infer_diagram_type(section_title, explicit_type) is not None


def _stable_diagram_id(section_id: str, diagram_type: str, title: str) -> str:
    digest = hashlib.sha256(f"{section_id}|{diagram_type}|{title}".encode()).hexdigest()[:16]
    return f"diag_{digest}"


def _node_id_for(label: str, index: int, used: set[str]) -> str:
    base = _NODE_ID_CLEAN_RE.sub("_", label.lower()).strip("_")[:40]
    if not base or not base[0].isalpha():
        base = f"n_{index + 1}"
    candidate = base if len(base) >= 2 else f"{base}_{index + 1}"
    suffix = 2
    while candidate in used:
        candidate = f"{base[:36]}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def generate_diagram_spec(
    *,
    section_id: str,
    title: str,
    description: str,
    concepts: Sequence[str],
    diagram_preference: str = "auto",
    diagram_type: DiagramSpecType | None = None,
    evidence_refs: Sequence[DiagramEvidenceRef] = (),
    provenance_kind: str = "source_excerpt",
) -> tuple[DiagramSpec, str] | None:
    """Build and validate an evidence-grounded DiagramSpec + deterministic Mermaid.

    Returns ``None`` when diagrams are disabled or evidence/concepts are insufficient.
    Never invents missing steps or unsupported nodes.
    """
    unique_concepts = list(dict.fromkeys(c.strip()[:MAX_LABEL_LENGTH] for c in concepts if c.strip()))
    unique_concepts = unique_concepts[:MAX_NODES]
    if not should_generate_diagram(
        section_title=title,
        diagram_preference=diagram_preference,
        concept_count=len(unique_concepts),
        explicit_type=diagram_type,
    ):
        return None

    resolved_type = infer_diagram_type(title, diagram_type) or "flowchart"
    used_ids: set[str] = set()
    nodes: list[DiagramNode] = []
    for idx, label in enumerate(unique_concepts):
        node_kind = "process"
        if resolved_type == "architecture":
            node_kind = "service"
        elif resolved_type == "concept_map":
            node_kind = "concept"
        elif resolved_type == "timeline":
            node_kind = "milestone"
        elif resolved_type == "sequence":
            node_kind = "actor"
        elif resolved_type == "decision_tree" and idx == 0:
            node_kind = "decision"
        elif resolved_type == "flowchart" and (idx == 0 or idx == len(unique_concepts) - 1):
            node_kind = "start_end"
        nodes.append(
            DiagramNode(
                node_id=_node_id_for(label, idx, used_ids),
                label=label,
                kind=node_kind,  # type: ignore[arg-type]
                evidence_refs=list(evidence_refs[:5]),
            )
        )

    edges: list[DiagramEdge] = []
    for idx in range(min(len(nodes) - 1, MAX_EDGES)):
        edges.append(
            DiagramEdge(
                edge_id=f"e_{idx + 1}",
                from_node=nodes[idx].node_id,
                to_node=nodes[idx + 1].node_id,
                label="next" if resolved_type in {"flowchart", "timeline"} else None,
                style="solid",
                evidence_refs=list(evidence_refs[:5]),
            )
        )

    spec = DiagramSpec(
        diagram_id=_stable_diagram_id(section_id, resolved_type, title),
        diagram_type=resolved_type,
        title=title[:200],
        description=description[:1000] or title[:1000],
        alt_text=f"{resolved_type.replace('_', ' ').title()} showing: {', '.join(unique_concepts[:6])}"[:1000],
        layout="LR" if resolved_type == "timeline" else "TB",
        nodes=nodes,
        edges=edges,
        evidence_refs=list(evidence_refs[:20]),
        provenance_kind=provenance_kind,  # type: ignore[arg-type]
    )
    return spec, serialize_diagram_to_mermaid(spec)
