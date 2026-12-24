"""Deterministic project knowledge graph utilities and bounded dependency traversal."""

from __future__ import annotations

from collections import deque
from uuid import UUID, uuid5

from app.intelligence.schemas import (
    DependencyImpactItem,
    DependencyPathStep,
    EntityType,
    ImpactCategory,
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
    RelationshipType,
)

_ENTITY_NAMESPACE = UUID("8b7e3c1a-2d4f-4e6a-9c8b-1a2b3c4d5e6f")
_REL_NAMESPACE = UUID("9c8d4e2b-3e5a-4f7b-8d9c-2b3c4d5e6f7a")

# Edges that propagate change downstream from source entity -> affected target entity.
# Note: in this model, `from_entity_id` is typically the dependent OR `to_entity_id` is the target:
# - implements / derives_from / depends_on / tested_by / documents:
#   if X implements R, changing R affects X (reverse edge).
# - supersedes / constrains / references:
#   changing A affects B (forward edge).
_FORWARD_PROPAGATION: frozenset[RelationshipType] = frozenset(
    {"supersedes", "constrains", "references", "contradicts"}
)
_REVERSE_PROPAGATION: frozenset[RelationshipType] = frozenset(
    {"derives_from", "implements", "depends_on", "documents", "tested_by", "references"}
)


def stable_entity_id(project_id: UUID, entity_type: EntityType, name: str) -> UUID:
    normalized = " ".join(name.strip().lower().split())
    return uuid5(_ENTITY_NAMESPACE, f"{project_id}|{entity_type}|{normalized}")


def stable_relationship_id(
    project_id: UUID,
    from_entity_id: UUID,
    to_entity_id: UUID,
    relationship_type: RelationshipType,
) -> UUID:
    return uuid5(
        _REL_NAMESPACE,
        f"{project_id}|{from_entity_id}|{relationship_type}|{to_entity_id}",
    )


def traverse_dependencies(
    *,
    project_id: UUID,
    root_entity_ids: list[UUID],
    entities: dict[UUID, KnowledgeEntityRecord],
    relationships: list[KnowledgeRelationshipRecord],
    max_depth: int = 5,
) -> tuple[list[DependencyImpactItem], int]:
    """Bounded deterministic BFS with cycle detection and strict project isolation.

    Returns ``(impact_items, cycles_detected)``.
    """
    scoped_entities = {eid: ent for eid, ent in entities.items() if ent.project_id == project_id}
    scoped_rels = [
        rel
        for rel in relationships
        if rel.project_id == project_id
        and rel.from_entity_id in scoped_entities
        and rel.to_entity_id in scoped_entities
    ]

    # Build deterministic adjacency list: node -> list[(neighbor, rel)]
    adj: dict[UUID, list[tuple[UUID, KnowledgeRelationshipRecord]]] = {}
    for rel in sorted(
        scoped_rels,
        key=lambda r: (str(r.from_entity_id), r.relationship_type, str(r.to_entity_id)),
    ):
        if rel.relationship_type in _FORWARD_PROPAGATION:
            adj.setdefault(rel.from_entity_id, []).append((rel.to_entity_id, rel))
        if rel.relationship_type in _REVERSE_PROPAGATION:
            adj.setdefault(rel.to_entity_id, []).append((rel.from_entity_id, rel))

    queue: deque[tuple[UUID, int, list[DependencyPathStep], bool]] = deque()
    visited: dict[UUID, int] = {}
    impacts: list[DependencyImpactItem] = []
    cycles_detected = 0

    for root_id in sorted(set(root_entity_ids), key=str):
        root = scoped_entities.get(root_id)
        if root is None:
            continue
        visited[root_id] = 0
        start_step = DependencyPathStep(
            entity_id=root.entity_id,
            entity_type=root.entity_type,
            name=root.name,
            confidence=root.confidence,
        )
        impacts.append(
            DependencyImpactItem(
                entity_id=root.entity_id,
                entity_type=root.entity_type,
                name=root.name,
                impact="direct",
                depth=0,
                uncertain=False,
                path=[start_step],
                document_id=UUID(root.attributes["document_id"])
                if root.attributes.get("document_id")
                else None,
                section_id=root.attributes.get("section_id"),
                explanation=f"Root changed entity: {root.name}",
            )
        )
        queue.append((root_id, 0, [start_step], False))

    while queue:
        current_id, depth, path, path_uncertain = queue.popleft()
        if depth >= max_depth:
            continue
        for neighbor_id, rel in adj.get(current_id, []):
            neighbor = scoped_entities.get(neighbor_id)
            if neighbor is None:
                continue
            if any(step.entity_id == neighbor_id for step in path):
                cycles_detected += 1
                continue
            next_depth = depth + 1
            if neighbor_id in visited and visited[neighbor_id] <= next_depth:
                continue
            visited[neighbor_id] = next_depth
            edge_uncertain = rel.origin in {"ai_inferred", "unresolved"} or rel.confidence < 0.65
            uncertain = path_uncertain or edge_uncertain
            step = DependencyPathStep(
                entity_id=neighbor.entity_id,
                entity_type=neighbor.entity_type,
                name=neighbor.name,
                via_relationship=rel.relationship_type,
                origin=rel.origin,
                confidence=rel.confidence,
            )
            new_path = [*path, step]
            impact_cat: ImpactCategory
            if uncertain:
                impact_cat = "potential"
            elif next_depth == 1:
                impact_cat = "direct"
            else:
                impact_cat = "indirect"
            path_desc = " -> ".join(
                f"{s.name}"
                if s.via_relationship is None
                else f"--[{s.via_relationship}]--> {s.name}"
                for s in new_path
            )
            impacts.append(
                DependencyImpactItem(
                    entity_id=neighbor.entity_id,
                    entity_type=neighbor.entity_type,
                    name=neighbor.name,
                    impact=impact_cat,
                    depth=next_depth,
                    uncertain=uncertain,
                    path=new_path,
                    document_id=UUID(neighbor.attributes["document_id"])
                    if neighbor.attributes.get("document_id")
                    else None,
                    section_id=neighbor.attributes.get("section_id"),
                    explanation=f"Affected via dependency path: {path_desc}",
                )
            )
            queue.append((neighbor_id, next_depth, new_path, uncertain))

    impacts.sort(key=lambda item: (item.depth, item.entity_type, item.name))
    return impacts, cycles_detected
