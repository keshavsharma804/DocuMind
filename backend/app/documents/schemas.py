"""Phase 7 Milestone C — section-level editing and revision schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.documents.richtext import RichDocument

ContentOrigin = Literal["ai_generated", "user_edited", "source_derived", "accepted_proposal"]
ExportFormat = Literal["md", "docx", "pdf"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentSectionDetail(StrictModel):
    document_id: UUID
    document_version: int = Field(ge=1)
    section_id: str
    order_index: int = Field(ge=0)
    title: str
    section_type: str = "content"
    content_origin: ContentOrigin = "ai_generated"
    text: str = ""
    rich_content: dict[str, Any] | None = None
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentSectionListResponse(StrictModel):
    document_id: UUID
    plan_id: UUID
    version: int = Field(ge=1)
    title: str
    document_type: str
    items: list[DocumentSectionDetail]
    total: int = Field(ge=0)


class SectionEditRequest(StrictModel):
    expected_version: int = Field(ge=1)
    content: str | None = Field(default=None, max_length=200_000)
    rich_content: RichDocument | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    diagram_specs: dict[str, dict[str, Any]] | None = None
    change_summary: str = Field(default="Manual section edit", min_length=1, max_length=500)

    @model_validator(mode="after")
    def require_content_or_rich_content(self) -> SectionEditRequest:
        if self.content is None and self.rich_content is None and not self.diagram_specs:
            raise ValueError("Provide either 'rich_content', 'content', or 'diagram_specs'.")
        return self


class SectionEditResponse(StrictModel):
    document_id: UUID
    previous_document_id: UUID
    plan_id: UUID
    previous_version: int = Field(ge=1)
    version: int = Field(ge=1)
    section_id: str
    content_origin: Literal["user_edited"] = "user_edited"
    preserved_sections: int = Field(ge=0)
    section: DocumentSectionDetail
    created_at: datetime


class SectionRevisionRecord(StrictModel):
    revision_id: UUID
    document_id: UUID
    document_version: int = Field(ge=1)
    section_id: str
    origin: ContentOrigin
    content_text: str
    proposal_id: UUID | None = None
    change_summary: str
    created_at: datetime


class SectionRevisionListResponse(StrictModel):
    document_id: UUID
    section_id: str
    items: list[SectionRevisionRecord]
    total: int = Field(ge=0)


class ExportArtifactResponse(StrictModel):
    export_id: str
    project_id: UUID
    document_id: UUID
    document_version: int = Field(ge=1)
    format: ExportFormat
    filename: str
    media_type: str
    size_bytes: int = Field(ge=0)
    sha256: str
    created_at: datetime
    download_url: str
