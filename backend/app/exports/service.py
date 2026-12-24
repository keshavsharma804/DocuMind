"""Unified document export service for Markdown, DOCX, and PDF."""

from __future__ import annotations

import re
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.documents.schemas import ExportArtifactResponse, ExportFormat
from app.exports.docx import render_document_docx
from app.exports.markdown import render_document_markdown
from app.exports.pdf import render_document_pdf
from app.exports.storage import load_export_artifact, save_export_artifact
from app.generation.errors import GenerationError
from app.generation.models import GeneratedDocument

_FORMAT_META: dict[str, tuple[str, str]] = {
    "md": ("md", "text/markdown; charset=utf-8"),
    "docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "pdf": ("pdf", "application/pdf"),
}


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title.strip()).strip("-").lower()
    return slug[:64] or "document"


def render_bytes(
    *,
    fmt: ExportFormat,
    doc_payload: dict,
    title: str,
    document_type: str,
    version: int,
) -> bytes:
    if fmt == "md":
        return render_document_markdown(
            doc_payload=doc_payload, title=title, document_type=document_type, version=version
        )
    if fmt == "docx":
        return render_document_docx(
            doc_payload=doc_payload, title=title, document_type=document_type, version=version
        )
    if fmt == "pdf":
        return render_document_pdf(
            doc_payload=doc_payload, title=title, document_type=document_type, version=version
        )
    raise GenerationError("unsupported_export_format", f"Unsupported export format: {fmt}.", 422)


async def export_document_version(
    session: AsyncSession,
    *,
    project_id: UUID,
    document_id: UUID,
    fmt: ExportFormat,
    settings: Settings,
) -> tuple[ExportArtifactResponse, bytes]:
    """Export one immutable ``GeneratedDocument`` version and persist to controlled storage."""
    if fmt not in _FORMAT_META:
        raise GenerationError(
            "unsupported_export_format", f"Unsupported export format: {fmt}.", 422
        )

    doc = (
        await session.execute(
            select(GeneratedDocument).where(
                GeneratedDocument.id == document_id,
                GeneratedDocument.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if doc is None:
        raise GenerationError("document_not_found", "Document not found.", 404)

    ext, media_type = _FORMAT_META[fmt]
    filename = f"{_slugify(doc.title)}-v{int(doc.version)}.{ext}"
    content = render_bytes(
        fmt=fmt,
        doc_payload=dict(doc.document or {}),
        title=doc.title,
        document_type=doc.document_type,
        version=int(doc.version),
    )
    meta = save_export_artifact(
        settings,
        project_id=project_id,
        document_id=doc.id,
        document_version=int(doc.version),
        fmt=fmt,
        filename=filename,
        media_type=media_type,
        content=content,
    )
    export_id = str(meta["export_id"])
    artifact = ExportArtifactResponse(
        export_id=export_id,
        project_id=project_id,
        document_id=doc.id,
        document_version=int(doc.version),
        format=fmt,
        filename=filename,
        media_type=media_type,
        size_bytes=int(meta["size_bytes"]),  # type: ignore[arg-type]
        sha256=str(meta["sha256"]),
        created_at=datetime.fromisoformat(str(meta["created_at"])),
        download_url=f"/api/v1/projects/{project_id}/exports/{export_id}/download",
    )
    return artifact, content


def get_persisted_export(
    settings: Settings,
    *,
    project_id: UUID,
    export_id: str,
) -> tuple[dict[str, object], bytes]:
    loaded = load_export_artifact(settings, project_id=project_id, export_id=export_id)
    if loaded is None:
        raise GenerationError("export_not_found", "Export artifact not found.", 404)
    return loaded
