"""Database-backed planning service with project isolation and revisions."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ingestion.models import Source, SourceBlock
from app.planning.classify import (
    SOURCE_ORIENTED_TASKS,
    classify_request,
    requires_source_material,
)
from app.planning.engine import (
    PlanningLimits,
    apply_config_update,
    apply_sections_update,
    build_plan,
    initial_status,
)
from app.planning.errors import PlanningError
from app.planning.models import DocumentPlan, DocumentPlanRevision
from app.planning.providers import PlanningProvider, build_planning_provider
from app.planning.registry import DocumentTypeRegistry, get_document_type_registry
from app.planning.schemas import (
    DocumentPlanContent,
    PlanConfigUpdate,
    PlanCreateRequest,
    PlanListResponse,
    PlanResponse,
    PlanRevisionResponse,
    PlanSectionsUpdate,
    ValidationResponse,
)
from app.planning.sources import (
    BlockSnapshot,
    SourceSnapshot,
    rank_sources,
)
from app.planning.validation import validate_plan

logger = logging.getLogger(__name__)

_AUTO_SOURCE_TASKS = SOURCE_ORIENTED_TASKS | {"technical_documentation", "research_report"}


def _snapshot(source: Source, blocks: list[SourceBlock]) -> SourceSnapshot:
    return SourceSnapshot(
        source_id=source.id,
        source_type=source.source_type,
        display_name=source.display_name,
        extraction_status=source.extraction_status,
        original_filename=source.original_filename,
        source_url=source.source_url,
        blocks=[
            BlockSnapshot(
                block_id=block.id,
                block_type=block.block_type,
                content=block.content,
                order_index=block.order_index,
                heading_path=list(block.heading_path or []),
                metadata=dict(block.block_metadata or {}),
            )
            for block in blocks
        ],
    )


async def _load_explicit_sources(
    session: AsyncSession, project_id: UUID, source_ids: list[UUID]
) -> list[SourceSnapshot]:
    unique_ids = list(dict.fromkeys(source_ids))
    if not unique_ids:
        return []
    source_rows = (
        (
            await session.execute(
                select(Source).where(
                    Source.project_id == project_id,
                    Source.id.in_(unique_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    by_id = {source.id: source for source in source_rows}
    missing = [str(source_id) for source_id in unique_ids if source_id not in by_id]
    if missing:
        raise PlanningError(
            "source_not_found",
            "One or more selected sources were not found in this project.",
            status_code=404,
        )
    blocks = (
        (
            await session.execute(
                select(SourceBlock)
                .where(SourceBlock.source_id.in_(unique_ids))
                .order_by(SourceBlock.source_id, SourceBlock.order_index)
            )
        )
        .scalars()
        .all()
    )
    blocks_by_source: dict[UUID, list[SourceBlock]] = {source_id: [] for source_id in unique_ids}
    for block in blocks:
        blocks_by_source.setdefault(block.source_id, []).append(block)
    return [_snapshot(by_id[source_id], blocks_by_source[source_id]) for source_id in unique_ids]


async def _load_auto_sources(
    session: AsyncSession,
    project_id: UUID,
    request_text: str,
    spec: Any,  # DocumentTypeSpec, kept loose to avoid extra import cycle noise
    *,
    settings: Settings,
) -> tuple[list[SourceSnapshot], list[UUID]]:
    rows = (
        (
            await session.execute(
                select(Source)
                .where(Source.project_id == project_id)
                .order_by(Source.created_at.asc(), Source.id.asc())
            )
        )
        .scalars()
        .all()
    )
    metadata_snapshots = [_snapshot(source, []) for source in rows]
    selected, excluded = rank_sources(
        request_text, spec, metadata_snapshots, limit=settings.planning_max_sources
    )
    selected_ids = [source.source_id for source in selected]
    if not selected_ids:
        return [], excluded
    snapshots = await _load_explicit_sources(session, project_id, selected_ids)
    return snapshots, excluded


def _content_from_plan(plan: DocumentPlan) -> DocumentPlanContent:
    return DocumentPlanContent.model_validate(plan.content)


def _plan_response(plan: DocumentPlan, content: DocumentPlanContent) -> PlanResponse:
    payload = content.model_dump()
    payload.update(
        {
            "plan_id": plan.id,
            "project_id": plan.project_id,
            "status": plan.status,
            "current_revision": plan.current_revision,
            "provider": plan.provider,
            "model": plan.model,
            "created_at": plan.created_at,
            "updated_at": plan.updated_at,
        }
    )
    return PlanResponse.model_validate(payload)


async def _get_plan(session: AsyncSession, project_id: UUID, plan_id: UUID) -> DocumentPlan:
    result = await session.execute(
        select(DocumentPlan).where(
            DocumentPlan.id == plan_id,
            DocumentPlan.project_id == project_id,
        )
    )
    plan = result.scalar_one_or_none()
    if plan is None:
        raise PlanningError("plan_not_found", "Plan not found.", status_code=404)
    return plan


def _log_plan_event(
    event: str,
    plan: DocumentPlan,
    *,
    request_id: str | None = None,
    error_code: str | None = None,
) -> None:
    logger.info(
        event,
        extra={
            "request_id": request_id,
            "project_id": str(plan.project_id),
            "plan_id": str(plan.id),
            "task_type": plan.task_type,
            "document_type": plan.document_type,
            "plan_status": plan.status,
            "revision": plan.current_revision,
            "provider": plan.provider,
            "error_code": error_code,
        },
    )


async def _record_revision(
    session: AsyncSession,
    plan: DocumentPlan,
    content: DocumentPlanContent,
    action: str,
) -> PlanResponse:
    await session.flush()
    response = _plan_response(plan, content)
    snapshot = response.model_dump(mode="json")
    revision = DocumentPlanRevision(
        id=uuid4(),
        plan_id=plan.id,
        project_id=plan.project_id,
        revision_number=plan.current_revision,
        action=action,
        snapshot=snapshot,
        provider=plan.provider,
        model=plan.model,
    )
    session.add(revision)
    return response


async def create_plan(
    session: AsyncSession,
    *,
    project_id: UUID,
    request: PlanCreateRequest,
    settings: Settings,
    provider: PlanningProvider | None = None,
    registry: DocumentTypeRegistry | None = None,
    request_id: str | None = None,
) -> PlanResponse:
    registry = registry or get_document_type_registry()
    provider = provider or build_planning_provider(settings)

    decision = classify_request(
        request.request_text,
        task_type=request.task_type,
        document_type=request.document_type,
        registry=registry,
    )
    spec = registry.get(decision.document_type)

    excluded_source_ids: list[UUID] = []
    if request.source_ids is not None:
        snapshots = await _load_explicit_sources(session, project_id, request.source_ids)
        selection_mode = "explicit"
    elif decision.task_type in _AUTO_SOURCE_TASKS or requires_source_material(
        request.request_text, decision.task_type
    ):
        snapshots, excluded_source_ids = await _load_auto_sources(
            session,
            project_id,
            request.request_text,
            spec,
            settings=settings,
        )
        selection_mode = "auto"
    else:
        snapshots = []
        selection_mode = "none"

    result = await build_plan(
        request,
        provider=provider,
        source_snapshots=snapshots,
        selection_mode=selection_mode,  # type: ignore[arg-type]
        excluded_source_ids=excluded_source_ids,
        limits=PlanningLimits.from_settings(settings),
        registry=registry,
    )
    content = result.content
    plan = DocumentPlan(
        id=uuid4(),
        project_id=project_id,
        task_type=content.task_type,
        document_type=content.document_type,
        title=content.title,
        status=result.status,
        current_revision=1,
        content=content.model_dump(mode="json"),
        provider=result.provider,
        model=result.model,
    )
    session.add(plan)
    await session.flush()
    await session.refresh(plan)
    response = await _record_revision(session, plan, content, "created")
    await session.commit()
    _log_plan_event("plan_created", plan, request_id=request_id)
    return response


async def get_plan(session: AsyncSession, project_id: UUID, plan_id: UUID) -> PlanResponse:
    plan = await _get_plan(session, project_id, plan_id)
    return _plan_response(plan, _content_from_plan(plan))


async def list_plans(
    session: AsyncSession,
    project_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> PlanListResponse:
    total = int(
        (
            await session.scalar(
                select(func.count(DocumentPlan.id)).where(DocumentPlan.project_id == project_id)
            )
        )
        or 0
    )
    plans = (
        (
            await session.execute(
                select(DocumentPlan)
                .where(DocumentPlan.project_id == project_id)
                .order_by(DocumentPlan.updated_at.desc(), DocumentPlan.id.asc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return PlanListResponse(
        items=[_plan_response(plan, _content_from_plan(plan)) for plan in plans],
        total=total,
    )


async def update_plan_config(
    session: AsyncSession,
    *,
    project_id: UUID,
    plan_id: UUID,
    update: PlanConfigUpdate,
    request_id: str | None = None,
) -> PlanResponse:
    plan = await _get_plan(session, project_id, plan_id)
    if plan.status == "approved":
        raise PlanningError("plan_approved", "Approved plans cannot be edited.", status_code=409)
    content = _content_from_plan(plan)
    updated = apply_config_update(content, update)
    plan.document_type = updated.document_type
    plan.content = updated.model_dump(mode="json")
    plan.status = initial_status(updated)
    plan.current_revision += 1
    plan.updated_at = datetime.now(UTC)
    response = await _record_revision(session, plan, updated, "config_updated")
    await session.commit()
    _log_plan_event("plan_config_updated", plan, request_id=request_id)
    return response


async def update_plan_sections(
    session: AsyncSession,
    *,
    project_id: UUID,
    plan_id: UUID,
    update: PlanSectionsUpdate,
    request_id: str | None = None,
) -> PlanResponse:
    plan = await _get_plan(session, project_id, plan_id)
    if plan.status == "approved":
        raise PlanningError("plan_approved", "Approved plans cannot be edited.", status_code=409)
    content = _content_from_plan(plan)
    updated = apply_sections_update(content, update)
    plan.title = updated.title
    plan.content = updated.model_dump(mode="json")
    plan.status = initial_status(updated)
    plan.current_revision += 1
    plan.updated_at = datetime.now(UTC)
    response = await _record_revision(session, plan, updated, "sections_updated")
    await session.commit()
    _log_plan_event("plan_sections_updated", plan, request_id=request_id)
    return response


async def approve_plan(
    session: AsyncSession,
    *,
    project_id: UUID,
    plan_id: UUID,
    request_id: str | None = None,
) -> PlanResponse:
    plan = await _get_plan(session, project_id, plan_id)
    if plan.status == "approved":
        raise PlanningError("plan_already_approved", "Plan is already approved.", status_code=409)
    content = _content_from_plan(plan)
    validation = validate_plan(plan.id, content)
    if not validation.valid:
        raise PlanningError(
            "plan_validation_failed",
            "Plan validation failed; resolve validation errors before approval.",
            status_code=422,
        )
    plan.status = "approved"
    plan.current_revision += 1
    plan.updated_at = datetime.now(UTC)
    response = await _record_revision(session, plan, content, "approved")
    await session.commit()
    _log_plan_event("plan_approved", plan, request_id=request_id)
    return response


async def get_plan_validation(
    session: AsyncSession, project_id: UUID, plan_id: UUID
) -> ValidationResponse:
    plan = await _get_plan(session, project_id, plan_id)
    content = _content_from_plan(plan)
    return validate_plan(plan.id, content)


async def list_plan_revisions(
    session: AsyncSession, project_id: UUID, plan_id: UUID
) -> list[PlanRevisionResponse]:
    await _get_plan(session, project_id, plan_id)
    revisions = (
        (
            await session.execute(
                select(DocumentPlanRevision)
                .where(
                    DocumentPlanRevision.plan_id == plan_id,
                    DocumentPlanRevision.project_id == project_id,
                )
                .order_by(DocumentPlanRevision.revision_number.asc())
            )
        )
        .scalars()
        .all()
    )
    return [
        PlanRevisionResponse(
            revision_id=revision.id,
            plan_id=revision.plan_id,
            project_id=revision.project_id,
            revision_number=revision.revision_number,
            action=revision.action,  # type: ignore[arg-type]
            provider=revision.provider,
            model=revision.model,
            created_at=revision.created_at,
            snapshot=PlanResponse.model_validate(revision.snapshot),
        )
        for revision in revisions
    ]
