"""Deterministic, safe Mermaid serializer for validated DiagramSpec v1.0."""

from __future__ import annotations

import re

from app.diagrams.schemas import DiagramEdge, DiagramNode, DiagramSpec

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_DIRECTIVE_RE = re.compile(r"%%\{.*?\}%%", re.DOTALL)


def _escape_label(text: str) -> str:
    """Escape user-controlled text for safe Mermaid double-quoted labels.

    Blocks Mermaid directives (%%{...}%%), HTML tags (<, >), quotes, brackets, and newlines.
    """
    cleaned = _DIRECTIVE_RE.sub("", text)
    cleaned = _CONTROL_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("&", "&amp;")
    cleaned = cleaned.replace("<", "&lt;").replace(">", "&gt;")
    cleaned = cleaned.replace('"', "'")
    cleaned = cleaned.replace("[", "(").replace("]", ")")
    cleaned = cleaned.replace("{", "(").replace("}", ")")
    cleaned = cleaned.replace("%%", "")
    return " ".join(cleaned.split())


def _format_node(node: DiagramNode) -> str:
    label = _escape_label(node.label)
    if node.kind == "decision":
        return f'{node.node_id}{{"{label}"}}'
    if node.kind == "database":
        return f'{node.node_id}[("{label}")]'
    if node.kind == "start_end":
        return f'{node.node_id}(["{label}"])'
    return f'{node.node_id}["{label}"]'


def _format_edge(edge: DiagramEdge) -> str:
    arrow = "-->" if edge.style == "solid" else "-.->" if edge.style == "dotted" else "-->"
    if edge.label:
        return f'{edge.from_node} {arrow}|"{_escape_label(edge.label)}"| {edge.to_node}'
    return f"{edge.from_node} {arrow} {edge.to_node}"


def serialize_diagram_to_mermaid(spec: DiagramSpec) -> str:
    """Deterministically serialize a validated DiagramSpec v1.0 to Mermaid syntax."""
    if not isinstance(spec, DiagramSpec):
        raise TypeError("serialize_diagram_to_mermaid requires a validated DiagramSpec.")

    if spec.diagram_type == "sequence":
        lines = ["sequenceDiagram"]
        for node in sorted(spec.nodes, key=lambda n: n.node_id):
            lines.append(f'    participant {node.node_id} as "{_escape_label(node.label)}"')
        for edge in sorted(spec.edges, key=lambda e: e.edge_id):
            label = _escape_label(edge.label or "")
            arrow = "-->>" if edge.style == "dotted" else "->>"
            lines.append(f"    {edge.from_node}{arrow}{edge.to_node}: {label}")
        return "\n".join(lines)

    direction = spec.layout
    lines = [f"flowchart {direction}"]
    grouped: dict[str, list[DiagramNode]] = {}
    ungrouped: list[DiagramNode] = []

    for node in sorted(spec.nodes, key=lambda n: n.node_id):
        if node.group_id is not None:
            grouped.setdefault(node.group_id, []).append(node)
        else:
            ungrouped.append(node)

    for grp in sorted(spec.groups, key=lambda g: g.group_id):
        lines.append(f'    subgraph {grp.group_id}["{_escape_label(grp.label)}"]')
        for node in grouped.get(grp.group_id, []):
            lines.append(f"        {_format_node(node)}")
        lines.append("    end")

    for node in ungrouped:
        lines.append(f"    {_format_node(node)}")

    for edge in sorted(spec.edges, key=lambda e: e.edge_id):
        lines.append(f"    {_format_edge(edge)}")

    return "\n".join(lines)
