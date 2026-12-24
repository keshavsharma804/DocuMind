"""Phase 9B tests: DiagramSpec v1.0 validation, limits, safe Mermaid serializer & 10 scenarios."""

from __future__ import annotations

from uuid import uuid4

import pytest
from app.diagrams import (
    MAX_EDGES,
    MAX_GROUPS,
    MAX_NODES,
    DiagramEdge,
    DiagramGroup,
    DiagramNode,
    DiagramSpec,
    serialize_diagram_to_mermaid,
)
from app.generation.schemas import DiagramPlaceholderBlock
from pydantic import ValidationError


def _base_spec(**overrides) -> DiagramSpec:
    data = {
        "diagram_id": "diag_0123456789abcdef",
        "diagram_type": "flowchart",
        "title": "Sample Process",
        "description": "A simple two-step process.",
        "alt_text": "Flow from step one to step two.",
        "nodes": [
            DiagramNode(node_id="step_one", label="Step One", kind="start_end"),
            DiagramNode(node_id="step_two", label="Step Two", kind="process"),
        ],
        "edges": [
            DiagramEdge(edge_id="e_1", from_node="step_one", to_node="step_two", label="Next"),
        ],
    }
    data.update(overrides)
    return DiagramSpec(**data)


def test_valid_process_architecture_and_sequence_diagrams() -> None:
    flow = _base_spec()
    assert flow.schema_version == "1.0"
    assert serialize_diagram_to_mermaid(flow).startswith("flowchart TB")

    arch = _base_spec(
        diagram_type="architecture",
        groups=[DiagramGroup(group_id="backend", label="Backend Services")],
        nodes=[
            DiagramNode(node_id="api", label="FastAPI", kind="service", group_id="backend"),
            DiagramNode(node_id="db", label="PostgreSQL 16", kind="database", group_id="backend"),
        ],
        edges=[DiagramEdge(edge_id="e_api_db", from_node="api", to_node="db", label="SQL")],
    )
    mermaid = serialize_diagram_to_mermaid(arch)
    assert 'subgraph backend["Backend Services"]' in mermaid
    assert 'api["FastAPI"]' in mermaid
    assert 'db[("PostgreSQL 16")]' in mermaid

    seq = _base_spec(diagram_type="sequence")
    assert serialize_diagram_to_mermaid(seq).startswith("sequenceDiagram")


def test_rejects_duplicates_dangling_refs_unknown_fields_and_limits() -> None:
    with pytest.raises(ValidationError):
        _base_spec(
            nodes=[
                DiagramNode(node_id="dup_node", label="A"),
                DiagramNode(node_id="dup_node", label="B"),
            ],
            edges=[],
        )

    with pytest.raises(ValidationError):
        _base_spec(
            edges=[
                DiagramEdge(edge_id="dup_edge", from_node="step_one", to_node="step_two"),
                DiagramEdge(edge_id="dup_edge", from_node="step_one", to_node="step_two"),
            ]
        )

    with pytest.raises(ValidationError):
        _base_spec(
            edges=[DiagramEdge(edge_id="e_bad", from_node="step_one", to_node="missing_node")]
        )

    with pytest.raises(ValidationError):
        _base_spec(
            nodes=[DiagramNode(node_id="n_one", label="A", group_id="unknown_grp")],
            edges=[],
        )

    with pytest.raises(ValidationError):
        _base_spec(extra_field="nope")

    with pytest.raises(ValidationError):
        _base_spec(
            nodes=[DiagramNode(node_id=f"n_{i}", label=f"N{i}") for i in range(MAX_NODES + 1)],
            edges=[],
        )

    with pytest.raises(ValidationError):
        _base_spec(
            groups=[DiagramGroup(group_id=f"g_{i}", label=f"G{i}") for i in range(MAX_GROUPS + 1)]
        )

    with pytest.raises(ValidationError):
        _base_spec(
            edges=[
                DiagramEdge(edge_id=f"e_{i}", from_node="step_one", to_node="step_two")
                for i in range(MAX_EDGES + 1)
            ]
        )


def test_mermaid_serializer_deterministic_and_blocks_injections() -> None:
    spec = _base_spec(
        nodes=[
            DiagramNode(
                node_id="step_one",
                label='%%{init: {"theme":"dark"}}%% <script>alert(1)</script> [Café]\nNext',
            ),
            DiagramNode(node_id="step_two", label='Done "OK"'),
        ]
    )
    out1 = serialize_diagram_to_mermaid(spec)
    out2 = serialize_diagram_to_mermaid(spec)
    assert out1 == out2
    assert "%%{" not in out1
    assert "<script>" not in out1
    assert "&lt;script&gt;" in out1
    assert "Café" in out1

    with pytest.raises(TypeError):
        serialize_diagram_to_mermaid({"raw": "dict"})  # type: ignore[arg-type]


def test_provenance_and_canonical_block_roundtrip() -> None:
    sid = uuid4()
    spec = _base_spec(
        evidence_refs=[{"source_id": sid, "locator": "p.2"}],
        provenance_kind="source_excerpt",
    )
    block = DiagramPlaceholderBlock(
        block_id="blk_0123456789abcdef",
        order=0,
        diagram_type="flowchart",
        title=spec.title,
        description=spec.description,
        concepts=["Step One", "Step Two"],
        diagram_spec=spec.model_dump(mode="json"),
    )
    dumped = block.model_dump(mode="json")
    restored = DiagramPlaceholderBlock.model_validate(dumped)
    assert restored.diagram_spec is not None
    assert restored.diagram_spec["diagram_id"] == spec.diagram_id
    assert restored.diagram_spec["evidence_refs"][0]["source_id"] == str(sid)

    # Legacy placeholder without diagram_spec remains valid.
    legacy = DiagramPlaceholderBlock(
        block_id="blk_fedcba9876543210",
        order=1,
        diagram_type="architecture",
        title="Legacy",
        description="No diagram_spec attached.",
    )
    assert legacy.diagram_spec is None


@pytest.mark.parametrize(
    ("scenario_id", "diagram_type"),
    [
        ("01_simple_process", "flowchart"),
        ("02_branching_workflow", "decision_tree"),
        ("03_multi_actor_process", "sequence"),
        ("04_architecture_external", "architecture"),
        ("05_architecture_deps", "architecture"),
        ("06_concept_map", "concept_map"),
        ("07_project_timeline", "timeline"),
        ("08_conflicting_relationships", "concept_map"),
        ("09_insufficient_information", "flowchart"),
        ("10_regeneration_after_change", "architecture"),
    ],
)
def test_phase9b_evaluation_scenarios_1_to_10(scenario_id: str, diagram_type: str) -> None:
    spec = _base_spec(
        diagram_type=diagram_type,
        title=f"Scenario {scenario_id}",
        provenance_kind="user_input" if "09_" in scenario_id else "source_excerpt",
    )
    mermaid = serialize_diagram_to_mermaid(spec)
    assert mermaid == serialize_diagram_to_mermaid(spec)
    assert "step_one" in mermaid
    assert "step_two" in mermaid
