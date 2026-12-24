"""Strict Pydantic v2 schemas for Phase 7 Milestone B background jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

JobType = Literal[
    "ingest_source",
    "index_source",
    "generate_document",
    "consistency_analyze",
    "export_document",
]
JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JobSubmitRequest(StrictModel):
    job_type: JobType
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    max_attempts: int | None = Field(default=None, ge=1, le=10)


class JobResponse(StrictModel):
    job_id: UUID
    project_id: UUID
    job_type: JobType
    status: JobStatus
    progress_percent: int = Field(ge=0, le=100)
    progress_stage: str
    idempotency_key: str | None = None
    attempts: int = Field(ge=0)
    max_attempts: int = Field(ge=1)
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    heartbeat_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class JobListResponse(StrictModel):
    items: list[JobResponse]
    total: int = Field(ge=0)


class JobResultResponse(StrictModel):
    job_id: UUID
    project_id: UUID
    job_type: JobType
    status: JobStatus
    result: dict[str, Any]


class JobReconcileResponse(StrictModel):
    reconciled_count: int = Field(ge=0)
    job_ids: list[UUID] = Field(default_factory=list)
