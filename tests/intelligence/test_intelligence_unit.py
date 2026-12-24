"""Unit tests for Phase 6 graph, traceability, consistency, changes, proposals and evaluation."""

from uuid import UUID

from app.intelligence.changes import build_impact_report, diff_source_blocks
from app.intelligence.consistency import analyze_consistency
from app.intelligence.evaluation import run_phase6_evaluation
from app.intelligence.graph import (
    stable_entity_id,
    stable_relationship_id,
    traverse_dependencies,
)
from app.intelligence.proposals import (
    build_section_proposal,
    compare_canonical_documents,
)
from app.intelligence.schemas import (
    EvidenceLink,
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
)
from app.intelligence.traceability import build_traceability_report


def _ent(
    pid: UUID, etype: str, name: str, desc: str = "", **kw
) -> KnowledgeEntityRecord:
    return KnowledgeEntityRecord(
        entity_id=stable_entity_id(pid, etype, name),  # type: ignore[arg-type]
        project_id=pid,
        entity_type=etype,  # type: ignore[arg-type]
        name=name,
        description=desc,
        attributes=kw.get("attrs", {}),
        provenance=kw.get("prov", []),
        verification_status=kw.get("status", "verified"),
    )


def _rel(
    pid: UUID,
    a: KnowledgeEntityRecord,
    b: KnowledgeEntityRecord,
    rtype: str,
    origin: str = "declared",
    confidence: float = 0.9,
) -> KnowledgeRelationshipRecord:
    return KnowledgeRelationshipRecord(
        relationship_id=stable_relationship_id(pid, a.entity_id, b.entity_id, rtype),  # type: ignore[arg-type]
        project_id=pid,
        from_entity_id=a.entity_id,
        to_entity_id=b.entity_id,
        relationship_type=rtype,  # type: ignore[arg-type]
        origin=origin,  # type: ignore[arg-type]
        confidence=confidence,
    )


def test_stable_ids_and_cycle_safe_traversal_with_project_isolation():
    p1, p2 = UUID(int=1), UUID(int=2)
    a = _ent(p1, "requirement", "REQ-A")
    b = _ent(p1, "architecture_component", "COMP-B")
    c = _ent(p1, "api_endpoint", "API-C")
    foreign = _ent(p2, "api_endpoint", "FOREIGN")
    assert a.entity_id == stable_entity_id(p1, "requirement", "  req-a ")

    rels = [
        _rel(p1, b, a, "implements"),
        _rel(p1, c, b, "depends_on"),
        _rel(p1, a, c, "references"),  # cycle!
        _rel(p1, c, foreign, "references"),  # cross-project edge must be ignored
    ]
    ents = {e.entity_id: e for e in (a, b, c, foreign)}
    impacts, cycles = traverse_dependencies(
        project_id=p1,
        root_entity_ids=[a.entity_id],
        entities=ents,
        relationships=rels,
        max_depth=4,
    )
    names = {i.name for i in impacts}
    assert {"REQ-A", "COMP-B", "API-C"} == names
    assert "FOREIGN" not in names
    assert cycles >= 1


def test_uncertain_edge_classified_as_potential():
    p = UUID(int=3)
    a = _ent(p, "requirement", "R1")
    b = _ent(p, "document_section", "sec_1", attrs={"section_id": "sec_1"})
    rels = [_rel(p, b, a, "documents", origin="ai_inferred", confidence=0.5)]
    impacts, _ = traverse_dependencies(
        project_id=p,
        root_entity_ids=[a.entity_id],
        entities={a.entity_id: a, b.entity_id: b},
        relationships=rels,
    )
    sec_item = next(i for i in impacts if i.name == "sec_1")
    assert sec_item.impact == "potential"
    assert sec_item.uncertain is True


def test_traceability_consistency_and_change_diff():
    p = UUID(int=4)
    r_miss = _ent(p, "requirement", "REQ-Missing", status="assumed")
    api_get = _ent(
        p,
        "api_endpoint",
        "GET /api/v1/items",
        attrs={"method": "GET", "path": "/api/v1/items"},
    )
    api_post = _ent(
        p,
        "api_endpoint",
        "POST /api/v1/items",
        attrs={"method": "POST", "path": "/api/v1/items"},
    )
    tr = build_traceability_report(
        project_id=p, entities=[r_miss, api_get, api_post], relationships=[]
    )
    assert "REQ-Missing" in tr.assumption_only_requirements
    assert "REQ-Missing" in tr.missing_design

    findings = analyze_consistency(
        project_id=p, entities=[r_miss, api_get, api_post], relationships=[]
    )
    cats = {f.category for f in findings}
    assert "contradiction" in cats
    assert "missing_info" in cats

    bid = UUID(int=55)
    diff = diff_source_blocks(
        project_id=p,
        source_id=UUID(int=5),
        old_version=1,
        new_version=2,
        old_blocks=[(bid, "hello world", ["Intro"])],
        new_blocks=[(bid, "hello   world", ["Intro"])],
    )
    assert diff.meaningful is False
    assert diff.modified_blocks == 1
    rep = build_impact_report(
        project_id=p,
        root_entity_ids=[],
        entities=[r_miss],
        relationships=[],
        change=diff,
    )
    assert rep.overall_impact == "none"


def test_proposal_validation_and_document_comparison():
    p = UUID(int=6)
    prop = build_section_proposal(
        project_id=p,
        document_id=UUID(int=7),
        base_document_version=1,
        section_id="sec_a",
        section_title="Section A",
        original_content="old",
        proposed_content="new",
        reason="update",
        evidence=[],
        original_origin="user_edited",
    )
    assert prop.validation_passed is False
    assert prop.manual_edit_preserved is False
    assert len(prop.validation_issues) == 2

    old_doc = {
        "sections": [{"section_id": "s1", "title": "One", "blocks": [{"text": "A"}]}]
    }
    new_doc = {
        "sections": [{"section_id": "s1", "title": "One", "blocks": [{"text": "B"}]}]
    }
    changed, unchanged, diffs = compare_canonical_documents(
        old_doc=old_doc, new_doc=new_doc
    )
    assert changed == 1
    assert unchanged == 0
    assert diffs[0].status == "modified"


def test_phase6_ten_scenario_evaluation_passes():
    report = run_phase6_evaluation()
    assert report.total_scenarios == 10
    assert report.passed_scenarios == 10
    assert report.human_reviewed_scenarios == 0
    assert all(s.passed for s in report.scenarios)
    assert EvidenceLink(excerpt="ok").excerpt == "ok"
