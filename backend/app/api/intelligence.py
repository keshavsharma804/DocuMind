"""Project-scoped Phase 6 document intelligence, consistency and change-impact APIs."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.db import get_session
from app.intelligence import service
from app.intelligence.evaluation import run_phase6_evaluation
from app.intelligence.schemas import (
    ConsistencyFindingRecord,
    DocumentVersionCompareResponse,
    FindingStatusUpdateRequest,
    ImpactAnalyzeRequest,
    ImpactReportRecord,
    KnowledgeEntityCreateRequest,
    KnowledgeEntityRecord,
    KnowledgeRelationshipCreateRequest,
    KnowledgeRelationshipRecord,
    Phase6EvaluationReport,
    ProposalDecisionRequest,
    ProposalGenerateRequest,
    SourceChangeRecord,
    SourceVersionRegisterRequest,
    TraceabilityReport,
    UpdateProposalRecord,
)

router = APIRouter(
    tags=["intelligence"],
    dependencies=[Depends(require_project_owner)],
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


# --- Knowledge & Traceability ---


@router.post(
    "/projects/{project_id}/knowledge/entities",
    response_model=KnowledgeEntityRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_entity(
    project_id: UUID,
    payload: KnowledgeEntityCreateRequest,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeEntityRecord:
    return await service.create_or_update_entity(session, project_id, payload)


@router.get(
    "/projects/{project_id}/knowledge/entities",
    response_model=list[KnowledgeEntityRecord],
)
async def list_entities(
    project_id: UUID,
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[KnowledgeEntityRecord]:
    return await service.list_entities(
        session, project_id, entity_type=entity_type, limit=limit, offset=offset
    )


@router.get(
    "/projects/{project_id}/knowledge/entities/{entity_id}",
    response_model=KnowledgeEntityRecord,
)
async def get_entity(
    project_id: UUID,
    entity_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeEntityRecord:
    return await service.get_entity(session, project_id, entity_id)


@router.post(
    "/projects/{project_id}/knowledge/relationships",
    response_model=KnowledgeRelationshipRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_relationship(
    project_id: UUID,
    payload: KnowledgeRelationshipCreateRequest,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeRelationshipRecord:
    return await service.create_relationship(session, project_id, payload)


@router.get(
    "/projects/{project_id}/knowledge/relationships",
    response_model=list[KnowledgeRelationshipRecord],
)
async def list_relationships(
    project_id: UUID,
    entity_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[KnowledgeRelationshipRecord]:
    return await service.list_relationships(session, project_id, entity_id=entity_id)


@router.get(
    "/projects/{project_id}/traceability",
    response_model=TraceabilityReport,
)
async def get_traceability(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> TraceabilityReport:
    return await service.get_traceability_report(session, project_id)


# --- Consistency Findings ---


@router.post(
    "/projects/{project_id}/consistency/analyze",
    response_model=list[ConsistencyFindingRecord],
)
async def analyze_consistency(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> list[ConsistencyFindingRecord]:
    return await service.run_consistency_analysis(session, project_id)


@router.get(
    "/projects/{project_id}/consistency/findings",
    response_model=list[ConsistencyFindingRecord],
)
async def list_findings(
    project_id: UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_session),
) -> list[ConsistencyFindingRecord]:
    return await service.list_findings(session, project_id, status=status_filter)


@router.get(
    "/projects/{project_id}/consistency/findings/{finding_id}",
    response_model=ConsistencyFindingRecord,
)
async def get_finding(
    project_id: UUID,
    finding_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> ConsistencyFindingRecord:
    return await service.get_finding(session, project_id, finding_id)


@router.patch(
    "/projects/{project_id}/consistency/findings/{finding_id}",
    response_model=ConsistencyFindingRecord,
)
async def update_finding(
    project_id: UUID,
    finding_id: UUID,
    payload: FindingStatusUpdateRequest,
    session: AsyncSession = Depends(get_session),
) -> ConsistencyFindingRecord:
    return await service.update_finding_status(session, project_id, finding_id, payload.status)


# --- Change Detection & Impact ---


@router.post(
    "/projects/{project_id}/changes",
    response_model=SourceChangeRecord,
    status_code=status.HTTP_201_CREATED,
)
async def register_change(
    project_id: UUID,
    payload: SourceVersionRegisterRequest,
    session: AsyncSession = Depends(get_session),
) -> SourceChangeRecord:
    return await service.register_source_change(session, project_id, payload)


@router.get(
    "/projects/{project_id}/changes",
    response_model=list[SourceChangeRecord],
)
async def list_changes(
    project_id: UUID,
    source_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[SourceChangeRecord]:
    return await service.list_source_changes(session, project_id, source_id=source_id)


@router.post(
    "/projects/{project_id}/impact/analyze",
    response_model=ImpactReportRecord,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_impact(
    project_id: UUID,
    payload: ImpactAnalyzeRequest,
    session: AsyncSession = Depends(get_session),
) -> ImpactReportRecord:
    return await service.run_impact_analysis(session, project_id, payload)


@router.get(
    "/projects/{project_id}/impact/reports",
    response_model=list[ImpactReportRecord],
)
async def list_impact_reports(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> list[ImpactReportRecord]:
    return await service.list_impact_reports(session, project_id)


# --- Selective Update Proposals, Version Comparison & Rollback ---


@router.post(
    "/projects/{project_id}/proposals/generate",
    response_model=list[UpdateProposalRecord],
    status_code=status.HTTP_201_CREATED,
)
async def generate_proposals(
    project_id: UUID,
    payload: ProposalGenerateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[UpdateProposalRecord]:
    return await service.generate_proposals(session, project_id, payload, _settings(request))


@router.get(
    "/projects/{project_id}/proposals",
    response_model=list[UpdateProposalRecord],
)
async def list_proposals(
    project_id: UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_session),
) -> list[UpdateProposalRecord]:
    return await service.list_proposals(session, project_id, status=status_filter)


@router.get(
    "/projects/{project_id}/proposals/{proposal_id}",
    response_model=UpdateProposalRecord,
)
async def get_proposal(
    project_id: UUID,
    proposal_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> UpdateProposalRecord:
    return await service.get_proposal(session, project_id, proposal_id)


@router.post(
    "/projects/{project_id}/proposals/{proposal_id}/approve",
    response_model=UpdateProposalRecord,
)
async def approve_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: ProposalDecisionRequest,
    session: AsyncSession = Depends(get_session),
) -> UpdateProposalRecord:
    return await service.approve_proposal(session, project_id, proposal_id, payload)


@router.post(
    "/projects/{project_id}/proposals/{proposal_id}/reject",
    response_model=UpdateProposalRecord,
)
async def reject_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: ProposalDecisionRequest,
    session: AsyncSession = Depends(get_session),
) -> UpdateProposalRecord:
    return await service.reject_proposal(session, project_id, proposal_id, payload)


@router.get(
    "/projects/{project_id}/documents/compare",
    response_model=DocumentVersionCompareResponse,
)
async def compare_documents(
    project_id: UUID,
    from_document_id: UUID = Query(...),
    to_document_id: UUID = Query(...),
    session: AsyncSession = Depends(get_session),
) -> DocumentVersionCompareResponse:
    return await service.compare_document_versions(
        session, project_id, from_document_id, to_document_id
    )


@router.post(
    "/projects/{project_id}/documents/{document_id}/rollback",
    response_model=dict[str, Any],
    status_code=status.HTTP_201_CREATED,
)
async def rollback_document(
    project_id: UUID,
    document_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await service.rollback_document_version(session, project_id, document_id)


@router.get(
    "/projects/{project_id}/intelligence/evaluation",
    response_model=Phase6EvaluationReport,
)
async def get_intelligence_evaluation(project_id: UUID) -> Phase6EvaluationReport:
    return run_phase6_evaluation()
