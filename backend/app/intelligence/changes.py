"""Source change detection and dependency-backed impact report builder."""

from __future__ import annotations

import hashlib
from uuid import UUID, uuid4

from app.intelligence.consistency import analyze_consistency
from app.intelligence.graph import traverse_dependencies
from app.intelligence.schemas import (
    BlockDiffItem,
    ImpactCategory,
    ImpactReportRecord,
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
    SourceChangeRecord,
)


def _norm(text: str) -> str:
    return " ".join(text.strip().split())


def diff_source_blocks(
    *,
    project_id: UUID,
    source_id: UUID,
    old_version: int,
    new_version: int,
    old_blocks: list[tuple[UUID | None, str, list[str]]],
    new_blocks: list[tuple[UUID | None, str, list[str]]],
) -> SourceChangeRecord:
    """Compare old and new source block snapshots without losing historical evidence."""
    old_by_id = {bid: (content, hp) for bid, content, hp in old_blocks if bid is not None}
    new_by_id = {bid: (content, hp) for bid, content, hp in new_blocks if bid is not None}

    diffs: list[BlockDiffItem] = []
    added = 0
    modified = 0
    removed = 0
    meaningful = False

    for bid, (new_c, hp) in new_by_id.items():
        if bid not in old_by_id:
            added += 1
            meaningful = True
            diffs.append(
                BlockDiffItem(
                    block_id=bid,
                    change_type="added",
                    new_content=new_c,
                    heading_path=list(hp),
                    meaningful=True,
                )
            )
        else:
            old_c, _old_hp = old_by_id[bid]
            if old_c != new_c:
                # Whitespace/formatting-only changes are marked non-meaningful.
                is_meaningful = _norm(old_c).lower() != _norm(new_c).lower()
                if is_meaningful:
                    meaningful = True
                modified += 1
                diffs.append(
                    BlockDiffItem(
                        block_id=bid,
                        change_type="modified",
                        old_content=old_c,
                        new_content=new_c,
                        heading_path=list(hp),
                        meaningful=is_meaningful,
                    )
                )

    for bid, (old_c, hp) in old_by_id.items():
        if bid not in new_by_id:
            removed += 1
            meaningful = True
            diffs.append(
                BlockDiffItem(
                    block_id=bid,
                    change_type="removed",
                    old_content=old_c,
                    heading_path=list(hp),
                    meaningful=True,
                )
            )

    old_hash = hashlib.sha256("\n".join(c for _, c, _ in old_blocks).encode("utf-8")).hexdigest()
    new_hash = hashlib.sha256("\n".join(c for _, c, _ in new_blocks).encode("utf-8")).hexdigest()

    if not diffs:
        summary = "No block changes detected."
    elif not meaningful:
        summary = f"Formatting-only change across {modified} block(s); no meaningful impact."
    else:
        summary = f"Detected {added} added, {modified} modified, and {removed} removed block(s)."

    return SourceChangeRecord(
        change_id=uuid4(),
        project_id=project_id,
        source_id=source_id,
        old_version=old_version,
        new_version=new_version,
        old_content_hash=old_hash,
        new_content_hash=new_hash,
        added_blocks=added,
        modified_blocks=modified,
        removed_blocks=removed,
        meaningful=meaningful,
        block_diffs=diffs,
        summary=summary,
    )


def build_impact_report(
    *,
    project_id: UUID,
    root_entity_ids: list[UUID],
    entities: list[KnowledgeEntityRecord],
    relationships: list[KnowledgeRelationshipRecord],
    change: SourceChangeRecord | None = None,
    max_depth: int = 5,
) -> ImpactReportRecord:
    """Compute bounded impact analysis and ordered update plan from changed entities."""
    by_id = {e.entity_id: e for e in entities if e.project_id == project_id}
    all_sections = sorted(
        {
            str(e.attributes.get("section_id", e.name))
            for e in by_id.values()
            if e.entity_type == "document_section"
        }
    )

    if change is not None and not change.meaningful:
        return ImpactReportRecord(
            report_id=uuid4(),
            project_id=project_id,
            change_id=change.change_id,
            root_entity_ids=root_entity_ids,
            overall_impact="none",
            summary="Source change has no meaningful impact on existing documents.",
            affected_entities=[],
            affected_sections=[],
            unaffected_sections=all_sections,
            secondary_findings=[],
            ordered_update_plan=[],
            max_depth=max_depth,
            cycles_detected=0,
        )

    impacts, cycles = traverse_dependencies(
        project_id=project_id,
        root_entity_ids=root_entity_ids,
        entities=by_id,
        relationships=relationships,
        max_depth=max_depth,
    )
    affected_sections = sorted(
        {
            str(item.section_id or item.name)
            for item in impacts
            if item.entity_type == "document_section"
        }
    )
    unaffected_sections = [s for s in all_sections if s not in affected_sections]

    overall: ImpactCategory = "none"
    if any(i.impact == "direct" for i in impacts):
        overall = "direct"
    elif any(i.impact == "indirect" for i in impacts):
        overall = "indirect"
    elif any(i.impact == "potential" for i in impacts):
        overall = "potential"

    secondary = analyze_consistency(
        project_id=project_id,
        entities=list(by_id.values()),
        relationships=relationships,
    )
    ordered_plan = [
        f"{item.depth}. [{item.entity_type}] {item.name}"
        for item in impacts
        if item.entity_type
        in {
            "requirement",
            "technical_decision",
            "architecture_component",
            "database_entity",
            "api_endpoint",
            "test_case",
            "document_section",
        }
    ]
    return ImpactReportRecord(
        report_id=uuid4(),
        project_id=project_id,
        change_id=change.change_id if change else None,
        root_entity_ids=root_entity_ids,
        overall_impact=overall,
        summary=(
            f"Impact '{overall}': {len(impacts)} entity(ies) and "
            f"{len(affected_sections)} section(s) affected; "
            f"{len(unaffected_sections)} section(s) preserved."
        ),
        affected_entities=impacts,
        affected_sections=affected_sections,
        unaffected_sections=unaffected_sections,
        secondary_findings=secondary,
        ordered_update_plan=ordered_plan,
        max_depth=max_depth,
        cycles_detected=cycles,
    )
