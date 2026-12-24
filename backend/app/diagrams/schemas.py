"""Strict Pydantic v2 DiagramSpec v1.0 schema and centralized safety limits."""

from __future__ import annotations

import json
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Centralized Phase 9A/9B resource and safety limits.
MAX_NODES = 40
MAX_EDGES = 80
MAX_GROUPS = 10
MAX_LABEL_LENGTH = 120
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 1000
MAX_ALT_TEXT_LENGTH = 1000
MAX_EVIDENCE_REFS = 20
MAX_ID_LENGTH = 64
MAX_SERIALIZED_BYTES = 65_536

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_DIAGRAM_ID_RE = re.compile(r"^diag_[a-f0-9]{16}$")

DiagramSpecType = Literal[
    "architecture",
    "flowchart",
    "decision_tree",
    "concept_map",
    "timeline",
    "sequence",
    "er",
    "class",
    "data_flow",
    "deployment",
]
DiagramLayout = Literal["TB", "LR", "BT", "RL"]
DiagramNodeKind = Literal[
    "process",
    "decision",
    "start_end",
    "service",
    "database",
    "external",
    "actor",
    "concept",
    "milestone",
    "component",
]
DiagramEdgeStyle = Literal["solid", "dashed", "dotted"]
DiagramProvenanceKind = Literal[
    "source_excerpt",
    "user_input",
    "ai_explanation",
    "inference",
    "assumption",
    "unresolved",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DiagramEvidenceRef(_StrictModel):
    source_id: UUID
    block_id: UUID | None = None
    locator: str | None = Field(default=None, max_length=500)


class DiagramGroup(_StrictModel):
    group_id: str = Field(min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern)
    label: str = Field(min_length=1, max_length=MAX_LABEL_LENGTH)
    parent_group_id: str | None = Field(
        default=None, min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern
    )


class DiagramNode(_StrictModel):
    node_id: str = Field(min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern)
    label: str = Field(min_length=1, max_length=MAX_LABEL_LENGTH)
    kind: DiagramNodeKind = "process"
    group_id: str | None = Field(
        default=None, min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern
    )
    evidence_refs: list[DiagramEvidenceRef] = Field(
        default_factory=list, max_length=MAX_EVIDENCE_REFS
    )


class DiagramEdge(_StrictModel):
    edge_id: str = Field(min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern)
    from_node: str = Field(min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern)
    to_node: str = Field(min_length=2, max_length=MAX_ID_LENGTH, pattern=_ID_RE.pattern)
    label: str | None = Field(default=None, max_length=MAX_LABEL_LENGTH)
    style: DiagramEdgeStyle = "solid"
    evidence_refs: list[DiagramEvidenceRef] = Field(
        default_factory=list, max_length=MAX_EVIDENCE_REFS
    )


class DiagramSpec(_StrictModel):
    """Provider-independent, versioned diagram source of truth (v1.0)."""

    schema_version: Literal["1.0"] = "1.0"
    diagram_id: str = Field(pattern=_DIAGRAM_ID_RE.pattern)
    diagram_type: DiagramSpecType
    title: str = Field(min_length=1, max_length=MAX_TITLE_LENGTH)
    description: str = Field(min_length=1, max_length=MAX_DESCRIPTION_LENGTH)
    alt_text: str = Field(min_length=1, max_length=MAX_ALT_TEXT_LENGTH)
    layout: DiagramLayout = "TB"
    groups: list[DiagramGroup] = Field(default_factory=list, max_length=MAX_GROUPS)
    nodes: list[DiagramNode] = Field(default_factory=list, max_length=MAX_NODES)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=MAX_EDGES)
    evidence_refs: list[DiagramEvidenceRef] = Field(
        default_factory=list, max_length=MAX_EVIDENCE_REFS
    )
    provenance_kind: DiagramProvenanceKind = "source_excerpt"

    @model_validator(mode="after")
    def validate_graph_integrity(self) -> DiagramSpec:
        group_ids: set[str] = set()
        for grp in self.groups:
            if grp.group_id in group_ids:
                raise ValueError(f"Duplicate group_id: {grp.group_id!r}.")
            group_ids.add(grp.group_id)

        for grp in self.groups:
            if grp.parent_group_id is not None:
                if grp.parent_group_id == grp.group_id:
                    raise ValueError(f"Group {grp.group_id!r} cannot be its own parent.")
                if grp.parent_group_id not in group_ids:
                    raise ValueError(
                        f"Group {grp.group_id!r} references unknown parent "
                        f"{grp.parent_group_id!r}."
                    )

        node_ids: set[str] = set()
        for node in self.nodes:
            if node.node_id in node_ids:
                raise ValueError(f"Duplicate node_id: {node.node_id!r}.")
            if node.group_id is not None and node.group_id not in group_ids:
                raise ValueError(
                    f"Node {node.node_id!r} references unknown group {node.group_id!r}."
                )
            node_ids.add(node.node_id)

        edge_ids: set[str] = set()
        for edge in self.edges:
            if edge.edge_id in edge_ids:
                raise ValueError(f"Duplicate edge_id: {edge.edge_id!r}.")
            if edge.from_node not in node_ids:
                raise ValueError(
                    f"Edge {edge.edge_id!r} references unknown from_node {edge.from_node!r}."
                )
            if edge.to_node not in node_ids:
                raise ValueError(
                    f"Edge {edge.edge_id!r} references unknown to_node {edge.to_node!r}."
                )
            edge_ids.add(edge.edge_id)

        raw = json.dumps(self.model_dump(mode="json"), separators=(",", ":"), ensure_ascii=False)
        if len(raw.encode("utf-8")) > MAX_SERIALIZED_BYTES:
            raise ValueError(
                f"Serialized diagram exceeds maximum size of {MAX_SERIALIZED_BYTES} bytes."
            )
        return self
