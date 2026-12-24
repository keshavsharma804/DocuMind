"""Database-backed Phase 4 generation service.

Generation runs inline within the request while each completed section and the
knowledge extraction result are committed immediately. A future background
worker can call :func:`app.generation.engine.run_generation` with equivalent
callbacks. All lookups filter by the caller-supplied ``project_id``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.documents.service import merge_preserved_user_edited_sections
from app.generation.engine import (
    GenerationCallbacks,
    GenerationOutcome,
    KnowledgeExtractionOutcome,
    SectionOutcome,
    run_generation,
)
from app.generation.errors import GenerationError
from app.generation.models import (
    DocumentGeneration,
    GeneratedDocument,
    GeneratedSection,
    KnowledgeExtraction,
)
from app.generation.providers import GenerationProvider, build_generation_provider
from app.generation.schemas import (
    CanonicalDocument,
    GeneratedDocumentListResponse,
    GeneratedDocumentResponse,
    GeneratedDocumentSummary,
    GeneratedSectionListResponse,
    GeneratedSectionResponse,
    GenerationEffectiveOptions,
    GenerationErrorListResponse,
    GenerationIssue,
    GenerationJobResponse,
    GenerationListResponse,
    GenerationProgress,
    GenerationReport,
    GenerationStartRequest,
    KnowledgeExtractionResponse,
    TokenUsage,
    resolve_allow_explanations,
)
from app.ingestion.models import Source, SourceBlock
from app.planning.models import DocumentPlan
from app.planning.schemas import DocumentPlanContent
from app.planning.sources import BlockSnapshot, SourceSnapshot
from app.planning.validation import validate_plan
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.reranker import RerankerProvider
from app.retrieval.schemas import RetrievalFilter, RetrievalQueryRequest, RetrievalSelectionSummary
from app.retrieval.service import project_has_indexed_sources, query_project_chunks

logger = logging.getLogger(__name__)


def _zero_usage() -> TokenUsage:
    return TokenUsage(cost_usd=None)


def _now() -> datetime:
    return datetime.now(UTC)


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


async def _get_plan(session: AsyncSession, project_id: UUID, plan_id: UUID) -> DocumentPlan:
    result = await session.execute(
        select(DocumentPlan).where(
            DocumentPlan.id == plan_id,
            DocumentPlan.project_id == project_id,
        )
    )
    plan = result.scalar_one_or_none()
    if plan is None:
        raise GenerationError("plan_not_found", "Plan not found.", status_code=404)
    return plan


async def _load_selected_sources(
    session: AsyncSession,
    project_id: UUID,
    plan: DocumentPlanContent,
) -> list[SourceSnapshot]:
    selected_ids = list(
        dict.fromkeys(item.source_id for item in plan.source_analysis.selected_sources)
    )
    if not selected_ids:
        return []
    source_rows = (
        (
            await session.execute(
                select(Source).where(
                    Source.project_id == project_id,
                    Source.id.in_(selected_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    by_id = {source.id: source for source in source_rows}
    if any(source_id not in by_id for source_id in selected_ids):
        raise GenerationError(
            "selected_source_missing",
            "One or more selected sources are no longer available in this project.",
            status_code=409,
        )
    block_rows = (
        (
            await session.execute(
                select(SourceBlock)
                .where(SourceBlock.source_id.in_(selected_ids))
                .order_by(SourceBlock.source_id, SourceBlock.order_index)
            )
        )
        .scalars()
        .all()
    )
    blocks_by_source: dict[UUID, list[SourceBlock]] = {source_id: [] for source_id in selected_ids}
    for block in block_rows:
        blocks_by_source.setdefault(block.source_id, []).append(block)
    return [_snapshot(by_id[source_id], blocks_by_source[source_id]) for source_id in selected_ids]


async def _load_visual_observations(
    session: AsyncSession,
    project_id: UUID,
    source_ids: list[UUID],
) -> dict[str, list[dict[str, Any]]]:
    """Extract validated visual observations from source metadata.

    Keyed by source_id (string). Only observations with a frame id and a
    usable description are kept. Raw image binaries are never included.
    """
    if not source_ids:
        return {}
    rows = (
        await session.execute(
            select(Source.id, Source.source_metadata).where(
                Source.project_id == project_id, Source.id.in_(source_ids)
            )
        )
    ).all()
    observations: dict[str, list[dict[str, Any]]] = {}
    for source_id, metadata in rows:
        if not isinstance(metadata, dict):
            continue
        bundle = metadata.get("video_understanding")
        if not isinstance(bundle, dict):
            continue
        visual_observations = bundle.get("visual_observations")
        if not isinstance(visual_observations, list):
            continue
        cleaned: list[dict[str, Any]] = []
        for obs in visual_observations:
            if isinstance(obs, dict) and obs.get("frame_id") and obs.get("concise_description"):
                cleaned.append(obs)
        if cleaned:
            observations[str(source_id)] = cleaned
    return observations


async def _get_generation(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> DocumentGeneration:
    result = await session.execute(
        select(DocumentGeneration).where(
            DocumentGeneration.id == generation_id,
            DocumentGeneration.project_id == project_id,
        )
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise GenerationError("generation_not_found", "Generation not found.", status_code=404)
    return job


async def _get_document_row(
    session: AsyncSession, project_id: UUID, document_id: UUID
) -> GeneratedDocument:
    result = await session.execute(
        select(GeneratedDocument).where(
            GeneratedDocument.id == document_id,
            GeneratedDocument.project_id == project_id,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise GenerationError(
            "document_not_found", "Generated document not found.", status_code=404
        )
    return row


def _job_response(job: DocumentGeneration) -> GenerationJobResponse:
    options = GenerationEffectiveOptions.model_validate(job.options or {})
    progress = (
        GenerationProgress.model_validate(job.progress)
        if job.progress
        else GenerationProgress(
            stage=job.stage,  # type: ignore[arg-type]
            total_sections=0,
        )
    )
    usage = TokenUsage.model_validate(job.usage or {})
    report = GenerationReport.model_validate(job.report) if job.report is not None else None
    errors = [GenerationIssue.model_validate(item) for item in (job.errors or [])]
    return GenerationJobResponse(
        generation_id=job.id,
        project_id=job.project_id,
        plan_id=job.plan_id,
        status=job.status,  # type: ignore[arg-type]
        stage=job.stage,  # type: ignore[arg-type]
        provider=job.provider,
        model=job.model,
        progress=progress,
        options=options,
        usage=usage,
        report=report,
        errors=errors,
        error_code=job.error_code,
        error_message=job.error_message,
        cancel_requested=bool(job.cancel_requested),
        document_id=job.document_id,
        document_version=job.document_version,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
    )


def _knowledge_row(
    job: DocumentGeneration,
    outcome: KnowledgeExtractionOutcome,
) -> KnowledgeExtraction:
    return KnowledgeExtraction(
        id=uuid4(),
        generation_id=job.id,
        project_id=job.project_id,
        plan_id=job.plan_id,
        status=outcome.status,
        provider=outcome.provider,
        model=outcome.model,
        items=[item.model_dump(mode="json") for item in outcome.items],
        conflicts=[conflict.model_dump(mode="json") for conflict in outcome.conflicts],
        batches=[batch.model_dump(mode="json") for batch in outcome.batches],
        summary={
            "source_block_count": outcome.source_block_count,
            "processed_block_count": outcome.processed_block_count,
            "skipped_block_count": outcome.skipped_block_count,
            "total_chars_processed": outcome.total_chars_processed,
            "truncated": outcome.truncated,
        },
        errors=[issue.model_dump(mode="json") for issue in outcome.errors],
        usage=outcome.usage.model_dump(mode="json"),
        duration_ms=max(0, outcome.duration_ms),
    )


def _section_row(job: DocumentGeneration, outcome: SectionOutcome) -> GeneratedSection:
    section = outcome.section
    content: dict[str, Any] = {"blocks": [], "subsections": []}
    evidence_refs: list[dict[str, Any]] = []
    citation_ids: list[str] = []
    if section is not None:
        content = {
            "blocks": [block.model_dump(mode="json") for block in section.blocks],
            "subsections": [child.model_dump(mode="json") for child in section.subsections],
        }
        evidence_refs = [ref.model_dump(mode="json") for ref in section.evidence_refs]
        citation_ids = list(section.citation_ids)
    return GeneratedSection(
        id=uuid4(),
        generation_id=job.id,
        project_id=job.project_id,
        section_id=outcome.section_id,
        order_index=outcome.order_index,
        title=outcome.title,
        section_type=outcome.section_type,
        required=outcome.required,
        status=outcome.status,
        content=content,
        evidence_refs=evidence_refs,
        citation_ids=citation_ids,
        validation=outcome.validation.model_dump(mode="json"),
        generation_metadata=outcome.metadata.model_dump(mode="json"),
        error_code=outcome.error_code,
        error_message=outcome.error_message,
    )


def _log_generation_event(
    event: str,
    job: DocumentGeneration,
    *,
    request_id: str | None = None,
    error_code: str | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> None:
    report = job.report or {}
    usage = job.usage or {}
    progress = job.progress or {}
    fields: dict[str, Any] = {
        "request_id": request_id,
        "project_id": str(job.project_id),
        "plan_id": str(job.plan_id),
        "generation_id": str(job.id),
        "generation_status": job.status,
        "stage": job.stage,
        "provider": job.provider,
        "document_id": str(job.document_id) if job.document_id else None,
        "document_version": job.document_version,
        "error_code": error_code or job.error_code,
        "batch_count": report.get("batch_count"),
        "knowledge_item_count": report.get("knowledge_item_count"),
        "section_count": progress.get("total_sections"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "estimated_cost_usd": usage.get("cost_usd"),
        "cancel_requested": bool(job.cancel_requested),
    }
    if extra_fields:
        fields.update(extra_fields)
    logger.info(event, extra=fields)


async def _ensure_knowledge_row(
    session: AsyncSession,
    job: DocumentGeneration,
    outcome: KnowledgeExtractionOutcome,
) -> None:
    existing = await session.scalar(
        select(KnowledgeExtraction.id).where(
            KnowledgeExtraction.generation_id == job.id,
            KnowledgeExtraction.project_id == job.project_id,
        )
    )
    if existing is None:
        session.add(_knowledge_row(job, outcome))
        await session.commit()


async def _persist_document(
    session: AsyncSession,
    job: DocumentGeneration,
    outcome: GenerationOutcome,
    report: GenerationReport,
    retrieval_summary: dict[str, Any] | None = None,
) -> GenerationReport:
    if outcome.document is not None and retrieval_summary is not None:
        updated_meta = outcome.document.generation_metadata.model_copy(
            update={"retrieval": retrieval_summary}
        )
        outcome.document = outcome.document.model_copy(update={"generation_metadata": updated_meta})
    document = outcome.document
    if document is None:
        return report
    max_version = await session.scalar(
        select(func.coalesce(func.max(GeneratedDocument.version), 0)).where(
            GeneratedDocument.plan_id == job.plan_id,
            GeneratedDocument.project_id == job.project_id,
        )
    )
    version = int(max_version or 0) + 1
    document_id = uuid4()
    metadata = document.metadata.model_copy(
        update={
            "document_id": document_id,
            "generation_id": job.id,
            "project_id": job.project_id,
            "plan_id": job.plan_id,
            "version": version,
        }
    )
    updated_document = document.model_copy(update={"metadata": metadata})
    validation = updated_document.validation
    if outcome.status == "partial":
        document_status = "partial"
    elif validation.valid:
        document_status = "valid"
    else:
        document_status = "invalid"
    document_dict = updated_document.model_dump(mode="json")
    prev_doc = (
        await session.execute(
            select(GeneratedDocument)
            .where(
                GeneratedDocument.project_id == job.project_id,
                GeneratedDocument.plan_id == job.plan_id,
            )
            .order_by(GeneratedDocument.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if prev_doc is not None and prev_doc.document:
        raw_targets = (job.options or {}).get("target_section_ids")
        target_section_ids = (
            [str(sid) for sid in raw_targets if sid] if isinstance(raw_targets, list) else None
        )
        document_dict, preserved_ids = merge_preserved_user_edited_sections(
            previous_doc_payload=dict(prev_doc.document),
            new_doc_payload=document_dict,
            target_section_ids=target_section_ids,
        )
        if preserved_ids:
            logger.info(
                "preserved_user_edited_sections",
                extra={
                    "project_id": str(job.project_id),
                    "plan_id": str(job.plan_id),
                    "preserved_count": len(preserved_ids),
                },
            )
    row = GeneratedDocument(
        id=document_id,
        project_id=job.project_id,
        plan_id=job.plan_id,
        generation_id=job.id,
        version=version,
        status=document_status,
        schema_version=updated_document.schema_version,
        title=updated_document.title,
        document_type=updated_document.document_type,
        section_count=len(updated_document.sections),
        valid=validation.valid,
        provider=outcome.provider,
        model=outcome.model,
        document=document_dict,
        validation=validation.model_dump(mode="json"),
        document_metadata=metadata.model_dump(mode="json"),
    )
    session.add(row)
    job.document_id = document_id
    job.document_version = version
    return report.model_copy(update={"document_id": document_id, "document_version": version})


async def _select_sources_with_retrieval(
    session: AsyncSession,
    *,
    project_id: UUID,
    content: DocumentPlanContent,
    selected_sources: list[SourceSnapshot],
    requested_mode: str,
    settings: Settings,
    embedder: EmbeddingProvider | None,
    reranker: RerankerProvider | None,
) -> tuple[list[SourceSnapshot], RetrievalSelectionSummary]:
    if requested_mode == "lexical" or not selected_sources:
        return selected_sources, RetrievalSelectionSummary(
            mode_requested=requested_mode,  # type: ignore[arg-type]
            mode_used="lexical",
            fallback_reason="explicit_lexical" if requested_mode == "lexical" else "no_sources",
        )

    source_ids = [s.source_id for s in selected_sources]
    has_indexed = await project_has_indexed_sources(session, project_id, source_ids)
    if not has_indexed:
        return selected_sources, RetrievalSelectionSummary(
            mode_requested=requested_mode,  # type: ignore[arg-type]
            mode_used="lexical",
            fallback_reason="sources_not_indexed",
        )

    effective_mode = "hybrid" if requested_mode == "auto" else requested_mode
    required_blocks: set[UUID] = set()
    for section in content.sections:
        for ref in section.source_references:
            if ref.block_id is not None:
                required_blocks.add(ref.block_id)
    for diagram in content.suggested_diagrams:
        for ref in diagram.required_source_references:
            if ref.block_id is not None:
                required_blocks.add(ref.block_id)
    for conflict in content.source_analysis.conflicts:
        for stmt in conflict.statements:
            required_blocks.add(stmt.block_id)

    matched_blocks: set[UUID] = set(required_blocks)
    matched_sources: set[UUID] = set()
    total_chunks = 0
    total_latency = 0.0
    total_corrective = 0
    reranker_used: str | None = None
    reranker_fallback = False
    worst_sufficiency = "sufficient"
    order_rank = {"sufficient": 0, "partial": 1, "insufficient_evidence": 2}

    try:
        for section in content.sections:
            sec_query = f"{section.title} {section.description}".strip()[:500]
            if not sec_query:
                continue
            resp = await query_project_chunks(
                session,
                project_id=project_id,
                request=RetrievalQueryRequest(
                    query=sec_query,
                    mode=effective_mode,  # type: ignore[arg-type]
                    top_k=8,
                    candidate_limit=24,
                    rrf_k=settings.retrieval_rrf_k,
                    include_parent_context=True,
                    filters=RetrievalFilter(source_ids=source_ids),
                    enable_rerank=(effective_mode == "hybrid_rerank"),
                    enable_corrective=(effective_mode == "hybrid_corrective"),
                    max_corrective_attempts=2,
                ),
                settings=settings,
                embedder=embedder,
                reranker=reranker,
            )
            total_latency += resp.latency_ms
            total_chunks += len(resp.hits)
            total_corrective += len(resp.corrective_attempts)
            if resp.reranker_used:
                reranker_used = resp.reranker_used
            if resp.reranker_fallback:
                reranker_fallback = True
            if order_rank.get(resp.sufficiency, 0) > order_rank.get(worst_sufficiency, 0):
                worst_sufficiency = resp.sufficiency
            for hit in resp.hits:
                matched_sources.add(hit.source_id)
                matched_blocks.update(hit.source_block_ids)
    except Exception as exc:
        logger.warning(
            "generation_retrieval_fallback",
            extra={
                "project_id": str(project_id),
                "retrieval_mode": effective_mode,
                "error_type": type(exc).__name__,
            },
        )
        return selected_sources, RetrievalSelectionSummary(
            mode_requested=requested_mode,  # type: ignore[arg-type]
            mode_used="lexical",
            fallback_reason="retrieval_error",
        )

    # Filter each source to retrieved + plan-referenced blocks, keeping full source if none matched.
    filtered_sources: list[SourceSnapshot] = []
    for src in selected_sources:
        kept = [b for b in src.blocks if b.block_id in matched_blocks]
        if kept:
            filtered_sources.append(
                SourceSnapshot(
                    source_id=src.source_id,
                    source_type=src.source_type,
                    display_name=src.display_name,
                    extraction_status=src.extraction_status,
                    original_filename=src.original_filename,
                    source_url=src.source_url,
                    blocks=kept,
                )
            )
        else:
            filtered_sources.append(src)

    return filtered_sources, RetrievalSelectionSummary(
        mode_requested=requested_mode,  # type: ignore[arg-type]
        mode_used=effective_mode,
        sufficiency=worst_sufficiency,  # type: ignore[arg-type]
        selected_chunk_count=total_chunks,
        selected_source_ids=sorted(matched_sources, key=str),
        selected_block_ids=sorted(matched_blocks, key=str),
        latency_ms=round(total_latency, 4),
        corrective_attempts=total_corrective,
        reranker_used=reranker_used,
        reranker_fallback=reranker_fallback,
    )


async def start_generation(
    session: AsyncSession,
    *,
    project_id: UUID,
    plan_id: UUID,
    request: GenerationStartRequest | None = None,
    settings: Settings,
    provider: GenerationProvider | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: RerankerProvider | None = None,
    request_id: str | None = None,
) -> GenerationJobResponse:
    plan_row = await _get_plan(session, project_id, plan_id)
    if plan_row.status != "approved":
        raise GenerationError(
            "plan_not_approved",
            "Only approved plans can be used for document generation.",
            status_code=409,
        )
    content = DocumentPlanContent.model_validate(plan_row.content)
    validation = validate_plan(plan_row.id, content)
    if not validation.valid:
        raise GenerationError(
            "plan_validation_failed",
            "Plan validation failed; resolve validation errors before generation.",
            status_code=422,
        )
    selected_sources = await _load_selected_sources(session, project_id, content)
    selected_source_ids = [s.source_id for s in selected_sources]
    visual_observations = await _load_visual_observations(
        session, project_id, selected_source_ids
    )
    requested_retrieval_mode = (
        request.retrieval_mode
        if request is not None and request.retrieval_mode
        else settings.retrieval_default_mode
    )
    selected_sources, retrieval_info = await _select_sources_with_retrieval(
        session,
        project_id=project_id,
        content=content,
        selected_sources=selected_sources,
        requested_mode=requested_retrieval_mode,
        settings=settings,
        embedder=embedder,
        reranker=reranker,
    )
    retrieval_summary = retrieval_info.model_dump(mode="json")
    generation_provider = provider or build_generation_provider(settings)
    if settings.generation_max_cost_usd is not None and generation_provider.cost_for(0, 0) is None:
        raise GenerationError(
            "pricing_not_configured",
            (
                "A generation cost budget is configured but the selected "
                "provider has no token pricing configured."
            ),
            status_code=422,
        )
    allow_explanations = resolve_allow_explanations(
        request.allow_explanations if request is not None else None, content
    )
    options = GenerationEffectiveOptions.from_plan(content, allow_explanations=allow_explanations)
    job_options = options.model_dump(mode="json")
    if request.target_section_ids is not None:
        valid_ids = {sec.section_id for sec in content.sections}
        invalid_ids = [sid for sid in request.target_section_ids if sid not in valid_ids]
        if invalid_ids:
            raise GenerationError(
                "invalid_target_section_ids",
                f"Unknown target section ID(s): {', '.join(invalid_ids)}.",
                422,
            )
        job_options["target_section_ids"] = list(dict.fromkeys(request.target_section_ids))
    now = _now()
    job = DocumentGeneration(
        id=uuid4(),
        project_id=project_id,
        plan_id=plan_id,
        status="running",
        stage="validating_plan",
        provider=generation_provider.provider_name,
        model=generation_provider.model,
        options=job_options,
        progress=GenerationProgress(
            stage="validating_plan",
            total_sections=len(content.sections),
            completed_sections=0,
            failed_sections=0,
        ).model_dump(mode="json"),
        usage=_zero_usage().model_dump(mode="json"),
        report=None,
        errors=[],
        cancel_requested=False,
        created_at=now,
        started_at=now,
        updated_at=now,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    _log_generation_event("generation_started", job, request_id=request_id)

    async def on_progress(progress: GenerationProgress) -> None:
        job.stage = progress.stage
        job.progress = progress.model_dump(mode="json")
        now_ts = _now()
        job.updated_at = now_ts
        await session.commit()

    async def on_knowledge(outcome: KnowledgeExtractionOutcome) -> None:
        session.add(_knowledge_row(job, outcome))
        job.updated_at = _now()
        await session.commit()

    async def on_section(outcome: SectionOutcome) -> None:
        session.add(_section_row(job, outcome))
        job.updated_at = _now()
        await session.commit()

    async def is_cancelled() -> bool:
        await session.refresh(job, attribute_names=["cancel_requested"])
        return bool(job.cancel_requested)

    callbacks = GenerationCallbacks(
        on_progress=on_progress,
        on_knowledge=on_knowledge,
        on_section=on_section,
        is_cancelled=is_cancelled,
    )

    try:
        outcome = await run_generation(
            plan_id=plan_id,
            project_id=project_id,
            generation_id=job.id,
            plan=content,
            sources=selected_sources,
            settings=settings,
            provider=generation_provider,
            allow_explanations=allow_explanations,
            callbacks=callbacks,
            visual_observations=visual_observations,
        )
    except Exception as exc:  # pragma: no cover - defensive safety net
        logger.error(
            "generation_unexpected_failure",
            extra={
                "request_id": request_id,
                "project_id": str(project_id),
                "plan_id": str(plan_id),
                "generation_id": str(job.id),
                "error_type": type(exc).__name__,
            },
        )
        await session.rollback()
        job = await _get_generation(session, project_id, job.id)
        issue = GenerationIssue(
            code="internal_generation_error",
            message="An unexpected error occurred during generation.",
            severity="error",
            stage=job.stage,
            provider=job.provider,
        )
        job.status = "failed"
        job.stage = "failed"
        job.error_code = issue.code
        job.error_message = issue.message
        job.errors = [issue.model_dump(mode="json")]
        job.finished_at = _now()
        job.updated_at = _now()
        existing_knowledge = await session.scalar(
            select(KnowledgeExtraction.id).where(
                KnowledgeExtraction.generation_id == job.id,
                KnowledgeExtraction.project_id == project_id,
            )
        )
        if existing_knowledge is None:
            session.add(
                KnowledgeExtraction(
                    id=uuid4(),
                    generation_id=job.id,
                    project_id=project_id,
                    plan_id=plan_id,
                    status="failed",
                    provider=job.provider,
                    model=job.model,
                    items=[],
                    conflicts=[],
                    batches=[],
                    summary={
                        "source_block_count": 0,
                        "processed_block_count": 0,
                        "skipped_block_count": 0,
                        "total_chars_processed": 0,
                        "truncated": False,
                    },
                    errors=[issue.model_dump(mode="json")],
                    usage=_zero_usage().model_dump(mode="json"),
                    duration_ms=0,
                )
            )
        await session.commit()
        _log_generation_event(
            "generation_finished",
            job,
            request_id=request_id,
            error_code=issue.code,
            extra_fields={"attempts": 0},
        )
        return _job_response(job)

    await session.refresh(job)
    await _ensure_knowledge_row(session, job, outcome.knowledge)
    report = outcome.report.model_copy(update={"retrieval": retrieval_summary})
    report = await _persist_document(
        session, job, outcome, report, retrieval_summary=retrieval_summary
    )
    job.status = outcome.status
    job.stage = outcome.stage
    job.provider = outcome.provider
    job.model = outcome.model
    job.usage = outcome.usage.model_dump(mode="json")
    job.report = report.model_dump(mode="json")
    job.errors = [issue.model_dump(mode="json") for issue in outcome.errors]
    job.error_code = outcome.error_code
    job.error_message = outcome.error_message
    job.progress = outcome.progress.model_dump(mode="json")
    job.finished_at = _now()
    job.updated_at = _now()
    await session.commit()
    await session.refresh(job)
    _log_generation_event(
        "generation_finished",
        job,
        request_id=request_id,
        extra_fields={"attempts": sum(1 for issue in outcome.errors if issue.attempts is not None)},
    )
    return _job_response(job)


async def get_generation(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> GenerationJobResponse:
    job = await _get_generation(session, project_id, generation_id)
    return _job_response(job)


async def list_generations(
    session: AsyncSession,
    project_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> GenerationListResponse:
    total = int(
        (
            await session.scalar(
                select(func.count(DocumentGeneration.id)).where(
                    DocumentGeneration.project_id == project_id
                )
            )
        )
        or 0
    )
    jobs = (
        (
            await session.execute(
                select(DocumentGeneration)
                .where(DocumentGeneration.project_id == project_id)
                .order_by(
                    DocumentGeneration.created_at.desc(),
                    DocumentGeneration.id.asc(),
                )
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return GenerationListResponse(items=[_job_response(job) for job in jobs], total=total)


async def cancel_generation(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> GenerationJobResponse:
    job = await _get_generation(session, project_id, generation_id)
    if job.status in {"completed", "partial", "failed", "cancelled"}:
        raise GenerationError(
            "generation_already_finished",
            "Generation has already finished and cannot be cancelled.",
            status_code=409,
        )
    job.cancel_requested = True
    job.updated_at = _now()
    await session.commit()
    await session.refresh(job)
    return _job_response(job)


def _section_response(row: GeneratedSection) -> GeneratedSectionResponse:
    content = row.content or {}
    payload: dict[str, Any] = {
        "generation_id": row.generation_id,
        "project_id": row.project_id,
        "section_id": row.section_id,
        "order_index": row.order_index,
        "title": row.title,
        "section_type": row.section_type,
        "status": row.status,
        "blocks": content.get("blocks") or [],
        "subsections": content.get("subsections") or [],
        "evidence_refs": row.evidence_refs or [],
        "citation_ids": row.citation_ids or [],
        "validation": row.validation or {"valid": False, "errors": [], "warnings": []},
        "metadata": row.generation_metadata or {},
        "error_code": row.error_code,
        "error_message": row.error_message,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
    return GeneratedSectionResponse.model_validate(payload)


async def list_generation_sections(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> GeneratedSectionListResponse:
    await _get_generation(session, project_id, generation_id)
    rows = (
        (
            await session.execute(
                select(GeneratedSection)
                .where(
                    GeneratedSection.generation_id == generation_id,
                    GeneratedSection.project_id == project_id,
                )
                .order_by(
                    GeneratedSection.order_index.asc(),
                    GeneratedSection.section_id.asc(),
                )
            )
        )
        .scalars()
        .all()
    )
    items = [_section_response(row) for row in rows]
    return GeneratedSectionListResponse(items=items, total=len(items))


async def get_generation_section(
    session: AsyncSession,
    project_id: UUID,
    generation_id: UUID,
    section_id: str,
) -> GeneratedSectionResponse:
    await _get_generation(session, project_id, generation_id)
    row = (
        (
            await session.execute(
                select(GeneratedSection).where(
                    GeneratedSection.generation_id == generation_id,
                    GeneratedSection.project_id == project_id,
                    GeneratedSection.section_id == section_id,
                )
            )
        )
        .scalars()
        .one_or_none()
    )
    if row is None:
        raise GenerationError("section_not_found", "Generated section not found.", status_code=404)
    return _section_response(row)


async def get_generation_knowledge(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> KnowledgeExtractionResponse:
    await _get_generation(session, project_id, generation_id)
    row = (
        (
            await session.execute(
                select(KnowledgeExtraction).where(
                    KnowledgeExtraction.generation_id == generation_id,
                    KnowledgeExtraction.project_id == project_id,
                )
            )
        )
        .scalars()
        .one_or_none()
    )
    if row is None:
        raise GenerationError(
            "knowledge_extraction_not_found",
            "Knowledge extraction results are not available yet.",
            status_code=404,
        )
    summary = row.summary or {}
    return KnowledgeExtractionResponse(
        extraction_id=row.id,
        generation_id=row.generation_id,
        project_id=row.project_id,
        status=row.status,  # type: ignore[arg-type]
        provider=row.provider,
        model=row.model,
        usage=TokenUsage.model_validate(row.usage or {}),
        errors=[GenerationIssue.model_validate(item) for item in (row.errors or [])],
        duration_ms=row.duration_ms,
        created_at=row.created_at,
        updated_at=row.updated_at,
        items=row.items or [],
        conflicts=row.conflicts or [],
        batches=row.batches or [],
        source_block_count=int(summary.get("source_block_count", 0)),
        processed_block_count=int(summary.get("processed_block_count", 0)),
        skipped_block_count=int(summary.get("skipped_block_count", 0)),
        total_chars_processed=int(summary.get("total_chars_processed", 0)),
        truncated=bool(summary.get("truncated", False)),
    )


async def get_generation_errors(
    session: AsyncSession, project_id: UUID, generation_id: UUID
) -> GenerationErrorListResponse:
    job = await _get_generation(session, project_id, generation_id)
    items = [GenerationIssue.model_validate(item) for item in (job.errors or [])]
    return GenerationErrorListResponse(items=items, total=len(items))


async def list_documents(
    session: AsyncSession,
    project_id: UUID,
    *,
    plan_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> GeneratedDocumentListResponse:
    filters = [GeneratedDocument.project_id == project_id]
    if plan_id is not None:
        filters.append(GeneratedDocument.plan_id == plan_id)
    total = int(
        (await session.scalar(select(func.count(GeneratedDocument.id)).where(*filters))) or 0
    )
    rows = (
        (
            await session.execute(
                select(GeneratedDocument)
                .where(*filters)
                .order_by(
                    GeneratedDocument.created_at.desc(),
                    GeneratedDocument.id.asc(),
                )
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = [
        GeneratedDocumentSummary(
            document_id=row.id,
            project_id=row.project_id,
            plan_id=row.plan_id,
            generation_id=row.generation_id,
            version=row.version,
            status=row.status,  # type: ignore[arg-type]
            schema_version=row.schema_version,  # type: ignore[arg-type]
            title=row.title,
            document_type=row.document_type,
            section_count=row.section_count,
            valid=row.valid,
            provider=row.provider,
            model=row.model,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return GeneratedDocumentListResponse(items=items, total=total)


async def get_document(
    session: AsyncSession, project_id: UUID, document_id: UUID
) -> GeneratedDocumentResponse:
    row = await _get_document_row(session, project_id, document_id)
    document = CanonicalDocument.model_validate(row.document)
    return GeneratedDocumentResponse(
        document_id=row.id,
        project_id=row.project_id,
        plan_id=row.plan_id,
        generation_id=row.generation_id,
        version=row.version,
        status=row.status,  # type: ignore[arg-type]
        schema_version=row.schema_version,  # type: ignore[arg-type]
        title=row.title,
        document_type=row.document_type,
        section_count=row.section_count,
        valid=row.valid,
        provider=row.provider,
        model=row.model,
        created_at=row.created_at,
        document=document,
    )
