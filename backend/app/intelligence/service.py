"""Database-backed Phase 6 document intelligence, consistency, impact and proposal service."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.generation.models import DocumentGeneration, GeneratedDocument
from app.ingestion.models import Source, SourceBlock
from app.intelligence.changes import build_impact_report, diff_source_blocks
from app.intelligence.consistency import analyze_consistency
from app.intelligence.errors import IntelligenceError
from app.intelligence.graph import stable_entity_id, stable_relationship_id
from app.intelligence.models import (
    ConsistencyFinding,
    DocumentUpdateProposal,
    ImpactReport,
    KnowledgeEntity,
    KnowledgeRelationship,
    SectionVersionHistory,
    SourceChange,
)
from app.intelligence.proposals import (
    build_section_proposal,
    compare_canonical_documents,
    extract_section_text,
)
from app.intelligence.schemas import (
    ConsistencyFindingRecord,
    DocumentVersionCompareResponse,
    EvidenceLink,
    FindingStatus,
    ImpactAnalyzeRequest,
    ImpactReportRecord,
    KnowledgeEntityCreateRequest,
    KnowledgeEntityRecord,
    KnowledgeRelationshipCreateRequest,
    KnowledgeRelationshipRecord,
    ProposalDecisionRequest,
    ProposalGenerateRequest,
    SourceChangeRecord,
    SourceVersionRegisterRequest,
    TraceabilityReport,
    UpdateProposalRecord,
)
from app.intelligence.traceability import build_traceability_report
from app.retrieval.schemas import RetrievalQueryRequest
from app.retrieval.service import project_has_indexed_sources, query_project_chunks


def _now() -> datetime:
    return datetime.now(UTC)


def _entity_record(row: KnowledgeEntity) -> KnowledgeEntityRecord:
    return KnowledgeEntityRecord(
        entity_id=row.id,
        project_id=row.project_id,
        entity_type=row.entity_type,  # type: ignore[arg-type]
        name=row.name,
        description=row.description,
        attributes=dict(row.attributes or {}),
        provenance=[EvidenceLink.model_validate(e) for e in (row.provenance or [])],
        confidence=float(row.confidence),
        verification_status=row.verification_status,  # type: ignore[arg-type]
        version=int(row.version),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _rel_record(row: KnowledgeRelationship) -> KnowledgeRelationshipRecord:
    return KnowledgeRelationshipRecord(
        relationship_id=row.id,
        project_id=row.project_id,
        from_entity_id=row.from_entity_id,
        to_entity_id=row.to_entity_id,
        relationship_type=row.relationship_type,  # type: ignore[arg-type]
        origin=row.origin,  # type: ignore[arg-type]
        confidence=float(row.confidence),
        evidence=[EvidenceLink.model_validate(e) for e in (row.evidence or [])],
        description=row.description,
        created_at=row.created_at,
    )


def _finding_record(row: ConsistencyFinding) -> ConsistencyFindingRecord:
    return ConsistencyFindingRecord(
        finding_id=row.id,
        project_id=row.project_id,
        category=row.category,  # type: ignore[arg-type]
        severity=row.severity,  # type: ignore[arg-type]
        affected_documents=list(row.affected_documents or []),
        affected_sections=list(row.affected_sections or []),
        claims=list(row.claims or []),
        evidence=[EvidenceLink.model_validate(e) for e in (row.evidence or [])],
        explanation=row.explanation,
        confidence=float(row.confidence),
        suggested_resolution=row.suggested_resolution,
        status=row.status,  # type: ignore[arg-type]
        check_kind=row.check_kind,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _change_record(row: SourceChange) -> SourceChangeRecord:
    return SourceChangeRecord(
        change_id=row.id,
        project_id=row.project_id,
        source_id=row.source_id,
        old_version=row.old_version,
        new_version=row.new_version,
        old_content_hash=row.old_content_hash,
        new_content_hash=row.new_content_hash,
        added_blocks=row.added_blocks,
        modified_blocks=row.modified_blocks,
        removed_blocks=row.removed_blocks,
        meaningful=bool(row.meaningful),
        block_diffs=row.block_diffs or [],
        summary=row.summary,
        created_at=row.created_at,
    )


def _proposal_record(row: DocumentUpdateProposal) -> UpdateProposalRecord:
    return UpdateProposalRecord(
        proposal_id=row.id,
        project_id=row.project_id,
        document_id=row.document_id,
        section_id=row.section_id,
        section_title=row.section_title,
        proposal_type=row.proposal_type,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        base_document_version=row.base_document_version,
        resulting_document_version=row.resulting_document_version,
        original_content=row.original_content,
        proposed_content=row.proposed_content,
        original_origin=row.original_origin,  # type: ignore[arg-type]
        reason=row.reason,
        what_changed=row.what_changed,
        evidence=[EvidenceLink.model_validate(e) for e in (row.evidence or [])],
        validation_passed=bool(row.validation_passed),
        validation_issues=list(row.validation_issues or []),
        impact_report_id=row.impact_report_id,
        manual_edit_preserved=bool(row.manual_edit_preserved),
        decision_note=row.decision_note,
        created_at=row.created_at,
        decided_at=row.decided_at,
    )


async def _load_graph(
    session: AsyncSession, project_id: UUID
) -> tuple[list[KnowledgeEntityRecord], list[KnowledgeRelationshipRecord]]:
    ent_rows = (
        (
            await session.execute(
                select(KnowledgeEntity)
                .where(KnowledgeEntity.project_id == project_id)
                .order_by(KnowledgeEntity.entity_type, KnowledgeEntity.name)
            )
        )
        .scalars()
        .all()
    )
    rel_rows = (
        (
            await session.execute(
                select(KnowledgeRelationship).where(KnowledgeRelationship.project_id == project_id)
            )
        )
        .scalars()
        .all()
    )
    return [_entity_record(r) for r in ent_rows], [_rel_record(r) for r in rel_rows]


# ------------------------------------------------------------------
# Knowledge Entities & Relationships
# ------------------------------------------------------------------


async def create_or_update_entity(
    session: AsyncSession,
    project_id: UUID,
    request: KnowledgeEntityCreateRequest,
) -> KnowledgeEntityRecord:
    eid = stable_entity_id(project_id, request.entity_type, request.name)
    existing = (
        await session.execute(
            select(KnowledgeEntity).where(
                KnowledgeEntity.id == eid, KnowledgeEntity.project_id == project_id
            )
        )
    ).scalar_one_or_none()
    now = _now()
    if existing is None:
        row = KnowledgeEntity(
            id=eid,
            project_id=project_id,
            entity_type=request.entity_type,
            name=request.name.strip(),
            description=request.description,
            attributes=dict(request.attributes),
            provenance=[e.model_dump(mode="json") for e in request.provenance],
            confidence=request.confidence,
            verification_status=request.verification_status,
            version=1,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        existing.description = request.description
        existing.attributes = dict(request.attributes)
        existing.provenance = [e.model_dump(mode="json") for e in request.provenance]
        existing.confidence = request.confidence
        existing.verification_status = request.verification_status
        existing.version = int(existing.version) + 1
        existing.updated_at = now
        row = existing
    await session.commit()
    await session.refresh(row)
    return _entity_record(row)


async def list_entities(
    session: AsyncSession,
    project_id: UUID,
    *,
    entity_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[KnowledgeEntityRecord]:
    filters = [KnowledgeEntity.project_id == project_id]
    if entity_type:
        filters.append(KnowledgeEntity.entity_type == entity_type)
    rows = (
        (
            await session.execute(
                select(KnowledgeEntity)
                .where(*filters)
                .order_by(KnowledgeEntity.entity_type, KnowledgeEntity.name)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return [_entity_record(r) for r in rows]


async def get_entity(
    session: AsyncSession, project_id: UUID, entity_id: UUID
) -> KnowledgeEntityRecord:
    row = (
        await session.execute(
            select(KnowledgeEntity).where(
                KnowledgeEntity.id == entity_id,
                KnowledgeEntity.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise IntelligenceError("entity_not_found", "Knowledge entity not found.", 404)
    return _entity_record(row)


async def create_relationship(
    session: AsyncSession,
    project_id: UUID,
    request: KnowledgeRelationshipCreateRequest,
) -> KnowledgeRelationshipRecord:
    for eid in (request.from_entity_id, request.to_entity_id):
        exists = await session.scalar(
            select(KnowledgeEntity.id).where(
                KnowledgeEntity.id == eid, KnowledgeEntity.project_id == project_id
            )
        )
        if exists is None:
            raise IntelligenceError(
                "entity_not_found",
                "One or both relationship entities were not found in this project.",
                404,
            )
    rid = stable_relationship_id(
        project_id,
        request.from_entity_id,
        request.to_entity_id,
        request.relationship_type,
    )
    existing = (
        await session.execute(
            select(KnowledgeRelationship).where(
                KnowledgeRelationship.id == rid,
                KnowledgeRelationship.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        row = KnowledgeRelationship(
            id=rid,
            project_id=project_id,
            from_entity_id=request.from_entity_id,
            to_entity_id=request.to_entity_id,
            relationship_type=request.relationship_type,
            origin=request.origin,
            confidence=request.confidence,
            evidence=[e.model_dump(mode="json") for e in request.evidence],
            description=request.description,
            created_at=_now(),
        )
        session.add(row)
    else:
        existing.origin = request.origin
        existing.confidence = request.confidence
        existing.evidence = [e.model_dump(mode="json") for e in request.evidence]
        existing.description = request.description
        row = existing
    await session.commit()
    await session.refresh(row)
    return _rel_record(row)


async def list_relationships(
    session: AsyncSession,
    project_id: UUID,
    *,
    entity_id: UUID | None = None,
) -> list[KnowledgeRelationshipRecord]:
    stmt = select(KnowledgeRelationship).where(KnowledgeRelationship.project_id == project_id)
    if entity_id is not None:
        stmt = stmt.where(
            (KnowledgeRelationship.from_entity_id == entity_id)
            | (KnowledgeRelationship.to_entity_id == entity_id)
        )
    rows = (await session.execute(stmt)).scalars().all()
    return [_rel_record(r) for r in rows]


# ------------------------------------------------------------------
# Traceability & Consistency
# ------------------------------------------------------------------


async def get_traceability_report(session: AsyncSession, project_id: UUID) -> TraceabilityReport:
    entities, rels = await _load_graph(session, project_id)
    return build_traceability_report(project_id=project_id, entities=entities, relationships=rels)


async def run_consistency_analysis(
    session: AsyncSession, project_id: UUID
) -> list[ConsistencyFindingRecord]:
    entities, rels = await _load_graph(session, project_id)
    computed = analyze_consistency(project_id=project_id, entities=entities, relationships=rels)
    now = _now()
    for finding in computed:
        existing = (
            await session.execute(
                select(ConsistencyFinding).where(
                    ConsistencyFinding.id == finding.finding_id,
                    ConsistencyFinding.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                ConsistencyFinding(
                    id=finding.finding_id,
                    project_id=project_id,
                    category=finding.category,
                    severity=finding.severity,
                    affected_documents=finding.affected_documents,
                    affected_sections=finding.affected_sections,
                    claims=finding.claims,
                    evidence=[e.model_dump(mode="json") for e in finding.evidence],
                    explanation=finding.explanation,
                    confidence=finding.confidence,
                    suggested_resolution=finding.suggested_resolution,
                    status="open",
                    check_kind=finding.check_kind,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            existing.severity = finding.severity
            existing.affected_documents = finding.affected_documents
            existing.affected_sections = finding.affected_sections
            existing.claims = finding.claims
            existing.evidence = [e.model_dump(mode="json") for e in finding.evidence]
            existing.explanation = finding.explanation
            existing.confidence = finding.confidence
            existing.suggested_resolution = finding.suggested_resolution
            existing.updated_at = now
    await session.commit()
    return await list_findings(session, project_id)


async def list_findings(
    session: AsyncSession,
    project_id: UUID,
    *,
    status: str | None = None,
) -> list[ConsistencyFindingRecord]:
    filters = [ConsistencyFinding.project_id == project_id]
    if status:
        filters.append(ConsistencyFinding.status == status)
    rows = (
        (
            await session.execute(
                select(ConsistencyFinding)
                .where(*filters)
                .order_by(ConsistencyFinding.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_finding_record(r) for r in rows]


async def get_finding(
    session: AsyncSession, project_id: UUID, finding_id: UUID
) -> ConsistencyFindingRecord:
    row = (
        await session.execute(
            select(ConsistencyFinding).where(
                ConsistencyFinding.id == finding_id,
                ConsistencyFinding.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise IntelligenceError("finding_not_found", "Consistency finding not found.", 404)
    return _finding_record(row)


async def update_finding_status(
    session: AsyncSession,
    project_id: UUID,
    finding_id: UUID,
    status: FindingStatus,
) -> ConsistencyFindingRecord:
    row = (
        await session.execute(
            select(ConsistencyFinding).where(
                ConsistencyFinding.id == finding_id,
                ConsistencyFinding.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise IntelligenceError("finding_not_found", "Consistency finding not found.", 404)
    row.status = status
    row.updated_at = _now()
    await session.commit()
    await session.refresh(row)
    return _finding_record(row)


# ------------------------------------------------------------------
# Change Detection & Impact Analysis
# ------------------------------------------------------------------


async def register_source_change(
    session: AsyncSession,
    project_id: UUID,
    request: SourceVersionRegisterRequest,
) -> SourceChangeRecord:
    source = (
        await session.execute(
            select(Source).where(Source.id == request.source_id, Source.project_id == project_id)
        )
    ).scalar_one_or_none()
    if source is None:
        raise IntelligenceError("source_not_found", "Source not found in this project.", 404)

    existing_blocks = (
        (
            await session.execute(
                select(SourceBlock)
                .where(SourceBlock.source_id == source.id)
                .order_by(SourceBlock.order_index.asc())
            )
        )
        .scalars()
        .all()
    )
    old_tuples = [(b.id, b.content, list(b.heading_path or [])) for b in existing_blocks]
    target_block_id = request.block_id or (existing_blocks[0].id if existing_blocks else uuid4())
    new_tuples: list[tuple[UUID | None, str, list[str]]] = []
    replaced = False
    for bid, content, hp in old_tuples:
        if bid == target_block_id:
            new_tuples.append((bid, request.new_content, request.heading_path or hp))
            replaced = True
        else:
            new_tuples.append((bid, content, hp))
    if not replaced:
        new_tuples.append((target_block_id, request.new_content, list(request.heading_path)))

    prev_version = int(
        (
            await session.scalar(
                select(func.coalesce(func.max(SourceChange.new_version), 1)).where(
                    SourceChange.project_id == project_id,
                    SourceChange.source_id == source.id,
                )
            )
        )
        or 1
    )
    diff = diff_source_blocks(
        project_id=project_id,
        source_id=source.id,
        old_version=prev_version,
        new_version=prev_version + 1,
        old_blocks=old_tuples,
        new_blocks=new_tuples,
    )
    row = SourceChange(
        id=diff.change_id,
        project_id=project_id,
        source_id=source.id,
        old_version=diff.old_version,
        new_version=diff.new_version,
        old_content_hash=diff.old_content_hash,
        new_content_hash=diff.new_content_hash,
        added_blocks=diff.added_blocks,
        modified_blocks=diff.modified_blocks,
        removed_blocks=diff.removed_blocks,
        meaningful=diff.meaningful,
        block_diffs=[d.model_dump(mode="json") for d in diff.block_diffs],
        summary=diff.summary,
        created_at=_now(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _change_record(row)


async def list_source_changes(
    session: AsyncSession, project_id: UUID, *, source_id: UUID | None = None
) -> list[SourceChangeRecord]:
    filters = [SourceChange.project_id == project_id]
    if source_id is not None:
        filters.append(SourceChange.source_id == source_id)
    rows = (
        (
            await session.execute(
                select(SourceChange).where(*filters).order_by(SourceChange.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_change_record(r) for r in rows]


async def run_impact_analysis(
    session: AsyncSession,
    project_id: UUID,
    request: ImpactAnalyzeRequest,
) -> ImpactReportRecord:
    change_rec: SourceChangeRecord | None = None
    if request.change_id is not None:
        chg_row = (
            await session.execute(
                select(SourceChange).where(
                    SourceChange.id == request.change_id,
                    SourceChange.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if chg_row is None:
            raise IntelligenceError("change_not_found", "Source change not found.", 404)
        change_rec = _change_record(chg_row)

    entities, rels = await _load_graph(session, project_id)
    root_ids = list(request.root_entity_ids)
    # If no explicit root entities supplied and a meaningful change exists, match provenance.
    if not root_ids and change_rec is not None and change_rec.meaningful:
        changed_block_ids = {d.block_id for d in change_rec.block_diffs if d.block_id is not None}
        for ent in entities:
            for ev in ent.provenance:
                if ev.source_id == change_rec.source_id or (
                    ev.block_id is not None and ev.block_id in changed_block_ids
                ):
                    root_ids.append(ent.entity_id)
                    break

    report = build_impact_report(
        project_id=project_id,
        root_entity_ids=root_ids,
        entities=entities,
        relationships=rels,
        change=change_rec,
        max_depth=request.max_depth,
    )
    session.add(
        ImpactReport(
            id=report.report_id,
            project_id=project_id,
            change_id=report.change_id,
            root_entity_ids=[str(eid) for eid in report.root_entity_ids],
            overall_impact=report.overall_impact,
            summary=report.summary,
            report_payload=report.model_dump(mode="json"),
            max_depth=report.max_depth,
            cycles_detected=report.cycles_detected,
            created_at=report.created_at,
        )
    )
    await session.commit()
    return report


async def list_impact_reports(session: AsyncSession, project_id: UUID) -> list[ImpactReportRecord]:
    rows = (
        (
            await session.execute(
                select(ImpactReport)
                .where(ImpactReport.project_id == project_id)
                .order_by(ImpactReport.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [ImpactReportRecord.model_validate(r.report_payload) for r in rows]


# ------------------------------------------------------------------
# Selective Update Proposals, Approval, Versioning & Rollback
# ------------------------------------------------------------------


async def generate_proposals(
    session: AsyncSession,
    project_id: UUID,
    request: ProposalGenerateRequest,
    settings: Settings,
) -> list[UpdateProposalRecord]:
    doc_row = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == request.document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if doc_row is None:
        raise IntelligenceError("document_not_found", "Generated document not found.", 404)

    doc_payload = doc_row.document or {}
    sections = doc_payload.get("sections", [])
    target_ids = set(request.section_ids)
    if not target_ids and request.impact_report_id is not None:
        imp_row = (
            await session.execute(
                select(ImpactReport).where(
                    ImpactReport.id == request.impact_report_id,
                    ImpactReport.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if imp_row is not None:
            payload = imp_row.report_payload or {}
            target_ids = set(payload.get("affected_sections", []))

    # Optionally retrieve latest supporting evidence using Phase 5 hybrid search.
    source_rows = (
        (await session.execute(select(Source.id).where(Source.project_id == project_id)))
        .scalars()
        .all()
    )
    can_retrieve = await project_has_indexed_sources(session, project_id, list(source_rows))

    created: list[UpdateProposalRecord] = []
    for sec in sections:
        if not isinstance(sec, dict):
            continue
        sid = str(sec.get("section_id", ""))
        if not sid or (target_ids and sid not in target_ids):
            continue
        title = str(sec.get("title", sid))
        orig_text = extract_section_text(sec)
        origin = str((sec.get("metadata") or {}).get("content_origin", "ai_generated"))
        if origin not in {"ai_generated", "user_edited", "source_derived", "accepted_proposal"}:
            origin = "ai_generated"

        evidence: list[EvidenceLink] = []
        if can_retrieve:
            try:
                rag = await query_project_chunks(
                    session,
                    project_id=project_id,
                    request=RetrievalQueryRequest(
                        query=f"{title} {request.reason}".strip()[:500],
                        mode="hybrid",
                        top_k=3,
                    ),
                    settings=settings,
                )
                for hit in rag.hits:
                    evidence.append(
                        EvidenceLink(
                            source_id=hit.source_id,
                            block_id=hit.source_block_ids[0] if hit.source_block_ids else None,
                            document_id=doc_row.id,
                            section_id=sid,
                            excerpt=hit.content[:240],
                            locator=" > ".join(hit.heading_path) if hit.heading_path else None,
                        )
                    )
            except Exception:
                evidence = []

        if evidence:
            proposed_text = (
                f"{orig_text}\n\n[Proposed update — {request.reason}]\n"
                f"Latest source evidence: {evidence[0].excerpt}"
            ).strip()
        else:
            proposed_text = (
                f"{orig_text}\n\n[Proposed update — {request.reason} "
                "(no indexed evidence available; review manually)]"
            ).strip()

        prop = build_section_proposal(
            project_id=project_id,
            document_id=doc_row.id,
            base_document_version=doc_row.version,
            section_id=sid,
            section_title=title,
            original_content=orig_text,
            proposed_content=proposed_text,
            reason=request.reason,
            evidence=evidence,
            original_origin=origin,  # type: ignore[arg-type]
            impact_report_id=request.impact_report_id,
        )
        session.add(
            DocumentUpdateProposal(
                id=prop.proposal_id,
                project_id=project_id,
                document_id=prop.document_id,
                section_id=prop.section_id,
                section_title=prop.section_title,
                proposal_type=prop.proposal_type,
                status="pending",
                base_document_version=prop.base_document_version,
                original_content=prop.original_content,
                proposed_content=prop.proposed_content,
                original_origin=prop.original_origin,
                reason=prop.reason,
                what_changed=prop.what_changed,
                evidence=[e.model_dump(mode="json") for e in prop.evidence],
                validation_passed=prop.validation_passed,
                validation_issues=prop.validation_issues,
                impact_report_id=prop.impact_report_id,
                manual_edit_preserved=prop.manual_edit_preserved,
                created_at=prop.created_at,
            )
        )
        created.append(prop)
    await session.commit()
    return created


async def list_proposals(
    session: AsyncSession, project_id: UUID, *, status: str | None = None
) -> list[UpdateProposalRecord]:
    filters = [DocumentUpdateProposal.project_id == project_id]
    if status:
        filters.append(DocumentUpdateProposal.status == status)
    rows = (
        (
            await session.execute(
                select(DocumentUpdateProposal)
                .where(*filters)
                .order_by(DocumentUpdateProposal.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_proposal_record(r) for r in rows]


async def get_proposal(
    session: AsyncSession, project_id: UUID, proposal_id: UUID
) -> UpdateProposalRecord:
    row = (
        await session.execute(
            select(DocumentUpdateProposal).where(
                DocumentUpdateProposal.id == proposal_id,
                DocumentUpdateProposal.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise IntelligenceError("proposal_not_found", "Update proposal not found.", 404)
    return _proposal_record(row)


async def approve_proposal(
    session: AsyncSession,
    project_id: UUID,
    proposal_id: UUID,
    request: ProposalDecisionRequest,
) -> UpdateProposalRecord:
    prop = (
        await session.execute(
            select(DocumentUpdateProposal).where(
                DocumentUpdateProposal.id == proposal_id,
                DocumentUpdateProposal.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if prop is None:
        raise IntelligenceError("proposal_not_found", "Update proposal not found.", 404)
    if prop.status != "pending":
        raise IntelligenceError(
            "proposal_already_decided",
            f"Proposal is already '{prop.status}'.",
            409,
        )
    if prop.original_origin == "user_edited" and not request.force_overwrite_manual_edit:
        raise IntelligenceError(
            "manual_edit_protected",
            "Section contains manual user edits; pass "
            "force_overwrite_manual_edit=true to overwrite.",
            409,
        )

    base_doc = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == prop.document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if base_doc is None:
        raise IntelligenceError("document_not_found", "Base document not found.", 404)

    max_version = int(
        (
            await session.scalar(
                select(func.coalesce(func.max(GeneratedDocument.version), 0)).where(
                    GeneratedDocument.plan_id == base_doc.plan_id,
                    GeneratedDocument.project_id == project_id,
                )
            )
        )
        or 0
    )
    new_version = max_version + 1
    new_gen_id = uuid4()
    new_doc_id = uuid4()
    now = _now()

    # Create a lightweight completed generation row so FK + unique(generation_id) stay valid.
    session.add(
        DocumentGeneration(
            id=new_gen_id,
            project_id=project_id,
            plan_id=base_doc.plan_id,
            status="completed",
            stage="completed",
            provider="proposal",
            model="selective-update",
            options={"proposal_id": str(prop.id)},
            progress={"stage": "completed", "total_sections": base_doc.section_count},
            usage={},
            report={"accepted_proposal_id": str(prop.id), "section_id": prop.section_id},
            errors=[],
            cancel_requested=False,
            document_id=new_doc_id,
            document_version=new_version,
            created_at=now,
            started_at=now,
            finished_at=now,
            updated_at=now,
        )
    )
    await session.flush()

    updated_payload = copy.deepcopy(base_doc.document or {})
    meta = dict(updated_payload.get("metadata") or {})
    meta["document_id"] = str(new_doc_id)
    meta["generation_id"] = str(new_gen_id)
    meta["version"] = new_version
    updated_payload["metadata"] = meta

    for sec in updated_payload.get("sections", []):
        if isinstance(sec, dict) and str(sec.get("section_id")) == prop.section_id:
            sec["blocks"] = [
                {
                    "block_type": "paragraph",
                    "text": prop.proposed_content,
                    "provenance_kind": "source_excerpt" if prop.evidence else "unresolved",
                    "evidence_refs": [
                        {
                            "source_id": e["source_id"],
                            "block_id": e["block_id"],
                            "excerpt": str(e.get("excerpt", ""))[:300],
                            "locator": e.get("locator"),
                        }
                        for e in (prop.evidence or [])
                        if e.get("source_id") and e.get("block_id")
                    ],
                    "citation_ids": [],
                    "metadata": {
                        "content_origin": "accepted_proposal",
                        "proposal_id": str(prop.id),
                    },
                }
            ]
            sec_meta = dict(sec.get("metadata") or {})
            sec_meta["content_origin"] = "accepted_proposal"
            sec["metadata"] = sec_meta

    new_doc = GeneratedDocument(
        id=new_doc_id,
        project_id=project_id,
        plan_id=base_doc.plan_id,
        generation_id=new_gen_id,
        version=new_version,
        status=base_doc.status,
        schema_version="1.0",
        title=base_doc.title,
        document_type=base_doc.document_type,
        section_count=base_doc.section_count,
        valid=base_doc.valid,
        provider="proposal",
        model="selective-update",
        document=updated_payload,
        validation=dict(base_doc.validation or {}),
        document_metadata=meta,
        created_at=now,
    )
    session.add(new_doc)
    await session.flush()

    session.add(
        SectionVersionHistory(
            id=uuid4(),
            project_id=project_id,
            document_id=new_doc_id,
            plan_id=base_doc.plan_id,
            document_version=new_version,
            section_id=prop.section_id,
            origin="accepted_proposal",
            content_text=prop.proposed_content,
            proposal_id=prop.id,
            change_summary=prop.what_changed,
            created_at=now,
        )
    )

    prop.status = "approved"
    prop.resulting_document_version = new_version
    prop.decision_note = request.note
    prop.decided_at = now
    prop.manual_edit_preserved = not (
        prop.original_origin == "user_edited" and request.force_overwrite_manual_edit
    )
    await session.commit()
    await session.refresh(prop)
    return _proposal_record(prop)


async def reject_proposal(
    session: AsyncSession,
    project_id: UUID,
    proposal_id: UUID,
    request: ProposalDecisionRequest,
) -> UpdateProposalRecord:
    prop = (
        await session.execute(
            select(DocumentUpdateProposal).where(
                DocumentUpdateProposal.id == proposal_id,
                DocumentUpdateProposal.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if prop is None:
        raise IntelligenceError("proposal_not_found", "Update proposal not found.", 404)
    if prop.status != "pending":
        raise IntelligenceError(
            "proposal_already_decided",
            f"Proposal is already '{prop.status}'.",
            409,
        )
    prop.status = "rejected"
    prop.decision_note = request.note
    prop.decided_at = _now()
    await session.commit()
    await session.refresh(prop)
    return _proposal_record(prop)


async def compare_document_versions(
    session: AsyncSession,
    project_id: UUID,
    from_document_id: UUID,
    to_document_id: UUID,
) -> DocumentVersionCompareResponse:
    from_doc = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == from_document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    to_doc = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == to_document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if from_doc is None or to_doc is None:
        raise IntelligenceError("document_not_found", "Document version not found.", 404)
    changed, unchanged, diffs = compare_canonical_documents(
        old_doc=from_doc.document or {},
        new_doc=to_doc.document or {},
    )
    return DocumentVersionCompareResponse(
        project_id=project_id,
        plan_id=from_doc.plan_id,
        from_document_id=from_doc.id,
        from_version=from_doc.version,
        to_document_id=to_doc.id,
        to_version=to_doc.version,
        changed_sections=changed,
        unchanged_sections=unchanged,
        sections=diffs,
    )


async def rollback_document_version(
    session: AsyncSession,
    project_id: UUID,
    target_document_id: UUID,
) -> dict[str, Any]:
    """Safe non-destructive rollback: creates a new version copying historical payload."""
    target = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == target_document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise IntelligenceError("document_not_found", "Target document version not found.", 404)

    max_version = int(
        (
            await session.scalar(
                select(func.coalesce(func.max(GeneratedDocument.version), 0)).where(
                    GeneratedDocument.plan_id == target.plan_id,
                    GeneratedDocument.project_id == project_id,
                )
            )
        )
        or 0
    )
    new_version = max_version + 1
    new_gen_id = uuid4()
    new_doc_id = uuid4()
    now = _now()

    session.add(
        DocumentGeneration(
            id=new_gen_id,
            project_id=project_id,
            plan_id=target.plan_id,
            status="completed",
            stage="completed",
            provider="rollback",
            model=f"from-v{target.version}",
            options={"rollback_to_document_id": str(target.id)},
            progress={"stage": "completed", "total_sections": target.section_count},
            usage={},
            report={"rolled_back_from_version": target.version},
            errors=[],
            cancel_requested=False,
            document_id=new_doc_id,
            document_version=new_version,
            created_at=now,
            started_at=now,
            finished_at=now,
            updated_at=now,
        )
    )
    await session.flush()

    payload = copy.deepcopy(target.document or {})
    meta = dict(payload.get("metadata") or {})
    meta["document_id"] = str(new_doc_id)
    meta["generation_id"] = str(new_gen_id)
    meta["version"] = new_version
    payload["metadata"] = meta

    row = GeneratedDocument(
        id=new_doc_id,
        project_id=project_id,
        plan_id=target.plan_id,
        generation_id=new_gen_id,
        version=new_version,
        status=target.status,
        schema_version="1.0",
        title=target.title,
        document_type=target.document_type,
        section_count=target.section_count,
        valid=target.valid,
        provider="rollback",
        model=f"from-v{target.version}",
        document=payload,
        validation=dict(target.validation or {}),
        document_metadata=meta,
        created_at=now,
    )
    session.add(row)
    await session.commit()
    return {
        "document_id": str(new_doc_id),
        "plan_id": str(target.plan_id),
        "version": new_version,
        "rolled_back_to_document_id": str(target.id),
        "rolled_back_to_version": target.version,
        "schema_version": "1.0",
    }
