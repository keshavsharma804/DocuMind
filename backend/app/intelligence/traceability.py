"""Deterministic requirement traceability matrix builder."""

from __future__ import annotations

from uuid import UUID

from app.intelligence.schemas import (
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
    TraceabilityReport,
    TraceabilityRow,
)


def build_traceability_report(
    *,
    project_id: UUID,
    entities: list[KnowledgeEntityRecord],
    relationships: list[KnowledgeRelationshipRecord],
) -> TraceabilityReport:
    """Compute requirement traceability without conflating docs with implementation."""
    scoped_entities = {e.entity_id: e for e in entities if e.project_id == project_id}
    scoped_rels = [
        r
        for r in relationships
        if r.project_id == project_id
        and r.from_entity_id in scoped_entities
        and r.to_entity_id in scoped_entities
    ]

    requirements = sorted(
        (e for e in scoped_entities.values() if e.entity_type == "requirement"),
        key=lambda e: e.name,
    )
    arch_components = [
        e for e in scoped_entities.values() if e.entity_type == "architecture_component"
    ]
    tests = [e for e in scoped_entities.values() if e.entity_type == "test_case"]

    # Map every entity to its connected neighbor IDs regardless of edge direction for coverage.
    neighbors: dict[UUID, list[tuple[KnowledgeEntityRecord, KnowledgeRelationshipRecord]]] = {}
    for rel in scoped_rels:
        a = scoped_entities[rel.from_entity_id]
        b = scoped_entities[rel.to_entity_id]
        neighbors.setdefault(a.entity_id, []).append((b, rel))
        neighbors.setdefault(b.entity_id, []).append((a, rel))

    rows: list[TraceabilityRow] = []
    uncovered: list[str] = []
    missing_design: list[str] = []
    missing_api: list[str] = []
    missing_tests: list[str] = []
    assumption_only: list[str] = []
    linked_arch_ids: set[UUID] = set()
    linked_test_ids: set[UUID] = set()

    for req in requirements:
        # Walk 1-hop and 2-hop neighbors so R -> Component -> Test / API / Section are traced.
        one_hop = [n for n, _ in neighbors.get(req.entity_id, [])]
        two_hop: list[KnowledgeEntityRecord] = list(one_hop)
        seen_ids = {req.entity_id} | {n.entity_id for n in one_hop}
        for n in one_hop:
            for nn, _ in neighbors.get(n.entity_id, []):
                if nn.entity_id not in seen_ids:
                    seen_ids.add(nn.entity_id)
                    two_hop.append(nn)

        arch = sorted({e.name for e in two_hop if e.entity_type == "architecture_component"})
        apis = sorted({e.name for e in two_hop if e.entity_type == "api_endpoint"})
        dbs = sorted({e.name for e in two_hop if e.entity_type == "database_entity"})
        tcs = sorted({e.name for e in two_hop if e.entity_type == "test_case"})
        secs = sorted({e.name for e in two_hop if e.entity_type == "document_section"})

        for e in two_hop:
            if e.entity_type == "architecture_component":
                linked_arch_ids.add(e.entity_id)
            if e.entity_type == "test_case":
                linked_test_ids.add(e.entity_id)

        gaps: list[str] = []
        if not arch and not secs:
            gaps.append("missing_design")
            missing_design.append(req.name)
        if req.attributes.get("requires_api") and not apis:
            gaps.append("missing_api")
            missing_api.append(req.name)
        if not tcs:
            gaps.append("missing_tests")
            missing_tests.append(req.name)

        is_assumption = req.verification_status in {"assumed", "unsupported"}
        if is_assumption:
            gaps.append("assumption_only")
            assumption_only.append(req.name)

        doc_covered = bool(arch or apis or dbs or secs)
        if not doc_covered:
            uncovered.append(req.name)

        # Explicitly distinguish documentation coverage from verified implementation.
        impl_status = str(req.attributes.get("implementation_status", "not_verified"))
        rows.append(
            TraceabilityRow(
                requirement_id=req.entity_id,
                requirement_name=req.name,
                status=str(req.attributes.get("status", "documented")),
                implementation_status=impl_status,
                documentation_covered=doc_covered,
                architecture_components=arch,
                api_endpoints=apis,
                database_entities=dbs,
                test_cases=tcs,
                document_sections=secs,
                gaps=gaps,
                assumption_only=is_assumption,
            )
        )

    orphaned_components = sorted(
        e.name for e in arch_components if e.entity_id not in linked_arch_ids
    )
    unmapped_tests = sorted(e.name for e in tests if e.entity_id not in linked_test_ids)

    return TraceabilityReport(
        project_id=project_id,
        total_requirements=len(requirements),
        covered_requirements=len(requirements) - len(uncovered),
        uncovered_requirements=uncovered,
        missing_design=missing_design,
        missing_api=missing_api,
        missing_tests=missing_tests,
        assumption_only_requirements=assumption_only,
        orphaned_components=orphaned_components,
        unmapped_tests=unmapped_tests,
        rows=rows,
    )
