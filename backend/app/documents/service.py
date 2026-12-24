"""Section-level document editing with immutable versions and optimistic concurrency.

Reuses existing ``GeneratedDocument``, ``DocumentGeneration``, and ``SectionVersionHistory``
tables (migrations 0004 and 0006) without requiring any schema change.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.richtext import (
    blocks_to_tiptap_doc,
    tiptap_doc_to_canonical_blocks,
    tiptap_doc_to_plain_text,
)
from app.documents.schemas import (
    ContentOrigin,
    DocumentSectionDetail,
    DocumentSectionListResponse,
    SectionEditRequest,
    SectionEditResponse,
    SectionRevisionListResponse,
    SectionRevisionRecord,
)
from app.generation.errors import GenerationError
from app.generation.models import DocumentGeneration, GeneratedDocument
from app.intelligence.models import SectionVersionHistory
from app.intelligence.proposals import extract_section_text


def _now() -> datetime:
    return datetime.now(UTC)


def _section_origin(section: dict[str, Any]) -> ContentOrigin:
    meta = section.get("metadata") or {}
    raw = str(meta.get("content_origin") or "ai_generated")
    if raw in {"ai_generated", "user_edited", "source_derived", "accepted_proposal"}:
        return raw  # type: ignore[return-value]
    return "ai_generated"


def _section_detail(
    doc: GeneratedDocument, section: dict[str, Any], idx: int
) -> DocumentSectionDetail:
    blocks = [b for b in (section.get("blocks") or []) if isinstance(b, dict)]
    evidence_refs: list[dict[str, Any]] = [
        r for r in (section.get("evidence_refs") or []) if isinstance(r, dict)
    ]
    citation_ids: list[str] = [str(c) for c in (section.get("citation_ids") or [])]
    meta = section.get("metadata") or {}
    stored_rich = meta.get("tiptap_doc")
    rich_content = (
        stored_rich if isinstance(stored_rich, dict) and stored_rich.get("type") == "doc" else None
    )
    if rich_content is None:
        rich_content = blocks_to_tiptap_doc(blocks)
    return DocumentSectionDetail(
        document_id=doc.id,
        document_version=int(doc.version),
        section_id=str(section.get("section_id", f"sec_{idx}")),
        order_index=int(section.get("order_index", idx)),
        title=str(section.get("title", f"Section {idx + 1}")),
        section_type=str(section.get("section_type", "content")),
        content_origin=_section_origin(section),
        text=extract_section_text(section),
        rich_content=rich_content,
        blocks=blocks,
        evidence_refs=evidence_refs,
        citation_ids=citation_ids,
        metadata=dict(meta),
    )


def _content_to_paragraph_blocks(
    content: str,
    *,
    preserved_evidence: list[dict[str, Any]],
    preserved_citations: list[str],
    existing_blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Convert edited plain/multi-paragraph text into CanonicalDocument-compatible blocks.

    Preserves all existing evidence references and citation IDs from the original section.
    """
    all_ev: list[dict[str, Any]] = list(preserved_evidence)
    seen_ev = {(str(e.get("source_id")), str(e.get("block_id"))) for e in all_ev}
    all_cites: list[str] = list(dict.fromkeys(preserved_citations))

    for blk in existing_blocks:
        for ev in blk.get("evidence_refs") or []:
            if isinstance(ev, dict):
                key = (str(ev.get("source_id")), str(ev.get("block_id")))
                if key not in seen_ev:
                    seen_ev.add(key)
                    all_ev.append(ev)
        for cid in blk.get("citation_ids") or []:
            s = str(cid)
            if s not in all_cites:
                all_cites.append(s)

    paragraphs = [p.strip() for p in content.replace("\r\n", "\n").split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [""]

    blocks: list[dict[str, Any]] = []
    for i, para in enumerate(paragraphs):
        is_first = i == 0
        blocks.append(
            {
                "block_type": "paragraph",
                "text": para,
                "provenance_kind": "user_input",
                # Attach preserved evidence/citations on the primary block so provenance survives.
                "evidence_refs": all_ev if is_first else [],
                "citation_ids": all_cites if is_first else [],
                "metadata": {"content_origin": "user_edited"},
            }
        )
    return blocks


async def _get_owned_document(
    session: AsyncSession, project_id: UUID, document_id: UUID
) -> GeneratedDocument:
    row = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise GenerationError("document_not_found", "Document not found.", 404)
    return row


async def get_document_sections(
    session: AsyncSession, project_id: UUID, document_id: UUID
) -> DocumentSectionListResponse:
    doc = await _get_owned_document(session, project_id, document_id)
    payload = doc.document or {}
    sections = [s for s in (payload.get("sections") or []) if isinstance(s, dict)]
    items = [_section_detail(doc, s, idx) for idx, s in enumerate(sections)]
    return DocumentSectionListResponse(
        document_id=doc.id,
        plan_id=doc.plan_id,
        version=int(doc.version),
        title=doc.title,
        document_type=doc.document_type,
        items=items,
        total=len(items),
    )


async def get_document_section(
    session: AsyncSession, project_id: UUID, document_id: UUID, section_id: str
) -> DocumentSectionDetail:
    doc = await _get_owned_document(session, project_id, document_id)
    sections = [s for s in ((doc.document or {}).get("sections") or []) if isinstance(s, dict)]
    for idx, sec in enumerate(sections):
        if str(sec.get("section_id")) == section_id:
            return _section_detail(doc, sec, idx)
    raise GenerationError("section_not_found", "Document section not found.", 404)


async def edit_document_section(
    session: AsyncSession,
    project_id: UUID,
    document_id: UUID,
    section_id: str,
    request: SectionEditRequest,
) -> SectionEditResponse:
    """Edit one section of a document, creating a new immutable version.

    Enforces optimistic concurrency against both the requested ``document_id`` version
    and the latest version for the document's ``plan_id``.
    """
    base_doc = await _get_owned_document(session, project_id, document_id)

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
    if int(base_doc.version) != request.expected_version or max_version != request.expected_version:
        raise GenerationError(
            "version_conflict",
            f"Document version conflict: expected v{request.expected_version}, "
            f"current latest is v{max_version}. Refresh and retry.",
            409,
        )

    updated_payload = copy.deepcopy(base_doc.document or {})
    sections = [s for s in (updated_payload.get("sections") or []) if isinstance(s, dict)]
    target_idx: int | None = None
    for idx, sec in enumerate(sections):
        if str(sec.get("section_id")) == section_id:
            target_idx = idx
            break
    if target_idx is None:
        raise GenerationError("section_not_found", "Document section not found.", 404)

    now = _now()
    new_version = max_version + 1
    new_gen_id = uuid4()
    new_doc_id = uuid4()

    # Record initial snapshot of the edited section if none exists yet.
    existing_hist = await session.scalar(
        select(func.count(SectionVersionHistory.id)).where(
            SectionVersionHistory.project_id == project_id,
            SectionVersionHistory.plan_id == base_doc.plan_id,
            SectionVersionHistory.section_id == section_id,
        )
    )
    target_sec = sections[target_idx]
    if not existing_hist:
        session.add(
            SectionVersionHistory(
                id=uuid4(),
                project_id=project_id,
                document_id=base_doc.id,
                plan_id=base_doc.plan_id,
                document_version=int(base_doc.version),
                section_id=section_id,
                origin=_section_origin(target_sec),
                content_text=extract_section_text(target_sec),
                proposal_id=None,
                change_summary="Initial version before manual edit",
                created_at=base_doc.created_at,
            )
        )

    # Mutate ONLY the target section inside the deep-copied payload.
    preserved_ev = [r for r in (target_sec.get("evidence_refs") or []) if isinstance(r, dict)]
    preserved_cites = [str(c) for c in (target_sec.get("citation_ids") or [])]
    existing_blocks = [b for b in (target_sec.get("blocks") or []) if isinstance(b, dict)]

    if request.title is not None:
        target_sec["title"] = request.title.strip()
    sec_meta = dict(target_sec.get("metadata") or {})
    if request.diagram_specs:
        from app.diagrams.schemas import DiagramSpec

        validated_specs: dict[str, dict[str, Any]] = {}
        for block_id, raw_spec in request.diagram_specs.items():
            try:
                spec_obj = DiagramSpec.model_validate(raw_spec)
            except Exception as exc:
                raise GenerationError(
                    "invalid_diagram_spec",
                    f"Invalid diagram specification for block {block_id}: {exc}",
                    422,
                ) from exc
            validated_specs[str(block_id)] = spec_obj.model_dump(mode="json")

        for blk in target_sec.get("blocks") or []:
            if isinstance(blk, dict) and blk.get("block_type") == "diagram_placeholder":
                bid = str(blk.get("block_id") or "")
                if bid in validated_specs:
                    blk["diagram_spec"] = validated_specs[bid]
                    blk["title"] = validated_specs[bid]["title"]
                    blk["description"] = validated_specs[bid]["description"]

    if request.rich_content is not None:
        target_sec["blocks"] = tiptap_doc_to_canonical_blocks(
            request.rich_content,
            preserved_evidence=preserved_ev,
            preserved_citations=preserved_cites,
            existing_blocks=existing_blocks,
        )
        sec_meta["tiptap_doc"] = request.rich_content.model_dump(mode="json", exclude_none=True)
        history_text = tiptap_doc_to_plain_text(request.rich_content)
    else:
        plain = request.content or ""
        target_sec["blocks"] = _content_to_paragraph_blocks(
            plain,
            preserved_evidence=preserved_ev,
            preserved_citations=preserved_cites,
            existing_blocks=existing_blocks,
        )
        sec_meta.pop("tiptap_doc", None)
        history_text = extract_section_text(target_sec)
    target_sec["evidence_refs"] = preserved_ev
    target_sec["citation_ids"] = preserved_cites
    sec_meta["content_origin"] = "user_edited"
    sec_meta["edited_at"] = now.isoformat()
    sec_meta["edit_summary"] = request.change_summary
    target_sec["metadata"] = sec_meta
    sections[target_idx] = target_sec
    updated_payload["sections"] = sections

    meta = dict(updated_payload.get("metadata") or {})
    meta["document_id"] = str(new_doc_id)
    meta["generation_id"] = str(new_gen_id)
    meta["version"] = new_version
    updated_payload["metadata"] = meta

    # Lightweight completed generation row keeps FK and unique(generation_id) valid.
    session.add(
        DocumentGeneration(
            id=new_gen_id,
            project_id=project_id,
            plan_id=base_doc.plan_id,
            status="completed",
            stage="completed",
            provider="user_edit",
            model="section-editor",
            options={"edited_section_id": section_id, "previous_document_id": str(base_doc.id)},
            progress={"stage": "completed", "total_sections": len(sections)},
            usage={},
            report={"edited_section_id": section_id, "change_summary": request.change_summary},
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
        section_count=len(sections),
        valid=base_doc.valid,
        provider="user_edit",
        model="section-editor",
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
            section_id=section_id,
            origin="user_edited",
            content_text=history_text,
            proposal_id=None,
            change_summary=request.change_summary,
            created_at=now,
        )
    )
    await session.commit()
    await session.refresh(new_doc)

    return SectionEditResponse(
        document_id=new_doc.id,
        previous_document_id=base_doc.id,
        plan_id=new_doc.plan_id,
        previous_version=int(base_doc.version),
        version=int(new_doc.version),
        section_id=section_id,
        content_origin="user_edited",
        preserved_sections=max(0, len(sections) - 1),
        section=_section_detail(new_doc, target_sec, target_idx),
        created_at=now,
    )


async def get_section_revisions(
    session: AsyncSession, project_id: UUID, document_id: UUID, section_id: str
) -> SectionRevisionListResponse:
    doc = await _get_owned_document(session, project_id, document_id)
    rows = (
        (
            await session.execute(
                select(SectionVersionHistory)
                .where(
                    SectionVersionHistory.project_id == project_id,
                    SectionVersionHistory.plan_id == doc.plan_id,
                    SectionVersionHistory.section_id == section_id,
                )
                .order_by(
                    SectionVersionHistory.document_version.desc(),
                    SectionVersionHistory.created_at.desc(),
                )
            )
        )
        .scalars()
        .all()
    )
    items = [
        SectionRevisionRecord(
            revision_id=r.id,
            document_id=r.document_id,
            document_version=int(r.document_version),
            section_id=r.section_id,
            origin=r.origin,  # type: ignore[arg-type]
            content_text=r.content_text,
            proposal_id=r.proposal_id,
            change_summary=r.change_summary,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return SectionRevisionListResponse(
        document_id=doc.id,
        section_id=section_id,
        items=items,
        total=len(items),
    )


def merge_preserved_user_edited_sections(
    *,
    previous_doc_payload: dict[str, Any],
    new_doc_payload: dict[str, Any],
    target_section_ids: list[str] | None = None,
    preserve_origins: tuple[str, ...] = ("user_edited", "accepted_proposal"),
) -> tuple[dict[str, Any], list[str]]:
    """Preserve protected sections (user_edited, accepted_proposal) and non-targeted sections."""
    target_set = set(target_section_ids) if target_section_ids is not None else None
    protected_origins = set(preserve_origins)

    prev_by_id: dict[str, dict[str, Any]] = {}
    for sec in previous_doc_payload.get("sections") or []:
        if isinstance(sec, dict):
            sid = str(sec.get("section_id") or "")
            if sid:
                prev_by_id[sid] = copy.deepcopy(sec)

    if not prev_by_id:
        return new_doc_payload, []

    merged = copy.deepcopy(new_doc_payload)
    preserved_ids: list[str] = []
    sections = merged.get("sections") or []
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            continue
        sid = str(sec.get("section_id") or "")
        prev_sec = prev_by_id.get(sid)
        if prev_sec is None:
            continue
        is_protected_origin = _section_origin(prev_sec) in protected_origins
        is_untargeted = target_set is not None and sid not in target_set
        if is_protected_origin or is_untargeted:
            sections[idx] = prev_sec
            preserved_ids.append(sid)
    merged["sections"] = sections
    return merged, preserved_ids
