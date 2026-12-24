"""Strict Pydantic schemas for Phase 5 chunking, embeddings, retrieval and evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ChunkLevel = Literal["parent", "child"]
ChunkType = Literal[
    "section",
    "paragraph",
    "table",
    "code",
    "sql",
    "api_spec",
    "structured",
    "transcript",
    "mixed",
]
TokenCountMethod = Literal["tiktoken", "heuristic_word_estimate"]
RetrievalMode = Literal[
    "lexical_baseline",
    "dense",
    "sparse",
    "hybrid",
    "hybrid_rerank",
    "hybrid_corrective",
]
GenerationRetrievalMode = Literal[
    "auto",
    "lexical",
    "dense",
    "sparse",
    "hybrid",
    "hybrid_rerank",
    "hybrid_corrective",
]
IndexingStatus = Literal["pending", "running", "completed", "failed"]
EvidenceSufficiency = Literal["sufficient", "partial", "insufficient_evidence"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChunkingConfig(StrictModel):
    version: str = Field(default="1.0", max_length=32)
    child_target_tokens: int = Field(default=500, ge=50, le=2000)
    parent_target_tokens: int = Field(default=1500, ge=150, le=6000)
    overlap_ratio: float = Field(default=0.12, ge=0.0, le=0.35)
    min_chunk_tokens: int = Field(default=20, ge=1, le=500)


class ChunkProvenance(StrictModel):
    source_id: UUID
    source_type: str
    display_name: str
    source_block_ids: list[UUID] = Field(default_factory=list)
    heading_path: list[str] = Field(default_factory=list)
    page_start: int | None = None
    page_end: int | None = None
    slide_start: int | None = None
    slide_end: int | None = None
    timestamp_start: str | None = None
    timestamp_end: str | None = None
    locators: list[str] = Field(default_factory=list)


class DocumentChunkRecord(StrictModel):
    chunk_id: UUID
    project_id: UUID
    source_id: UUID
    parent_chunk_id: UUID | None = None
    level: ChunkLevel
    chunk_type: ChunkType
    order_index: int = Field(ge=0)
    content: str
    content_hash: str
    token_count: int = Field(ge=1)
    token_count_method: TokenCountMethod
    heading_path: list[str] = Field(default_factory=list)
    source_type: str
    source_block_ids: list[UUID] = Field(default_factory=list)
    page_start: int | None = None
    page_end: int | None = None
    timestamp_start: str | None = None
    timestamp_end: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievalFilter(StrictModel):
    project_id: UUID | None = None
    source_ids: list[UUID] | None = Field(default=None, max_length=100)
    source_types: list[str] | None = Field(default=None, max_length=30)
    document_types: list[str] | None = Field(default=None, max_length=30)
    heading_prefix: str | None = Field(default=None, max_length=300)
    chunk_types: list[ChunkType] | None = Field(default=None, max_length=20)
    page_min: int | None = Field(default=None, ge=1)
    page_max: int | None = Field(default=None, ge=1)
    timestamp_min: str | None = Field(default=None, max_length=40)
    timestamp_max: str | None = Field(default=None, max_length=40)


class RetrievalHit(StrictModel):
    chunk_id: UUID
    parent_chunk_id: UUID | None = None
    source_id: UUID
    source_type: str
    display_name: str = ""
    chunk_type: ChunkType
    content: str
    parent_content: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    source_block_ids: list[UUID] = Field(default_factory=list)
    page_start: int | None = None
    page_end: int | None = None
    timestamp_start: str | None = None
    timestamp_end: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)
    score: float
    dense_score: float | None = None
    dense_rank: int | None = None
    sparse_score: float | None = None
    sparse_rank: int | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None


class CorrectiveAttempt(StrictModel):
    attempt: int = Field(ge=1)
    query: str
    reason: str
    candidate_count: int = Field(ge=0)
    new_candidates: int = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)


class RetrievalQueryRequest(StrictModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: RetrievalMode = "hybrid"
    top_k: int = Field(default=8, ge=1, le=50)
    candidate_limit: int = Field(default=24, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1, le=200)
    include_parent_context: bool = True
    filters: RetrievalFilter | None = None
    enable_rerank: bool = False
    enable_corrective: bool = False
    max_corrective_attempts: int = Field(default=2, ge=1, le=4)


class RetrievalQueryResponse(StrictModel):
    project_id: UUID
    query: str
    mode: RetrievalMode
    sufficiency: EvidenceSufficiency
    confidence: float = Field(ge=0.0, le=1.0)
    hits: list[RetrievalHit] = Field(default_factory=list)
    candidate_count: int = Field(ge=0)
    latency_ms: float = Field(ge=0.0)
    reranker_used: str | None = None
    reranker_fallback: bool = False
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    corrective_attempts: list[CorrectiveAttempt] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class IndexingJobResponse(StrictModel):
    job_id: UUID
    project_id: UUID
    source_id: UUID
    status: IndexingStatus
    config_hash: str
    chunk_count: int = Field(ge=0)
    parent_chunk_count: int = Field(ge=0)
    child_chunk_count: int = Field(ge=0)
    embedding_count: int = Field(ge=0)
    provider: str | None = None
    model: str | None = None
    dimensions: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = Field(ge=0)
    created_at: datetime
    finished_at: datetime | None = None


class ChunkSummaryResponse(StrictModel):
    chunk_id: UUID
    source_id: UUID
    parent_chunk_id: UUID | None = None
    level: ChunkLevel
    chunk_type: ChunkType
    order_index: int
    content: str
    token_count: int
    token_count_method: TokenCountMethod
    heading_path: list[str] = Field(default_factory=list)
    source_block_ids: list[UUID] = Field(default_factory=list)
    page_start: int | None = None
    page_end: int | None = None
    timestamp_start: str | None = None
    timestamp_end: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)


class ChunkListResponse(StrictModel):
    items: list[ChunkSummaryResponse]
    total: int = Field(ge=0)


class RetrievalSelectionSummary(StrictModel):
    mode_requested: GenerationRetrievalMode = "auto"
    mode_used: str = "lexical"
    fallback_reason: str | None = None
    sufficiency: EvidenceSufficiency = "sufficient"
    selected_chunk_count: int = Field(default=0, ge=0)
    selected_source_ids: list[UUID] = Field(default_factory=list)
    selected_block_ids: list[UUID] = Field(default_factory=list)
    latency_ms: float = Field(default=0.0, ge=0.0)
    corrective_attempts: int = Field(default=0, ge=0)
    reranker_used: str | None = None
    reranker_fallback: bool = False


class RetrievalCaseMetrics(StrictModel):
    case_id: str
    query: str
    difficulty: str
    category: str
    expect_absent: bool
    human_reviewed: bool
    expected_block_count: int
    retrieved_block_ids: list[str] = Field(default_factory=list)
    recall_at_k: float
    precision_at_k: float
    mrr: float
    ndcg_at_k: float
    source_coverage: float
    relevant_block_coverage: float
    candidate_count: int
    latency_ms: float
    empty_result: bool
    failed: bool
    sufficiency: EvidenceSufficiency = "sufficient"


class RetrievalModeReport(StrictModel):
    mode: RetrievalMode
    top_k: int
    case_count: int
    answerable_case_count: int
    absent_case_count: int
    absent_correct_abstentions: int
    mean_recall_at_k: float
    mean_precision_at_k: float
    mrr: float
    mean_ndcg_at_k: float
    mean_source_coverage: float
    mean_relevant_block_coverage: float
    mean_latency_ms: float
    mean_candidate_count: float
    empty_result_rate: float
    failure_rate: float
    cases: list[RetrievalCaseMetrics] = Field(default_factory=list)


class RetrievalEvaluationReport(StrictModel):
    dataset_version: str = "1.0"
    total_cases: int
    human_reviewed_cases: int = 0
    top_k: int = 5
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    notes: list[str] = Field(default_factory=list)
    modes: dict[str, RetrievalModeReport] = Field(default_factory=dict)
