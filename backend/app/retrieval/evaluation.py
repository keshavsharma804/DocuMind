"""Repeatable Phase 5 retrieval evaluation dataset and multi-mode harness.

Evaluation-first design: this module defines 18 synthetic technical retrieval
test cases backed by realistic multi-source project fixtures, with expected
``source_block_id`` labels verified directly against fixture contents.
No test case is marked ``human_reviewed=True``.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID

from app.planning.sources import BlockSnapshot, SourceSnapshot, _tokens
from app.retrieval.schemas import (
    ChunkingConfig,
    EvidenceSufficiency,
    RetrievalCaseMetrics,
    RetrievalEvaluationReport,
    RetrievalHit,
    RetrievalMode,
    RetrievalModeReport,
)


def _uuid(value: int) -> UUID:
    return UUID(int=value)


def _block(
    block_id: int,
    content: str,
    *,
    order_index: int,
    block_type: str = "paragraph",
    heading_path: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> BlockSnapshot:
    return BlockSnapshot(
        block_id=_uuid(block_id),
        block_type=block_type,
        content=content,
        order_index=order_index,
        heading_path=list(heading_path or []),
        metadata=dict(metadata or {}),
    )


def _source(
    source_id: int,
    display_name: str,
    source_type: str,
    blocks: list[BlockSnapshot],
) -> SourceSnapshot:
    return SourceSnapshot(
        source_id=_uuid(source_id),
        display_name=display_name,
        source_type=source_type,
        extraction_status="completed",
        original_filename=f"{display_name.lower().replace(' ', '-')}.{source_type}",
        blocks=blocks,
    )


@dataclass(frozen=True)
class RetrievalEvalCase:
    case_id: str
    query: str
    category: str
    difficulty: str
    expected_block_ids: tuple[UUID, ...]
    expected_information: str
    relevant_metadata: dict[str, Any] = field(default_factory=dict)
    expect_absent: bool = False
    human_reviewed: bool = False
    review_note: str = "Synthetic fixture verified programmatically; not human-reviewed."


def build_eval_sources() -> list[SourceSnapshot]:
    """Build deterministic multi-source synthetic technical fixtures."""
    long_doc_filler = [
        _block(
            5100 + i,
            (
                f"Operational runbook note {i}: routine health checks verify TCP reachability "
                "across staging workers during nightly maintenance windows. Standard log rotation "
                "archives compressed text files to regional object storage every 24 hours."
            ),
            order_index=i,
            heading_path=["Operations", f"Maintenance Section {i}"],
            metadata={"page": i + 1},
        )
        for i in range(1, 16)
    ]
    long_doc_blocks = [
        _block(
            5001,
            "Platform Reliability Handbook covers deployment topology, backup policies, "
            "and disaster recovery procedures for the LedgerFlow billing service.",
            order_index=0,
            heading_path=["Platform Reliability Handbook", "Introduction"],
            metadata={"page": 1},
        ),
        *long_doc_filler[:10],
        _block(
            5099,
            "Buried disaster recovery requirement: the cold-standby PostgreSQL replica in "
            "eu-central-1 must achieve RPO <= 5 minutes and RTO <= 18 minutes during regional "
            "failover drills using pg_basebackup WAL streaming.",
            order_index=11,
            heading_path=["Platform Reliability Handbook", "Disaster Recovery", "Failover SLA"],
            metadata={"page": 12},
        ),
        *long_doc_filler[10:],
    ]

    return [
        # Source 1: OpenAPI / API specification
        _source(
            1,
            "LedgerFlow API Spec",
            "openapi",
            [
                _block(
                    1001,
                    "POST /api/v1/projects/{project_id}/invoices creates a draft invoice. "
                    "Required body fields: customer_id (UUID), currency (ISO-4217), and line_items "
                    "(non-empty array). Optional header: Idempotency-Key (max 200 chars).",
                    order_index=0,
                    block_type="code",
                    heading_path=["API", "Invoices", "Create Invoice"],
                    metadata={"page": 1},
                ),
                _block(
                    1002,
                    "GET /api/v1/projects/{project_id}/invoices/{invoice_id} returns invoice "
                    "status, tax_amount, total_cents, and audit trail. Returns 404 when the "
                    "invoice does not belong to project_id.",
                    order_index=1,
                    block_type="code",
                    heading_path=["API", "Invoices", "Get Invoice"],
                    metadata={"page": 2},
                ),
                _block(
                    1003,
                    "Authentication middleware validates RS256 JWT bearer tokens via the "
                    "Authorization header. Access tokens expire after 15 minutes; refresh tokens "
                    "use HttpOnly cookies with rotation.",
                    order_index=2,
                    heading_path=["API", "Security", "JWT Authentication"],
                    metadata={"page": 3},
                ),
                _block(
                    1004,
                    "Authorization (RBAC) checks project membership roles (owner, editor, viewer) "
                    "after authentication succeeds. Service-to-service calls use scoped "
                    "HMAC-SHA256 request signatures rather than user roles.",
                    order_index=3,
                    heading_path=["API", "Security", "RBAC Authorization"],
                    metadata={"page": 3},
                ),
                _block(
                    1005,
                    "Rate limiting enforces 120 requests per minute per tenant using a Redis "
                    "sliding window counter and returns HTTP 429 with Retry-After header.",
                    order_index=4,
                    heading_path=["API", "Limits", "Rate Limiting"],
                    metadata={"page": 4},
                ),
            ],
        ),
        # Source 2: Database schema (SQL)
        _source(
            2,
            "LedgerFlow Database Schema",
            "sql",
            [
                _block(
                    2001,
                    "CREATE TABLE invoices (id UUID PRIMARY KEY, project_id UUID NOT NULL, "
                    "customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE RESTRICT, "
                    "status VARCHAR(24) NOT NULL, total_cents INTEGER NOT NULL "
                    "CHECK (total_cents >= 0), "
                    "user_id UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now());",
                    order_index=0,
                    block_type="sql",
                    heading_path=["Database", "Tables", "invoices"],
                    metadata={"page": 1},
                ),
                _block(
                    2002,
                    "CREATE TABLE invoice_items (id UUID PRIMARY KEY, "
                    "invoice_id UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE, "
                    "sku VARCHAR(64) NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0), "
                    "unit_price_cents INTEGER NOT NULL);",
                    order_index=1,
                    block_type="sql",
                    heading_path=["Database", "Tables", "invoice_items"],
                    metadata={"page": 1},
                ),
                _block(
                    2003,
                    "CREATE INDEX ix_invoices_project_status ON invoices(project_id, status); "
                    "All tenant queries MUST filter on project_id to enforce isolation.",
                    order_index=2,
                    block_type="sql",
                    heading_path=["Database", "Indexes", "Tenant Isolation"],
                    metadata={"page": 2},
                ),
            ],
        ),
        # Source 3: Architecture Decision Records (Markdown)
        _source(
            3,
            "Architecture Decisions",
            "markdown",
            [
                _block(
                    3001,
                    "ADR-001: We selected PostgreSQL 16 as the primary transactional datastore "
                    "instead of MongoDB because invoice ledgers require strict ACID transactions, "
                    "foreign key constraints, and decimal-safe reporting.",
                    order_index=0,
                    heading_path=["ADRs", "ADR-001", "Primary Datastore"],
                    metadata={"page": 1},
                ),
                _block(
                    3002,
                    "ADR-002: Webhook delivery timeout is set to 30 seconds with exponential "
                    "backoff up to 5 attempts before routing failed events to the "
                    "dead-letter queue.",
                    order_index=1,
                    heading_path=["ADRs", "ADR-002", "Webhook Retries"],
                    metadata={"page": 2},
                ),
                _block(
                    3003,
                    "ADR-003: Synchronous request validation runs inside FastAPI, while PDF "
                    "invoice rendering is offloaded to an asynchronous background worker "
                    "consuming Redis streams.",
                    order_index=2,
                    heading_path=["ADRs", "ADR-003", "Async Rendering"],
                    metadata={"page": 3},
                ),
                _block(
                    3004,
                    "Security constraint: all uploaded invoice attachments must be scanned for "
                    "disallowed executable MIME types and capped at 25 MB per file.",
                    order_index=3,
                    heading_path=["Constraints", "File Uploads"],
                    metadata={"page": 4},
                ),
                _block(
                    3005,
                    "Cache invalidation uses write-through Redis keys prefixed with tenant_id, "
                    "whereas session revocation stores revoked JWT jti identifiers in a TTL set.",
                    order_index=4,
                    heading_path=["Architecture", "Caching and Sessions"],
                    metadata={"page": 5},
                ),
            ],
        ),
        # Source 4: Meeting Transcript (conflicting & repeated info)
        _source(
            4,
            "Engineering Sync Transcript",
            "transcript",
            [
                _block(
                    4001,
                    "[00:04:10] Priya: For outbound webhook delivery, operations proposed lowering "
                    "the timeout to 10 seconds so stuck customer endpoints do not saturate "
                    "workers.",
                    order_index=0,
                    block_type="transcript",
                    heading_path=["Engineering Sync", "Webhooks"],
                    metadata={"timestamp_start": "00:04:10", "timestamp_end": "00:04:32"},
                ),
                _block(
                    4002,
                    "[00:11:25] Arun: Reminder that rate limiting remains 120 requests per minute "
                    "per tenant in Redis, matching the API specification.",
                    order_index=1,
                    block_type="transcript",
                    heading_path=["Engineering Sync", "Rate Limits"],
                    metadata={"timestamp_start": "00:11:25", "timestamp_end": "00:11:45"},
                ),
                _block(
                    4003,
                    "[00:18:02] Mei: Invoice data retention policy is 7 years for tax compliance, "
                    "while debug webhook payloads are purged after 30 days.",
                    order_index=2,
                    block_type="transcript",
                    heading_path=["Engineering Sync", "Retention"],
                    metadata={"timestamp_start": "00:18:02", "timestamp_end": "00:18:20"},
                ),
            ],
        ),
        # Source 5: Long Reliability Handbook
        _source(
            5,
            "Platform Reliability Handbook",
            "pdf",
            long_doc_blocks,
        ),
    ]


def build_eval_cases() -> list[RetrievalEvalCase]:
    """Return 18 independently labeled synthetic evaluation cases."""
    return [
        RetrievalEvalCase(
            case_id="exact_jwt_rs256",
            query="RS256 JWT bearer token expiration",
            category="exact_terminology",
            difficulty="easy",
            expected_block_ids=(_uuid(1003),),
            expected_information="RS256 JWT access tokens expire after 15 minutes.",
            relevant_metadata={"source_type": "openapi"},
        ),
        RetrievalEvalCase(
            case_id="exact_user_id_column",
            query="user_id column in invoices table",
            category="exact_terminology",
            difficulty="easy",
            expected_block_ids=(_uuid(2001),),
            expected_information="invoices table defines user_id UUID NOT NULL.",
            relevant_metadata={"source_type": "sql"},
        ),
        RetrievalEvalCase(
            case_id="semantic_how_users_sign_in",
            query="How long before a logged-in client must renew its credentials?",
            category="semantic_paraphrase",
            difficulty="hard",
            expected_block_ids=(_uuid(1003),),
            expected_information="Access tokens expire after 15 minutes; refresh tokens rotate.",
        ),
        RetrievalEvalCase(
            case_id="semantic_too_many_calls",
            query="What prevents a single customer from flooding the API?",
            category="semantic_paraphrase",
            difficulty="medium",
            expected_block_ids=(_uuid(1005), _uuid(4002)),
            expected_information="Redis sliding window rate limit of 120 req/min returns 429.",
        ),
        RetrievalEvalCase(
            case_id="api_create_invoice_params",
            query="POST /api/v1/projects/{project_id}/invoices required body parameters",
            category="api_lookup",
            difficulty="easy",
            expected_block_ids=(_uuid(1001),),
            expected_information="customer_id, currency, line_items; optional Idempotency-Key.",
            relevant_metadata={"source_type": "openapi"},
        ),
        RetrievalEvalCase(
            case_id="api_get_invoice_isolation",
            query="GET /api/v1/projects/{project_id}/invoices/{invoice_id} cross-project error",
            category="api_lookup",
            difficulty="medium",
            expected_block_ids=(_uuid(1002),),
            expected_information="Returns 404 if invoice does not belong to project_id.",
            relevant_metadata={"source_type": "openapi"},
        ),
        RetrievalEvalCase(
            case_id="db_fk_cascade_items",
            query="foreign key cascade relationship between invoice_items and invoices",
            category="database_schema",
            difficulty="easy",
            expected_block_ids=(_uuid(2002),),
            expected_information="invoice_id REFERENCES invoices(id) ON DELETE CASCADE.",
            relevant_metadata={"source_type": "sql"},
        ),
        RetrievalEvalCase(
            case_id="db_composite_index",
            query="index used to speed up tenant invoice status queries",
            category="database_schema",
            difficulty="medium",
            expected_block_ids=(_uuid(2003),),
            expected_information="ix_invoices_project_status on invoices(project_id, status).",
            relevant_metadata={"source_type": "sql"},
        ),
        RetrievalEvalCase(
            case_id="arch_why_postgres",
            query="Why was PostgreSQL 16 chosen instead of MongoDB?",
            category="architecture_decision",
            difficulty="easy",
            expected_block_ids=(_uuid(3001),),
            expected_information="Strict ACID transactions, foreign keys, decimal-safe reporting.",
            relevant_metadata={"source_type": "markdown"},
        ),
        RetrievalEvalCase(
            case_id="arch_async_pdf",
            query="How are PDF invoices rendered without blocking API requests?",
            category="architecture_decision",
            difficulty="medium",
            expected_block_ids=(_uuid(3003),),
            expected_information="Background worker consumes Redis streams for PDF rendering.",
        ),
        RetrievalEvalCase(
            case_id="constraint_upload_cap",
            query="maximum allowed file size for uploaded invoice attachments",
            category="technical_constraint",
            difficulty="easy",
            expected_block_ids=(_uuid(3004),),
            expected_information="25 MB cap and executable MIME scan.",
        ),
        RetrievalEvalCase(
            case_id="buried_dr_rpo_rto",
            query="cold-standby replica RPO and RTO failover SLA in eu-central-1",
            category="buried_long_document",
            difficulty="hard",
            expected_block_ids=(_uuid(5099),),
            expected_information="RPO <= 5 minutes and RTO <= 18 minutes via pg_basebackup.",
            relevant_metadata={"source_type": "pdf", "page": 12},
        ),
        RetrievalEvalCase(
            case_id="distinct_authz_vs_authn",
            query="How does RBAC authorization differ from JWT authentication?",
            category="similar_distinct_concepts",
            difficulty="medium",
            expected_block_ids=(_uuid(1004),),
            expected_information="RBAC checks project membership roles after authentication.",
        ),
        RetrievalEvalCase(
            case_id="distinct_cache_vs_revocation",
            query="Redis JWT revocation versus write-through cache invalidation",
            category="similar_distinct_concepts",
            difficulty="medium",
            expected_block_ids=(_uuid(3005),),
            expected_information="tenant_id write-through cache vs jti TTL revocation set.",
        ),
        RetrievalEvalCase(
            case_id="conflict_webhook_timeout",
            query="webhook delivery timeout duration across ADR and meeting transcript",
            category="conflicting_sources",
            difficulty="hard",
            expected_block_ids=(_uuid(3002), _uuid(4001)),
            expected_information="ADR-002 specifies 30 seconds; transcript proposes 10 seconds.",
        ),
        RetrievalEvalCase(
            case_id="repeated_rate_limit_sources",
            query="120 requests per minute tenant rate limit confirmation",
            category="repeated_cross_source",
            difficulty="medium",
            expected_block_ids=(_uuid(1005), _uuid(4002)),
            expected_information="Confirmed in both API spec and engineering sync transcript.",
        ),
        RetrievalEvalCase(
            case_id="multi_block_retention_and_tax",
            query="invoice tax data retention period and invoice table customer reference",
            category="multi_block_synthesis",
            difficulty="hard",
            expected_block_ids=(_uuid(4003), _uuid(2001)),
            expected_information="7-year retention for tax compliance and customer_id FK.",
        ),
        RetrievalEvalCase(
            case_id="absent_graphql_subscription",
            query="What is the GraphQL subscription endpoint for Kubernetes GPU autoscaling?",
            category="absent_answer",
            difficulty="hard",
            expected_block_ids=(),
            expected_information=(
                "No GraphQL subscription or GPU autoscaling info exists in sources."
            ),
            expect_absent=True,
        ),
    ]


def _dcg(relevances: list[float], k: int) -> float:
    score = 0.0
    for idx, rel in enumerate(relevances[:k]):
        if rel > 0:
            score += rel / math.log2(idx + 2)
    return score


def compute_case_metrics(
    case: RetrievalEvalCase,
    hits: list[RetrievalHit],
    *,
    block_to_source: dict[UUID, UUID],
    top_k: int,
    candidate_count: int,
    latency_ms: float,
    failed: bool = False,
    sufficiency: EvidenceSufficiency = "sufficient",
) -> RetrievalCaseMetrics:
    expected = set(case.expected_block_ids)
    expected_sources = {block_to_source[bid] for bid in expected if bid in block_to_source}

    # Flatten block IDs in hit rank order, deduplicating while preserving first appearance.
    ranked_blocks: list[UUID] = []
    seen: set[UUID] = set()
    for hit in hits[:top_k]:
        for bid in hit.source_block_ids:
            if bid not in seen:
                seen.add(bid)
                ranked_blocks.append(bid)

    retrieved_set = set(ranked_blocks)
    empty_result = len(hits) == 0

    if case.expect_absent:
        # For absent queries, abstaining (empty/insufficient_evidence) counts as success.
        recall = 1.0 if (empty_result or sufficiency == "insufficient_evidence") else 0.0
        precision = 1.0 if empty_result else 0.0
        mrr = recall
        ndcg = recall
        source_cov = 1.0
        block_cov = 1.0
    else:
        matched_blocks = expected & retrieved_set
        recall = len(matched_blocks) / len(expected) if expected else 1.0
        hit_rel: list[float] = []
        hit_matched_sources: set[UUID] = set()
        for hit in hits[:top_k]:
            is_rel = any(bid in expected for bid in hit.source_block_ids)
            hit_rel.append(1.0 if is_rel else 0.0)
            if is_rel:
                hit_matched_sources.add(hit.source_id)
        precision = sum(hit_rel) / top_k if top_k > 0 else 0.0
        mrr = 0.0
        for idx, rel in enumerate(hit_rel):
            if rel > 0:
                mrr = 1.0 / (idx + 1)
                break
        ideal = [1.0] * min(len(expected), top_k)
        idcg = _dcg(ideal, top_k)
        ndcg = (_dcg(hit_rel, top_k) / idcg) if idcg > 0 else 0.0
        source_cov = (
            len(expected_sources & hit_matched_sources) / len(expected_sources)
            if expected_sources
            else 1.0
        )
        block_cov = recall

    return RetrievalCaseMetrics(
        case_id=case.case_id,
        query=case.query,
        difficulty=case.difficulty,
        category=case.category,
        expect_absent=case.expect_absent,
        human_reviewed=case.human_reviewed,
        expected_block_count=len(expected),
        retrieved_block_ids=[str(bid) for bid in ranked_blocks],
        recall_at_k=round(recall, 4),
        precision_at_k=round(precision, 4),
        mrr=round(mrr, 4),
        ndcg_at_k=round(ndcg, 4),
        source_coverage=round(source_cov, 4),
        relevant_block_coverage=round(block_cov, 4),
        candidate_count=candidate_count,
        latency_ms=round(latency_ms, 4),
        empty_result=empty_result,
        failed=failed,
        sufficiency=sufficiency,
    )


def _aggregate_mode(
    mode: RetrievalMode, top_k: int, cases: list[RetrievalCaseMetrics]
) -> RetrievalModeReport:
    answerable = [c for c in cases if not c.expect_absent]
    absent = [c for c in cases if c.expect_absent]
    denom = max(1, len(answerable))
    total = max(1, len(cases))
    return RetrievalModeReport(
        mode=mode,
        top_k=top_k,
        case_count=len(cases),
        answerable_case_count=len(answerable),
        absent_case_count=len(absent),
        absent_correct_abstentions=sum(
            1 for c in absent if c.empty_result or c.sufficiency == "insufficient_evidence"
        ),
        mean_recall_at_k=round(sum(c.recall_at_k for c in answerable) / denom, 4),
        mean_precision_at_k=round(sum(c.precision_at_k for c in answerable) / denom, 4),
        mrr=round(sum(c.mrr for c in answerable) / denom, 4),
        mean_ndcg_at_k=round(sum(c.ndcg_at_k for c in answerable) / denom, 4),
        mean_source_coverage=round(sum(c.source_coverage for c in answerable) / denom, 4),
        mean_relevant_block_coverage=round(
            sum(c.relevant_block_coverage for c in answerable) / denom, 4
        ),
        mean_latency_ms=round(sum(c.latency_ms for c in cases) / total, 4),
        mean_candidate_count=round(sum(c.candidate_count for c in cases) / total, 2),
        empty_result_rate=round(sum(1 for c in cases if c.empty_result) / total, 4),
        failure_rate=round(sum(1 for c in cases if c.failed) / total, 4),
        cases=cases,
    )


def run_phase4_lexical_baseline(
    sources: list[SourceSnapshot],
    query: str,
    *,
    top_k: int = 5,
) -> tuple[list[RetrievalHit], int, EvidenceSufficiency]:
    """Replicate Phase 4 lexical overlap ranking directly over source blocks."""
    q_tokens = _tokens(query)
    scored: list[tuple[float, SourceSnapshot, BlockSnapshot]] = []
    for source in sources:
        for block in source.blocks:
            b_tokens = _tokens(f"{' '.join(block.heading_path)} {block.content}")
            overlap = len(q_tokens & b_tokens)
            if overlap <= 0:
                continue
            score = overlap / max(1, len(q_tokens))
            scored.append((score, source, block))
    scored.sort(key=lambda item: (-item[0], item[1].source_id, item[2].order_index))
    hits: list[RetrievalHit] = []
    for score, source, block in scored[:top_k]:
        hits.append(
            RetrievalHit(
                chunk_id=block.block_id,
                parent_chunk_id=None,
                source_id=source.source_id,
                source_type=source.source_type,
                display_name=source.display_name,
                chunk_type="paragraph",
                content=block.content,
                heading_path=list(block.heading_path),
                source_block_ids=[block.block_id],
                page_start=block.metadata.get("page"),
                page_end=block.metadata.get("page"),
                timestamp_start=block.metadata.get("timestamp_start"),
                timestamp_end=block.metadata.get("timestamp_end"),
                score=round(score, 4),
                sparse_score=round(score, 4),
            )
        )
    if not hits:
        return [], 0, "insufficient_evidence"
    sufficiency: EvidenceSufficiency = "sufficient" if hits[0].score >= 0.4 else "partial"
    return hits, len(scored), sufficiency


def evaluate_baseline_only(*, top_k: int = 5) -> RetrievalEvaluationReport:
    """Evaluate only the existing Phase 4 lexical baseline before Phase 5 changes."""
    sources = build_eval_sources()
    cases = build_eval_cases()
    block_to_source = {
        block.block_id: source.source_id for source in sources for block in source.blocks
    }
    case_results: list[RetrievalCaseMetrics] = []
    for case in cases:
        started = perf_counter()
        hits, cand_count, sufficiency = run_phase4_lexical_baseline(
            sources, case.query, top_k=top_k
        )
        elapsed_ms = (perf_counter() - started) * 1000
        case_results.append(
            compute_case_metrics(
                case,
                hits,
                block_to_source=block_to_source,
                top_k=top_k,
                candidate_count=cand_count,
                latency_ms=elapsed_ms,
                sufficiency=sufficiency,
            )
        )
    return RetrievalEvaluationReport(
        total_cases=len(cases),
        human_reviewed_cases=sum(1 for c in cases if c.human_reviewed),
        top_k=top_k,
        notes=[
            "Baseline evaluation executed BEFORE implementing Phase 5 chunking/pgvector.",
            "0/18 cases are human-reviewed; labels verified programmatically against fixtures.",
        ],
        modes={"lexical_baseline": _aggregate_mode("lexical_baseline", top_k, case_results)},
    )


def evaluate_all_modes(
    *,
    top_k: int = 5,
    chunking_config: ChunkingConfig | None = None,
    embedding_dimensions: int = 128,
    rrf_k: int = 60,
) -> RetrievalEvaluationReport:
    """Run all 6 required retrieval configurations on the deterministic offline harness."""
    from app.retrieval.chunking import chunk_source
    from app.retrieval.embeddings import DeterministicHashEmbeddingProvider
    from app.retrieval.reranker import DeterministicOverlapReranker
    from app.retrieval.search import InMemoryRetrievalIndex, RetrievalEngine

    project_id = _uuid(900001)
    sources = build_eval_sources()
    cases = build_eval_cases()
    block_to_source = {
        block.block_id: source.source_id for source in sources for block in source.blocks
    }
    config = chunking_config or ChunkingConfig(
        child_target_tokens=160,
        parent_target_tokens=480,
        overlap_ratio=0.12,
        min_chunk_tokens=10,
    )
    chunks = []
    source_names = {s.source_id: s.display_name for s in sources}
    for source in sources:
        chunks.extend(chunk_source(project_id, source, config=config))

    embedder = DeterministicHashEmbeddingProvider(dimensions=embedding_dimensions)
    child_chunks = [c for c in chunks if c.level == "child"]
    vectors = embedder.embed_batch_sync([c.content for c in child_chunks])
    index = InMemoryRetrievalIndex(
        chunks=chunks,
        embeddings={c.chunk_id: vec for c, vec in zip(child_chunks, vectors, strict=True)},
        source_names=source_names,
    )
    reranker = DeterministicOverlapReranker()
    engine = RetrievalEngine(
        embedder=embedder,
        reranker=reranker,
        rrf_k=rrf_k,
    )

    modes: list[RetrievalMode] = [
        "lexical_baseline",
        "dense",
        "sparse",
        "hybrid",
        "hybrid_rerank",
        "hybrid_corrective",
    ]
    report_modes: dict[str, RetrievalModeReport] = {}

    for mode in modes:
        case_results: list[RetrievalCaseMetrics] = []
        for case in cases:
            started = perf_counter()
            failed = False
            try:
                if mode == "lexical_baseline":
                    hits, cand_count, sufficiency = run_phase4_lexical_baseline(
                        sources, case.query, top_k=top_k
                    )
                else:
                    response = engine.query_in_memory_sync(
                        project_id=project_id,
                        index=index,
                        query=case.query,
                        mode=mode,
                        top_k=top_k,
                        candidate_limit=max(20, top_k * 4),
                        enable_rerank=(mode == "hybrid_rerank"),
                        enable_corrective=(mode == "hybrid_corrective"),
                        max_corrective_attempts=2,
                    )
                    hits = response.hits
                    cand_count = response.candidate_count
                    sufficiency = response.sufficiency
            except Exception:
                hits, cand_count, sufficiency, failed = [], 0, "insufficient_evidence", True
            elapsed_ms = (perf_counter() - started) * 1000
            case_results.append(
                compute_case_metrics(
                    case,
                    hits,
                    block_to_source=block_to_source,
                    top_k=top_k,
                    candidate_count=cand_count,
                    latency_ms=elapsed_ms,
                    failed=failed,
                    sufficiency=sufficiency,
                )
            )
        report_modes[mode] = _aggregate_mode(mode, top_k, case_results)

    return RetrievalEvaluationReport(
        total_cases=len(cases),
        human_reviewed_cases=sum(1 for c in cases if c.human_reviewed),
        top_k=top_k,
        generated_at=datetime.now(UTC),
        notes=[
            "Offline deterministic evaluation uses DeterministicHashEmbeddingProvider "
            f"({embedding_dimensions} dims) and DeterministicOverlapReranker.",
            "Dense offline results reflect deterministic hashed n-gram embeddings, "
            "NOT live Gemini semantic quality.",
            "0/18 cases are human-reviewed; labels verified programmatically against fixtures.",
        ],
        modes=report_modes,
    )


if __name__ == "__main__":
    import sys

    if "--baseline" in sys.argv:
        report = evaluate_baseline_only()
    else:
        report = evaluate_all_modes()
    print(json.dumps(report.model_dump(mode="json"), indent=2))
