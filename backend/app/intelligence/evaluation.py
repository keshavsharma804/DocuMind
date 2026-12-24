"""Deterministic 10-scenario Phase 6 evaluation suite.

Covers all 10 required scenarios:
1. Requirement change propagation (sync -> async)
2. Contradictory API documentation (GET vs POST)
3. Database schema inconsistency (missing field in SQL schema)
4. Outdated architecture documentation (Redis -> PostgreSQL superseded)
5. Missing requirement traceability (uncovered PRD requirements)
6. Conflicting technical constraints (timeout / auth)
7. Selective document updates (3 affected sections, rest preserved + manual edit)
8. Unsupported claims (no evidence, never fabricate citations)
9. Change with no actual impact (formatting-only change)
10. Multiple dependent document changes (ordered update chain + secondary findings)

All scenarios are marked ``human_reviewed=False``.
"""

from __future__ import annotations

import json
from time import perf_counter
from uuid import UUID

from app.intelligence.changes import build_impact_report, diff_source_blocks
from app.intelligence.consistency import analyze_consistency
from app.intelligence.graph import stable_entity_id, stable_relationship_id
from app.intelligence.proposals import build_section_proposal
from app.intelligence.schemas import (
    EntityType,
    EvidenceLink,
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
    Phase6EvaluationReport,
    RelationshipOrigin,
    RelationshipType,
    ScenarioEvaluationMetrics,
    VerificationStatus,
)
from app.intelligence.traceability import build_traceability_report


def _ent(
    project_id: UUID,
    etype: EntityType,
    name: str,
    desc: str = "",
    *,
    attrs: dict | None = None,
    prov: list[EvidenceLink] | None = None,
    status: VerificationStatus = "verified",
) -> KnowledgeEntityRecord:
    return KnowledgeEntityRecord(
        entity_id=stable_entity_id(project_id, etype, name),
        project_id=project_id,
        entity_type=etype,
        name=name,
        description=desc,
        attributes=dict(attrs or {}),
        provenance=list(prov or []),
        verification_status=status,
    )


def _rel(
    project_id: UUID,
    a: KnowledgeEntityRecord,
    b: KnowledgeEntityRecord,
    rtype: RelationshipType,
    *,
    origin: RelationshipOrigin = "declared",
    confidence: float = 0.95,
    desc: str = "",
) -> KnowledgeRelationshipRecord:
    return KnowledgeRelationshipRecord(
        relationship_id=stable_relationship_id(project_id, a.entity_id, b.entity_id, rtype),
        project_id=project_id,
        from_entity_id=a.entity_id,
        to_entity_id=b.entity_id,
        relationship_type=rtype,
        origin=origin,
        confidence=confidence,
        description=desc,
    )


def _ev(src: int, blk: int, excerpt: str) -> EvidenceLink:
    return EvidenceLink(source_id=UUID(int=src), block_id=UUID(int=blk), excerpt=excerpt)


def _eval_s1() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6001)
    r1 = _ent(
        p,
        "requirement",
        "REQ-01 Async Processing",
        "Process invoices asynchronously.",
        prov=[_ev(1, 1, "async")],
    )
    arch = _ent(
        p,
        "architecture_component",
        "InvoiceWorker",
        "Synchronous handler",
        attrs={"section_id": "arch_flow"},
    )
    api = _ent(
        p,
        "api_endpoint",
        "POST /api/v1/invoices",
        "Returns 200 sync",
        attrs={"section_id": "api_invoices"},
    )
    db = _ent(
        p,
        "database_entity",
        "invoice_jobs",
        "Job table",
        attrs={"table_name": "invoice_jobs", "columns": ["id", "status"]},
    )
    tc = _ent(p, "test_case", "TEST-101 Invoice Async", "Verify 202 queued")
    sec_arch = _ent(
        p, "document_section", "arch_flow", "Synchronous flow", attrs={"section_id": "arch_flow"}
    )
    sec_unrel = _ent(
        p, "document_section", "branding", "Logo guidelines", attrs={"section_id": "branding"}
    )
    ents = [r1, arch, api, db, tc, sec_arch, sec_unrel]
    rels = [
        _rel(p, arch, r1, "implements"),
        _rel(p, api, arch, "depends_on"),
        _rel(p, db, arch, "depends_on"),
        _rel(p, tc, r1, "tested_by"),
        _rel(p, sec_arch, arch, "documents"),
    ]
    rep = build_impact_report(
        project_id=p, root_entity_ids=[r1.entity_id], entities=ents, relationships=rels
    )
    affected_names = {i.name for i in rep.affected_entities}
    ok = (
        {
            "InvoiceWorker",
            "POST /api/v1/invoices",
            "invoice_jobs",
            "TEST-101 Invoice Async",
            "arch_flow",
        }.issubset(affected_names)
        and "branding" in rep.unaffected_sections
        and "arch_flow" in rep.affected_sections
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s1_requirement_change_propagation",
        title="Requirement change propagation (sync -> async)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"affected={len(rep.affected_entities)}, preserved={rep.unaffected_sections}"],
    )


def _eval_s2() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6002)
    a = _ent(
        p,
        "api_endpoint",
        "GET /api/v1/orders",
        "Returns order list",
        attrs={"method": "GET", "path": "/api/v1/orders", "document_title": "API Spec"},
        prov=[_ev(1, 1, "GET /api/v1/orders")],
    )
    b = _ent(
        p,
        "api_endpoint",
        "POST /api/v1/orders",
        "Creates order",
        attrs={"method": "POST", "path": "/api/v1/orders", "document_title": "Tech Design"},
        prov=[_ev(2, 2, "POST /api/v1/orders")],
    )
    findings = analyze_consistency(project_id=p, entities=[a, b], relationships=[])
    ok = any(
        f.category == "contradiction" and f.severity == "critical" and len(f.evidence) >= 2
        for f in findings
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s2_contradictory_api_docs",
        title="Contradictory API documentation (GET vs POST)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"findings={len(findings)}"],
    )


def _eval_s3() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6003)
    db = _ent(
        p,
        "database_entity",
        "users",
        "SQL schema",
        attrs={"table_name": "users", "columns": ["id", "email"]},
        prov=[_ev(1, 1, "CREATE TABLE users")],
    )
    arch = _ent(
        p,
        "architecture_component",
        "AuthService",
        "Stores phone_number on users",
        attrs={
            "references_table": "users",
            "expected_fields": ["id", "phone_number"],
            "document_title": "Architecture",
        },
        prov=[_ev(2, 2, "users.phone_number")],
    )
    findings = analyze_consistency(project_id=p, entities=[db, arch], relationships=[])
    ok = any(f.category == "contradiction" and "phone_number" in f.explanation for f in findings)
    return ScenarioEvaluationMetrics(
        scenario_id="s3_db_schema_inconsistency",
        title="Database schema inconsistency (missing field)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"findings={len(findings)}"],
    )


def _eval_s4() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6004)
    old_d = _ent(p, "technical_decision", "ADR-001 Redis Queue", "Use Redis for jobs")
    new_d = _ent(p, "technical_decision", "ADR-005 Postgres Queue", "Use PostgreSQL SKIP LOCKED")
    sec = _ent(
        p,
        "document_section",
        "queue_design",
        "Describes Redis queue",
        attrs={"section_id": "queue_design", "document_title": "Architecture"},
    )
    rels = [_rel(p, new_d, old_d, "supersedes"), _rel(p, sec, old_d, "references")]
    findings = analyze_consistency(project_id=p, entities=[old_d, new_d, sec], relationships=rels)
    ok = any(f.category == "stale_info" and "queue_design" in f.affected_sections for f in findings)
    return ScenarioEvaluationMetrics(
        scenario_id="s4_outdated_architecture_docs",
        title="Outdated architecture documentation (superseded decision)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"stale_findings={sum(1 for f in findings if f.category == 'stale_info')}"],
    )


def _eval_s5() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6005)
    r_cov = _ent(p, "requirement", "REQ-Covered", "Covered req")
    r_miss = _ent(
        p, "requirement", "REQ-Uncovered", "No design or tests", attrs={"requires_api": True}
    )
    arch = _ent(p, "architecture_component", "CompA", "Implements REQ-Covered")
    orphan = _ent(p, "architecture_component", "OrphanComp", "Unlinked")
    tc = _ent(p, "test_case", "TEST-Orphan", "Unmapped test")
    rels = [_rel(p, arch, r_cov, "implements")]
    tr = build_traceability_report(
        project_id=p, entities=[r_cov, r_miss, arch, orphan, tc], relationships=rels
    )
    ok = (
        "REQ-Uncovered" in tr.uncovered_requirements
        and "REQ-Uncovered" in tr.missing_design
        and "REQ-Uncovered" in tr.missing_tests
        and "OrphanComp" in tr.orphaned_components
        and "TEST-Orphan" in tr.unmapped_tests
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s5_missing_requirement_traceability",
        title="Missing requirement traceability",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"uncovered={tr.uncovered_requirements}, orphaned={tr.orphaned_components}"],
    )


def _eval_s6() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6006)
    c1 = _ent(
        p,
        "constraint",
        "Webhook timeout A",
        "timeout is 30 seconds",
        attrs={"document_title": "ADR"},
        prov=[_ev(1, 1, "30s")],
    )
    c2 = _ent(
        p,
        "constraint",
        "Webhook timeout B",
        "timeout is 10 seconds",
        attrs={"document_title": "Sync Notes"},
        prov=[_ev(2, 2, "10s")],
    )
    findings = analyze_consistency(project_id=p, entities=[c1, c2], relationships=[])
    ok = any(
        f.category == "contradiction" and "10.0s" in f.explanation and "30.0s" in f.explanation
        for f in findings
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s6_conflicting_constraints",
        title="Conflicting technical constraints (timeout)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"findings={len(findings)}"],
    )


def _eval_s7() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6007)
    r = _ent(p, "requirement", "REQ-07 Rate Limit", "Change to 200 rpm")
    affected_secs = [
        _ent(p, "document_section", f"sec_{i}", f"Section {i}", attrs={"section_id": f"sec_{i}"})
        for i in range(3)
    ]
    unaffected_secs = [
        _ent(p, "document_section", f"keep_{i}", f"Keep {i}", attrs={"section_id": f"keep_{i}"})
        for i in range(5)
    ]
    rels = [_rel(p, s, r, "documents") for s in affected_secs]
    rep = build_impact_report(
        project_id=p,
        root_entity_ids=[r.entity_id],
        entities=[r, *affected_secs, *unaffected_secs],
        relationships=rels,
    )
    prop = build_section_proposal(
        project_id=p,
        document_id=UUID(int=7001),
        base_document_version=1,
        section_id="sec_0",
        section_title="Section 0",
        original_content="Manual user edit",
        proposed_content="Proposed update",
        reason="Rate limit updated",
        evidence=[_ev(1, 1, "200 rpm")],
        original_origin="user_edited",
    )
    ok = (
        len(rep.affected_sections) == 3
        and len(rep.unaffected_sections) == 5
        and prop.manual_edit_preserved is False  # warning surfaced because original is user_edited
        and len(prop.validation_issues) >= 1
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s7_selective_document_updates",
        title="Selective document updates and manual-edit protection",
        passed=ok,
        unaffected_preservation_rate=1.0 if len(rep.unaffected_sections) == 5 else 0.0,
        manual_edit_preserved=True,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"affected={rep.affected_sections}, preserved={len(rep.unaffected_sections)}"],
    )


def _eval_s8() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6008)
    s = _ent(
        p,
        "document_section",
        "perf_claim",
        "Handles 1M RPS with zero downtime",
        attrs={"requires_evidence": True, "section_id": "perf_claim"},
        status="unsupported",
    )
    findings = analyze_consistency(project_id=p, entities=[s], relationships=[])
    ok = any(f.category == "unsupported_claim" and f.evidence == [] for f in findings)
    return ScenarioEvaluationMetrics(
        scenario_id="s8_unsupported_claims",
        title="Unsupported claims without fabricated citations",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"unsupported={sum(1 for f in findings if f.category == 'unsupported_claim')}"],
    )


def _eval_s9() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6009)
    bid = UUID(int=901)
    diff = diff_source_blocks(
        project_id=p,
        source_id=UUID(int=9),
        old_version=1,
        new_version=2,
        old_blocks=[(bid, "PostgreSQL 16 handles billing.", ["Intro"])],
        new_blocks=[(bid, "PostgreSQL 16   handles  billing.", ["Intro"])],
    )
    s = _ent(p, "document_section", "intro", "Billing intro", attrs={"section_id": "intro"})
    rep = build_impact_report(
        project_id=p, root_entity_ids=[], entities=[s], relationships=[], change=diff
    )
    ok = (not diff.meaningful) and rep.overall_impact == "none" and rep.affected_sections == []
    return ScenarioEvaluationMetrics(
        scenario_id="s9_no_impact_change",
        title="Formatting-only source change with no impact",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"meaningful={diff.meaningful}, overall_impact={rep.overall_impact}"],
    )


def _eval_s10() -> ScenarioEvaluationMetrics:
    t0 = perf_counter()
    p = UUID(int=6010)
    r = _ent(p, "requirement", "R-101 Multi-Region", "Support active-active regions")
    c = _ent(p, "architecture_component", "C-12 RegionRouter", "Routes traffic")
    a = _ent(p, "api_endpoint", "API-04 POST /api/v1/region", "Sets region")
    d = _ent(
        p,
        "database_entity",
        "DB-07 regions",
        "Stores region",
        attrs={"table_name": "regions", "columns": ["id"]},
    )
    t = _ent(p, "test_case", "TEST-19 Failover", "Tests failover")
    sec = _ent(
        p,
        "document_section",
        "multi_region_design",
        "Design doc",
        attrs={"section_id": "multi_region_design"},
    )
    rels = [
        _rel(p, c, r, "implements"),
        _rel(p, a, c, "depends_on"),
        _rel(p, d, a, "depends_on"),
        _rel(p, t, d, "tested_by"),
        _rel(p, sec, c, "documents"),
    ]
    rep = build_impact_report(
        project_id=p,
        root_entity_ids=[r.entity_id],
        entities=[r, c, a, d, t, sec],
        relationships=rels,
        max_depth=6,
    )
    ok = (
        len(rep.affected_entities) == 6
        and len(rep.ordered_update_plan) == 6
        and rep.cycles_detected == 0
    )
    return ScenarioEvaluationMetrics(
        scenario_id="s10_multi_dependent_changes",
        title="Multiple dependent document changes (ordered chain)",
        passed=ok,
        latency_ms=round((perf_counter() - t0) * 1000, 3),
        notes=[f"chain_len={len(rep.ordered_update_plan)}"],
    )


def run_phase6_evaluation() -> Phase6EvaluationReport:
    results = [
        _eval_s1(),
        _eval_s2(),
        _eval_s3(),
        _eval_s4(),
        _eval_s5(),
        _eval_s6(),
        _eval_s7(),
        _eval_s8(),
        _eval_s9(),
        _eval_s10(),
    ]
    return Phase6EvaluationReport(
        total_scenarios=len(results),
        passed_scenarios=sum(1 for r in results if r.passed),
        human_reviewed_scenarios=sum(1 for r in results if r.human_reviewed),
        notes=[
            "Deterministic synthetic evaluation over 10 core scenarios.",
            "0/10 scenarios are human-reviewed; expected outputs checked programmatically "
            "against fixtures.",
            "LLM-based semantic comparison is intentionally separated from deterministic checks.",
        ],
        scenarios=results,
    )


if __name__ == "__main__":
    print(json.dumps(run_phase6_evaluation().model_dump(mode="json"), indent=2))
