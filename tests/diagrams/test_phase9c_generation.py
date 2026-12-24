"""Phase 9C tests: diagram selection, evidence-grounded generation, and 10 scenarios."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.diagrams.generator import (
    generate_diagram_spec,
    infer_diagram_type,
    should_generate_diagram,
)
from app.diagrams.schemas import DiagramEvidenceRef


def test_selection_respects_none_auto_requested_and_insufficient_evidence() -> None:
    assert should_generate_diagram(
        section_title="System Architecture",
        diagram_preference="none",
        concept_count=5,
    ) is False
    assert should_generate_diagram(
        section_title="System Architecture",
        diagram_preference="auto",
        concept_count=1,
    ) is False
    assert should_generate_diagram(
        section_title="Simple Notes",
        diagram_preference="auto",
        concept_count=4,
    ) is False
    assert should_generate_diagram(
        section_title="Simple Notes",
        diagram_preference="requested",
        concept_count=3,
    ) is True
    assert should_generate_diagram(
        section_title="Deployment Architecture",
        diagram_preference="auto",
        concept_count=3,
    ) is True


def test_stable_ids_evidence_preservation_and_no_invented_nodes() -> None:
    sid = uuid4()
    ev = [DiagramEvidenceRef(source_id=sid, locator="p.4")]
    res1 = generate_diagram_spec(
        section_id="arch",
        title="System Architecture",
        description="Core backend architecture.",
        concepts=["FastAPI", "PostgreSQL 16", "Redis"],
        diagram_preference="auto",
        evidence_refs=ev,
    )
    res2 = generate_diagram_spec(
        section_id="arch",
        title="System Architecture",
        description="Core backend architecture.",
        concepts=["FastAPI", "PostgreSQL 16", "Redis"],
        diagram_preference="auto",
        evidence_refs=ev,
    )
    assert res1 is not None and res2 is not None
    spec1, mermaid1 = res1
    spec2, mermaid2 = res2
    assert spec1.diagram_id == spec2.diagram_id
    assert mermaid1 == mermaid2
    assert len(spec1.nodes) == 3
    assert spec1.evidence_refs[0].source_id == sid
    assert [n.label for n in spec1.nodes] == ["FastAPI", "PostgreSQL 16", "Redis"]


def test_insufficient_evidence_returns_none() -> None:
    assert (
        generate_diagram_spec(
            section_id="empty",
            title="System Architecture",
            description="Only one concept.",
            concepts=["Only One"],
            diagram_preference="auto",
        )
        is None
    )


@pytest.mark.parametrize(
    ("scenario_id", "title", "concepts", "expected_type"),
    [
        ("01_sequential_workflow", "Onboarding Workflow", ["Start", "Verify", "Done"], "flowchart"),
        ("02_branching_process", "Approval Decision Criteria", ["Check", "Approve", "Reject"], "decision_tree"),
        ("03_multi_actor_process", "API Request Sequence", ["User", "API", "Worker"], "sequence"),
        ("04_software_architecture", "System Architecture", ["Frontend", "Backend", "Database"], "architecture"),
        ("05_component_deps", "Component Dependencies", ["Planner", "Generator", "Exporter"], "architecture"),
        ("06_concept_relationships", "Core Concept Map", ["Embedding", "BM25", "RRF"], "concept_map"),
        ("07_project_timeline", "Project Roadmap Timeline", ["Phase 8", "Phase 9", "Phase 10"], "timeline"),
        ("08_conflicting_sources", "Conflicting Relationship Map", ["Source A", "Source B"], "concept_map"),
        ("09_requested_custom", "Custom Comparison", ["Option A", "Option B"], "flowchart"),
        ("10_regeneration_update", "Updated Deployment Service", ["API", "Queue", "Worker"], "architecture"),
    ],
)
def test_phase9c_10_generation_scenarios(
    scenario_id: str,
    title: str,
    concepts: list[str],
    expected_type: str,
) -> None:
    pref = "requested" if scenario_id == "09_requested_custom" else "auto"
    result = generate_diagram_spec(
        section_id=scenario_id,
        title=title,
        description=f"Diagram for {scenario_id}.",
        concepts=concepts,
        diagram_preference=pref,
    )
    assert result is not None
    spec, mermaid = result
    assert spec.diagram_type == expected_type
    assert infer_diagram_type(title) in {expected_type, None}
    assert len(spec.nodes) == len(concepts)
    assert mermaid
