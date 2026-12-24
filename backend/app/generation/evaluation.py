"""Offline Phase 4 generation evaluation suite.

The suite runs the deterministic heuristic provider over bounded in-memory
snapshots. It compares the bounded hierarchical extract-then-generate pipeline
against a deliberately simple direct single-pass baseline: raw source lines are
copied into every lexically matching section with no knowledge extraction,
evidence binding, knowledge assignment, preservation metadata or retries.
Every metric is rule-based, repeatable and free of network/LLM-judge calls.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.config import Settings
from app.generation.engine import run_generation
from app.generation.knowledge import EvidenceIndex, source_analysis_conflicts
from app.generation.providers import HeuristicGenerationProvider
from app.generation.schemas import (
    CanonicalDocument,
    ContentBlock,
    DocumentAssumption,
    DocumentMetadata,
    DocumentMissingInfo,
    DocumentSection,
    DocumentValidationSummary,
    GenerationEffectiveOptions,
    GenerationMetadata,
    ParagraphBlock,
    SectionGenerationMetadata,
    SectionValidation,
    TokenUsage,
    UnresolvedItem,
    resolve_allow_explanations,
)
from app.generation.validation import (
    block_text,
    iter_sections,
    section_blocks,
    validate_canonical_document,
    validate_section,
)
from app.planning.engine import build_plan
from app.planning.errors import PlanningError
from app.planning.providers import HeuristicProvider
from app.planning.schemas import DocumentPlanContent, PlanCreateRequest
from app.planning.sources import BlockSnapshot, SourceSnapshot


def _uuid(value: int) -> UUID:
    return UUID(int=value)


def _block(
    block_id: int,
    content: str,
    *,
    order_index: int,
    block_type: str = "paragraph",
    heading_path: list[str] | None = None,
) -> BlockSnapshot:
    return BlockSnapshot(
        block_id=_uuid(block_id),
        block_type=block_type,
        content=content,
        order_index=order_index,
        heading_path=list(heading_path or []),
        metadata={},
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
class ChecklistItem:
    """Expected-answer checklist entry: one of ``any_terms`` should appear."""

    label: str
    any_terms: tuple[str, ...]


@dataclass(frozen=True)
class EvaluationScenario:
    scenario_id: str
    description: str
    request_text: str
    sources: tuple[SourceSnapshot, ...] = ()
    request_fields: dict[str, Any] = field(default_factory=dict)
    selection_mode: str = "none"
    allow_explanations: bool | None = None
    checklist: tuple[ChecklistItem, ...] = ()
    checklist_human_reviewed: bool = False
    checklist_review_note: str = ""
    expect_conflicts: bool = False
    expect_evidence_refs: bool = False


def _scenarios() -> list[EvaluationScenario]:
    return [
        EvaluationScenario(
            scenario_id="prd_prompt_only",
            description="PRD generated from a natural-language request without sources.",
            request_text=("Create a PRD for a mobile expense tracking app for small businesses."),
            selection_mode="none",
            checklist=(
                ChecklistItem("audience or configuration", ("audience", "target audience")),
                ChecklistItem("expense app subject", ("expense", "expense tracking")),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated deterministic smoke checklist.",
        ),
        EvaluationScenario(
            scenario_id="architecture_single_pdf",
            description="Architecture document from one technical PDF source.",
            request_text=(
                "Create a software architecture document from the attached technical PDF."
            ),
            sources=(
                _source(
                    101,
                    "Architecture Technical PDF",
                    "pdf",
                    [
                        _block(
                            1011,
                            "The platform uses FastAPI services behind Nginx. "
                            "PostgreSQL stores tenant records and Redis caches sessions.",
                            order_index=0,
                            heading_path=["Architecture"],
                        ),
                        _block(
                            1012,
                            "REST APIs require JWT authentication and enforce 200 ms p95 latency. "
                            "Integration tests cover failover behavior.",
                            order_index=1,
                            heading_path=["Architecture", "Contracts"],
                        ),
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("API framework", ("FastAPI",)),
                ChecklistItem("database", ("PostgreSQL",)),
                ChecklistItem("cache", ("Redis",)),
                ChecklistItem("security", ("JWT",)),
                ChecklistItem("latency budget", ("200 ms", "200ms")),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from source fixture text.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="technical_design_multiple_pdfs",
            description="Technical design synthesized from two PDF sources.",
            request_text=("Create a technical design document from these attached PDFs."),
            sources=(
                _source(
                    201,
                    "Payments Design PDF",
                    "pdf",
                    [
                        _block(
                            2011,
                            "The payments service validates invoices before "
                            "writing ledger entries.",
                            order_index=0,
                            heading_path=["Payments"],
                        ),
                        _block(
                            2012,
                            "A worker pool processes settlement jobs with idempotency keys.",
                            order_index=1,
                            heading_path=["Settlement"],
                        ),
                    ],
                ),
                _source(
                    202,
                    "Settlement Operations PDF",
                    "pdf",
                    [
                        _block(
                            2021,
                            "Kafka topics transport settlement events to the ledger service. "
                            "Retries use exponential backoff up to five attempts.",
                            order_index=0,
                            heading_path=["Events"],
                        ),
                        _block(
                            2022,
                            "Audit records are retained for seven years in object storage.",
                            order_index=1,
                            heading_path=["Operations"],
                        ),
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("invoice validation", ("validates invoices",)),
                ChecklistItem("settlement worker", ("settlement jobs",)),
                ChecklistItem("event transport", ("Kafka",)),
                ChecklistItem("retry policy", ("exponential backoff",)),
                ChecklistItem("retention", ("seven years",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from two source fixtures.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="api_docs_openapi",
            description="API documentation from an OpenAPI-style YAML specification.",
            request_text=("Create API documentation from the attached OpenAPI specification."),
            sources=(
                _source(
                    301,
                    "Payments OpenAPI Specification",
                    "yaml",
                    [
                        _block(
                            3011,
                            "GET /invoices lists invoices. POST /invoices creates an invoice. "
                            "Responses include id, amount, currency and status fields.",
                            order_index=0,
                            heading_path=["Paths"],
                        ),
                        _block(
                            3012,
                            "All endpoints require bearer API keys. Validation errors return "
                            "401 and 422 status codes with problem details.",
                            order_index=1,
                            heading_path=["Security", "Errors"],
                        ),
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("list endpoint", ("GET /invoices",)),
                ChecklistItem("create endpoint", ("POST /invoices",)),
                ChecklistItem("invoice fields", ("currency", "amount")),
                ChecklistItem("auth", ("bearer API keys", "API keys")),
                ChecklistItem("error codes", ("422", "401")),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from OpenAPI-like fixture.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="database_design_sql",
            description="Database design from a SQL schema source.",
            request_text=("Create a database design document from the attached SQL schema."),
            sources=(
                _source(
                    401,
                    "Billing Schema SQL",
                    "sql",
                    [
                        _block(
                            4011,
                            "CREATE TABLE invoices (id UUID PRIMARY KEY, "
                            "customer_id UUID NOT NULL, amount NUMERIC NOT NULL, "
                            "status TEXT NOT NULL).",
                            order_index=0,
                            block_type="code",
                            heading_path=["DDL"],
                        ),
                        _block(
                            4012,
                            "CREATE TABLE payments (id UUID PRIMARY KEY, "
                            "invoice_id UUID REFERENCES invoices(id), "
                            "paid_at TIMESTAMP). Indexes cover invoice_id and paid_at columns.",
                            order_index=1,
                            block_type="code",
                            heading_path=["DDL"],
                        ),
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("invoice table", ("invoices",)),
                ChecklistItem("payment table", ("payments",)),
                ChecklistItem("key column", ("invoice_id",)),
                ChecklistItem("amount column", ("amount",)),
                ChecklistItem("paid timestamp", ("paid_at",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from SQL fixture.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="technical_guide_youtube_transcript",
            description="Technical guide from a YouTube transcript source.",
            request_text=("Create a troubleshooting guide from the attached YouTube transcript."),
            sources=(
                _source(
                    501,
                    "Docker Troubleshooting YouTube Transcript",
                    "youtube",
                    [
                        _block(
                            5011,
                            "Welcome back. If the container exits immediately, inspect docker logs "
                            "and verify the environment file is mounted.",
                            order_index=0,
                            heading_path=["Opening"],
                        ),
                        _block(
                            5012,
                            "When Redis connection refused appears, check the service "
                            "name and port 56379 in the compose configuration.",
                            order_index=1,
                            heading_path=["Redis"],
                        ),
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("container logs", ("docker logs",)),
                ChecklistItem("environment file", ("environment file", "env file")),
                ChecklistItem("redis failure", ("Redis",)),
                ChecklistItem("port", ("56379",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from transcript fixture.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="multi_source_synthesis",
            description="Synthesis from three sources covering distinct concerns.",
            request_text=("Combine these sources into a technical design document."),
            sources=(
                _source(
                    601,
                    "Gateway Notes",
                    "markdown",
                    [
                        _block(
                            6011,
                            "The gateway service terminates TLS and routes requests "
                            "by tenant header.",
                            order_index=0,
                            heading_path=["Gateway"],
                        )
                    ],
                ),
                _source(
                    602,
                    "Storage Notes",
                    "markdown",
                    [
                        _block(
                            6021,
                            "PostgreSQL stores invoices with row level security. "
                            "Backups run nightly to object storage.",
                            order_index=0,
                            heading_path=["Storage"],
                        )
                    ],
                ),
                _source(
                    603,
                    "Observability Notes",
                    "text",
                    [
                        _block(
                            6031,
                            "OpenTelemetry traces export to the collector. Alerts fire "
                            "when error rate exceeds 2 percent.",
                            order_index=0,
                            heading_path=["Observability"],
                        )
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("gateway routing", ("gateway", "routes requests")),
                ChecklistItem("storage", ("PostgreSQL",)),
                ChecklistItem("backup", ("Backups", "nightly")),
                ChecklistItem("tracing", ("OpenTelemetry",)),
                ChecklistItem("alert threshold", ("2 percent",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from three source fixtures.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="contradictory_sources",
            description="Contradictory sources preserve both claims and conflict records.",
            request_text=("Combine the attached sources into a technical design document."),
            sources=(
                _source(
                    701,
                    "Service Notes A",
                    "pdf",
                    [
                        _block(
                            7011,
                            "Service timeout is 5 seconds. The service uses PostgreSQL.",
                            order_index=0,
                            heading_path=["Notes"],
                        )
                    ],
                ),
                _source(
                    702,
                    "Service Notes B",
                    "pdf",
                    [
                        _block(
                            7021,
                            "Service timeout is 30 seconds. The service uses MySQL.",
                            order_index=1,
                            heading_path=["Notes"],
                        )
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("first timeout", ("5 seconds",)),
                ChecklistItem("second timeout", ("30 seconds",)),
                ChecklistItem("first database", ("PostgreSQL",)),
                ChecklistItem("second database", ("MySQL",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from contradictory fixture.",
            expect_conflicts=True,
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="missing_technical_requirements",
            description=(
                "Sparse source leaves required technical details unresolved instead of fabricated."
            ),
            request_text=("Create a technical design document from the attached notes."),
            sources=(
                _source(
                    801,
                    "Sparse Requirements Notes",
                    "text",
                    [
                        _block(
                            8011,
                            "User login is supported for workspace members.",
                            order_index=0,
                            heading_path=["Login"],
                        )
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={"citation_required": True},
            checklist=(
                ChecklistItem("known requirement", ("login",)),
                ChecklistItem(
                    "unresolved marker",
                    ("not clearly stated", "missing", "not described"),
                ),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated sparse-source checklist.",
            expect_evidence_refs=True,
        ),
        EvaluationScenario(
            scenario_id="comprehensive_architecture_evidence_refs",
            description=(
                "Comprehensive architecture from four sources with required evidence refs."
            ),
            request_text=(
                "Create a comprehensive software architecture document from these sources."
            ),
            sources=(
                _source(
                    901,
                    "Platform Architecture",
                    "pdf",
                    [
                        _block(
                            9011,
                            "The platform runs FastAPI gateway and billing services in Docker.",
                            order_index=0,
                            heading_path=["Services"],
                        )
                    ],
                ),
                _source(
                    902,
                    "Data Platform",
                    "pdf",
                    [
                        _block(
                            9021,
                            "PostgreSQL stores billing records. Redis caches sessions "
                            "with 30 minute expiry.",
                            order_index=0,
                            heading_path=["Data"],
                        )
                    ],
                ),
                _source(
                    903,
                    "API Security",
                    "markdown",
                    [
                        _block(
                            9031,
                            "REST endpoints require OAuth tokens. TLS encrypts service traffic.",
                            order_index=0,
                            heading_path=["Security"],
                        )
                    ],
                ),
                _source(
                    904,
                    "Test Strategy",
                    "markdown",
                    [
                        _block(
                            9041,
                            "Integration tests run in Kubernetes staging before "
                            "production rollout.",
                            order_index=0,
                            heading_path=["Testing"],
                        )
                    ],
                ),
            ),
            selection_mode="explicit",
            request_fields={
                "citation_required": True,
                "detail_level": "detailed",
                "audience": "Engineering leadership",
            },
            checklist=(
                ChecklistItem("services", ("FastAPI",)),
                ChecklistItem("container runtime", ("Docker",)),
                ChecklistItem("data store", ("PostgreSQL",)),
                ChecklistItem("cache expiry", ("30 minute",)),
                ChecklistItem("auth", ("OAuth",)),
                ChecklistItem("transport security", ("TLS",)),
                ChecklistItem("test environment", ("Kubernetes",)),
            ),
            checklist_human_reviewed=False,
            checklist_review_note="Curated from four-source architecture fixture.",
            expect_conflicts=False,
            expect_evidence_refs=True,
        ),
    ]


def _evaluation_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        postgres_user="eval",
        postgres_password="eval",
        generation_provider="heuristic",
    )


class ChecklistMatch(BaseModel):
    label: str
    matched: bool
    matched_term: str | None = None


class RunMetrics(BaseModel):
    required_section_coverage: float = 0.0
    factual_support_rate: float = 0.0
    citation_correctness: float = 0.0
    unsupported_claim_rate: float = 0.0
    source_coverage: float = 0.0
    duplicate_content_rate: float = 0.0
    structural_valid: bool = False
    schema_valid: bool = False
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    checklist_coverage: float = 0.0
    checklist_passed: int = 0
    checklist_total: int = 0


class ScenarioResult(BaseModel):
    scenario_id: str
    description: str
    passed: bool
    details: list[str] = Field(default_factory=list)
    bounded: RunMetrics
    baseline: RunMetrics
    bounded_checklist: list[ChecklistMatch] = Field(default_factory=list)
    baseline_checklist: list[ChecklistMatch] = Field(default_factory=list)
    checklist_human_reviewed: bool = False
    checklist_review_note: str = ""


class AggregateMetrics(BaseModel):
    scenarios_total: int = 0
    scenarios_passed: int = 0
    required_section_coverage: float = 0.0
    factual_support_rate: float = 0.0
    citation_correctness: float = 0.0
    unsupported_claim_rate: float = 0.0
    source_coverage: float = 0.0
    duplicate_content_rate: float = 0.0
    structural_validity: float = 0.0
    schema_validity: float = 0.0
    checklist_coverage: float = 0.0
    failures_total: int = 0
    input_tokens_total: int = 0
    output_tokens_total: int = 0
    total_tokens_total: int = 0
    estimated_cost_usd_total: float = 0.0
    average_latency_ms: float = 0.0


class EvaluationMetrics(BaseModel):
    scenarios_total: int
    scenarios_passed: int
    all_passed: bool
    bounded: AggregateMetrics
    baseline: AggregateMetrics
    checklist_scenarios_total: int
    checklist_scenarios_human_reviewed: int


class EvaluationReport(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metrics: EvaluationMetrics
    scenarios: list[ScenarioResult]
    limitations: list[str] = Field(default_factory=list)


def _text_checklist(
    document: CanonicalDocument, checklist: tuple[ChecklistItem, ...]
) -> tuple[list[ChecklistMatch], float]:
    text = " ".join(
        block_text(block)
        for section in iter_sections(document.sections)
        for block in section_blocks(section)
    )
    normalized = re.sub(r"\s+", " ", text).casefold()
    matches: list[ChecklistMatch] = []
    for item in checklist:
        matched_term = next(
            (term for term in item.any_terms if re.sub(r"\s+", " ", term).casefold() in normalized),
            None,
        )
        matches.append(
            ChecklistMatch(
                label=item.label,
                matched=matched_term is not None,
                matched_term=matched_term,
            )
        )
    passed = sum(1 for match in matches if match.matched)
    coverage = passed / len(matches) if matches else 1.0
    return matches, coverage


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def _baseline_block_id(section_id: str, order: int, text: str) -> str:
    import hashlib

    digest = hashlib.sha256(f"baseline|{section_id}|{order}|{text}".encode()).hexdigest()[:16]
    return f"blk_{digest}"


def _tokenize(text: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", text.casefold()) if len(token) > 2}


def _raw_source_lines(sources: list[SourceSnapshot]) -> list[str]:
    lines: list[str] = []
    for source in sources:
        for block in sorted(source.blocks, key=lambda item: item.order_index):
            for part in re.split(r"(?<=[.!?])\s+|\n+", block.content.strip()):
                cleaned = part.strip()
                if cleaned:
                    lines.append(cleaned)
    return lines


def _direct_baseline(
    *,
    plan: DocumentPlanContent,
    sources: list[SourceSnapshot],
    options: GenerationEffectiveOptions,
    settings: Settings,
    plan_id: UUID,
    project_id: UUID,
) -> tuple[CanonicalDocument, DocumentValidationSummary, TokenUsage, float]:
    """Direct single-pass baseline: raw line copy into each matching section."""
    started = perf_counter()
    index = EvidenceIndex.from_sources(sources)
    lines = _raw_source_lines(sources)
    source_ids = [source.source_id for source in sources if source.blocks]
    user_facts = [
        fact.statement.strip()
        for fact in plan.information_provenance.user_supplied
        if fact.statement.strip()
    ]
    previous_block_texts: set[str] = set()
    sections: list[DocumentSection] = []
    input_chars = len(plan.title) + len(plan.executive_summary)
    output_chars = 0
    for order, plan_section in enumerate(plan.sections):
        query_tokens = _tokenize(
            " ".join(
                [
                    plan_section.title,
                    plan_section.description,
                    " ".join(plan_section.required_content),
                ]
            )
        )
        matched = [line for line in lines if query_tokens & _tokenize(line)][:4]
        if not matched:
            matched = lines[:2]
        if not matched and user_facts:
            matched = user_facts[:1]
        if not matched:
            matched = [f"{plan_section.title}: {plan_section.description}"]
        blocks: list[ContentBlock] = []
        for block_order, text in enumerate(matched[:6]):
            trimmed = text[:1500]
            provenance = "source_excerpt" if lines and text in lines else "user_input"
            blocks.append(
                ParagraphBlock(
                    block_id=_baseline_block_id(plan_section.section_id, block_order, trimmed),
                    order=block_order,
                    provenance_kind=provenance,  # type: ignore[arg-type]
                    evidence_refs=[],
                    citation_ids=[],
                    metadata={"baseline": "direct_single_pass"},
                    text=trimmed,
                )
            )
            input_chars += len(trimmed)
            output_chars += len(trimmed)
        section_metadata = SectionGenerationMetadata(
            provider="direct_baseline",
            model="single-pass-v1",
            attempts=1,
            duration_ms=0,
            usage=TokenUsage(
                input_tokens=_estimate_tokens(" " * input_chars),
                output_tokens=_estimate_tokens(" " * output_chars),
                total_tokens=0,
                estimated=True,
                cost_usd=0.0,
                calls=1,
            ),
            retried=False,
            explanation_allowed=options.allow_explanations,
        )
        section = DocumentSection(
            section_id=plan_section.section_id,
            title=plan_section.title,
            section_type="baseline_content",
            order=order,
            required=plan_section.required,
            status="generated",
            blocks=blocks,
            subsections=[],
            evidence_refs=[],
            citation_ids=[],
            validation=SectionValidation(valid=True),
            metadata=section_metadata,
        )
        validation = validate_section(
            section,
            plan_section=plan_section,
            options=options,
            index=index,
            previous_block_texts=previous_block_texts,
            has_sources=bool(source_ids),
        )
        sections.append(
            section.model_copy(update={"status": "generated", "validation": validation})
        )
        previous_block_texts.update(block_text(block).strip().casefold() for block in blocks)
    elapsed_ms = round((perf_counter() - started) * 1000, 3)
    input_tokens = _estimate_tokens(" " * input_chars)
    output_tokens = _estimate_tokens(" " * output_chars)
    usage = TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        estimated=True,
        cost_usd=0.0,
        calls=len(sections),
    )
    metadata = DocumentMetadata(
        document_id=None,
        generation_id=None,
        plan_id=plan_id,
        project_id=project_id,
        version=None,
        schema_version="1.0",
        document_type=plan.document_type,
        task_type=plan.task_type,
        title=plan.title,
        audience=options.audience,
        detail_level=options.detail_level,
        tone=options.tone,
        language=options.language,
        output_format=options.output_format,
        citation_required=options.citation_required,
        source_grounding_required=options.source_grounding_required,
        allow_explanations=options.allow_explanations,
        source_ids=source_ids,
        generated_at=datetime.now(UTC),
    )
    generation_metadata = GenerationMetadata(
        provider="direct_baseline",
        model="single-pass-v1",
        duration_ms=max(0, int(elapsed_ms)),
        usage=usage,
        provider_calls=len(sections),
        batch_count=1,
        knowledge_item_count=len(lines),
        knowledge_conflict_count=0,
        section_count=len(sections),
        failed_section_ids=[],
        retried_sections=[],
        options=options,
        stage_timings_ms={"direct_single_pass": max(0, int(elapsed_ms))},
    )
    assumptions = [
        DocumentAssumption(
            statement=assumption.statement,
            rationale=assumption.rationale,
            origin=assumption.origin,
        )
        for assumption in plan.assumptions[:100]
    ]
    missing = [
        DocumentMissingInfo(
            item_id=item.item_id,
            description=item.description,
            category=item.category,
            impact=item.impact,
            blocking=item.blocking,
            clarification_question=item.clarification_question,
            related_section_ids=list(item.related_section_ids)[:20],
            source_references=[reference.model_copy() for reference in item.source_references[:20]],
        )
        for item in plan.missing_information[:100]
    ]
    unresolved = [
        UnresolvedItem(
            item_id=item.item_id,
            description=item.description[:1000] or "Missing information",
            reason="missing_information",
            section_id=(item.related_section_ids[0] if item.related_section_ids else None),
            related_item_ids=[],
            evidence_refs=[],
        )
        for item in plan.missing_information[:500]
    ]
    placeholder = CanonicalDocument(
        schema_version="1.0",
        metadata=metadata,
        document_type=plan.document_type,
        title=plan.title,
        executive_summary=plan.executive_summary[:4000],
        sections=sections,
        citations=[],
        assumptions=assumptions,
        missing_information=missing,
        unresolved_items=unresolved,
        conflicts=source_analysis_conflicts(plan)[:200],
        validation=DocumentValidationSummary(valid=True),
        generation_metadata=generation_metadata,
    )
    document_validation = validate_canonical_document(
        placeholder,
        plan=plan,
        options=options,
        index=index,
        failed_section_ids=[],
        selected_source_ids=source_ids,
    )
    document = placeholder.model_copy(update={"validation": document_validation})
    return document, document_validation, usage, max(0.001, elapsed_ms)


def _metrics_from_validation(
    validation: DocumentValidationSummary,
    *,
    usage: TokenUsage,
    latency_ms: float,
    failures: int,
    checklist: list[ChecklistMatch],
    checklist_coverage: float,
) -> RunMetrics:
    return RunMetrics(
        required_section_coverage=validation.required_section_coverage,
        factual_support_rate=validation.factual_support_rate,
        citation_correctness=validation.citation_correctness,
        unsupported_claim_rate=validation.unsupported_claim_rate,
        source_coverage=validation.source_coverage,
        duplicate_content_rate=validation.duplicate_content_rate,
        structural_valid=validation.structural_valid,
        schema_valid=validation.schema_valid,
        failures=failures,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        total_tokens=usage.total_tokens,
        estimated_cost_usd=float(usage.cost_usd or 0.0),
        latency_ms=round(latency_ms, 3),
        checklist_coverage=round(checklist_coverage, 6),
        checklist_passed=sum(1 for match in checklist if match.matched),
        checklist_total=len(checklist),
    )


def _failed_metrics(latency_ms: float = 0.0) -> RunMetrics:
    return RunMetrics(failures=1, latency_ms=round(latency_ms, 3))


async def _evaluate_scenario(scenario: EvaluationScenario, settings: Settings) -> ScenarioResult:
    details: list[str] = []
    plan_id = _uuid(500_000 + len(scenario.scenario_id))
    project_id = _uuid(600_000 + len(scenario.scenario_id))
    source_ids = [source.source_id for source in scenario.sources]
    request_fields = dict(scenario.request_fields)
    if source_ids:
        request_fields["source_ids"] = source_ids
    try:
        request = PlanCreateRequest(request_text=scenario.request_text, **request_fields)
        plan_result = await build_plan(
            request,
            provider=HeuristicProvider(),
            source_snapshots=list(scenario.sources),
            selection_mode="explicit" if source_ids else "none",
        )
        plan = plan_result.content
    except PlanningError as exc:
        details.append(f"Planning failed with {exc.code}: {exc.message}")
        return ScenarioResult(
            scenario_id=scenario.scenario_id,
            description=scenario.description,
            passed=False,
            details=details,
            bounded=_failed_metrics(),
            baseline=_failed_metrics(),
            checklist_human_reviewed=scenario.checklist_human_reviewed,
            checklist_review_note=scenario.checklist_review_note,
        )

    allow_explanations = resolve_allow_explanations(scenario.allow_explanations, plan)
    options = GenerationEffectiveOptions.from_plan(plan, allow_explanations=allow_explanations)
    provider = HeuristicGenerationProvider()
    bounded_started = perf_counter()
    bounded_outcome = await run_generation(
        plan_id=plan_id,
        project_id=project_id,
        plan=plan,
        sources=list(scenario.sources),
        settings=settings,
        provider=provider,
        allow_explanations=allow_explanations,
    )
    bounded_latency = (perf_counter() - bounded_started) * 1000
    if bounded_outcome.document is None or bounded_outcome.report.validation is None:
        details.append(
            f"Bounded pipeline failed with {bounded_outcome.error_code}: "
            f"{bounded_outcome.error_message}"
        )
        bounded_metrics = _failed_metrics(bounded_latency)
        bounded_checklist: list[ChecklistMatch] = [
            ChecklistMatch(label=item.label, matched=False) for item in scenario.checklist
        ]
    else:
        bounded_document = bounded_outcome.document
        bounded_validation = bounded_outcome.report.validation
        bounded_checklist, bounded_checklist_coverage = _text_checklist(
            bounded_document, scenario.checklist
        )
        bounded_failures = len(bounded_outcome.errors)
        bounded_metrics = _metrics_from_validation(
            bounded_validation,
            usage=bounded_outcome.usage,
            latency_ms=bounded_latency,
            failures=bounded_failures,
            checklist=bounded_checklist,
            checklist_coverage=bounded_checklist_coverage,
        )
        if bounded_outcome.status != "completed":
            details.append(f"Bounded status was {bounded_outcome.status!r}.")
        if not bounded_validation.valid:
            details.append(
                "Bounded validation failed: "
                + ", ".join(sorted({issue.code for issue in bounded_validation.errors}))
            )
        if scenario.expect_conflicts:
            if not bounded_document.conflicts:
                details.append("Expected preserved conflict records.")
        if scenario.expect_evidence_refs:
            has_refs = any(
                block.evidence_refs
                for section in iter_sections(bounded_document.sections)
                for block in section_blocks(section)
            )
            if not has_refs:
                details.append("Expected block evidence references.")
        missing_checklist = [item.label for item in bounded_checklist if not item.matched]
        if missing_checklist:
            details.append("Bounded checklist misses: " + ", ".join(missing_checklist))

    baseline_document, baseline_validation, baseline_usage, baseline_latency = _direct_baseline(
        plan=plan,
        sources=list(scenario.sources),
        options=options,
        settings=settings,
        plan_id=plan_id,
        project_id=project_id,
    )
    baseline_checklist, baseline_checklist_coverage = _text_checklist(
        baseline_document, scenario.checklist
    )
    baseline_metrics = _metrics_from_validation(
        baseline_validation,
        usage=baseline_usage,
        latency_ms=baseline_latency,
        failures=len(baseline_validation.errors),
        checklist=baseline_checklist,
        checklist_coverage=baseline_checklist_coverage,
    )

    bounded_ok = (
        bounded_outcome.status == "completed"
        and bounded_outcome.document is not None
        and bounded_outcome.report.validation is not None
        and bounded_outcome.report.validation.valid
        and all(match.matched for match in bounded_checklist)
        and (not scenario.expect_conflicts or bool(bounded_outcome.document.conflicts))
    )
    passed = bool(bounded_ok) and not details
    return ScenarioResult(
        scenario_id=scenario.scenario_id,
        description=scenario.description,
        passed=passed,
        details=details,
        bounded=bounded_metrics,
        baseline=baseline_metrics,
        bounded_checklist=bounded_checklist,
        baseline_checklist=baseline_checklist,
        checklist_human_reviewed=scenario.checklist_human_reviewed,
        checklist_review_note=scenario.checklist_review_note,
    )


def _average(values: list[float]) -> float:
    return round(sum(values) / len(values), 6) if values else 0.0


def _aggregate(
    results: list[ScenarioResult],
    *,
    side: str,
    passed_count: int,
) -> AggregateMetrics:
    runs = [getattr(result, side) for result in results]
    return AggregateMetrics(
        scenarios_total=len(results),
        scenarios_passed=passed_count,
        required_section_coverage=_average([run.required_section_coverage for run in runs]),
        factual_support_rate=_average([run.factual_support_rate for run in runs]),
        citation_correctness=_average([run.citation_correctness for run in runs]),
        unsupported_claim_rate=_average([run.unsupported_claim_rate for run in runs]),
        source_coverage=_average([run.source_coverage for run in runs]),
        duplicate_content_rate=_average([run.duplicate_content_rate for run in runs]),
        structural_validity=_average([1.0 if run.structural_valid else 0.0 for run in runs]),
        schema_validity=_average([1.0 if run.schema_valid else 0.0 for run in runs]),
        checklist_coverage=_average([run.checklist_coverage for run in runs]),
        failures_total=sum(run.failures for run in runs),
        input_tokens_total=sum(run.input_tokens for run in runs),
        output_tokens_total=sum(run.output_tokens for run in runs),
        total_tokens_total=sum(run.total_tokens for run in runs),
        estimated_cost_usd_total=round(sum(run.estimated_cost_usd for run in runs), 8),
        average_latency_ms=_average([run.latency_ms for run in runs]),
    )


async def run_evaluation() -> EvaluationReport:
    scenario_specs = _scenarios()
    settings = _evaluation_settings()
    results: list[ScenarioResult] = []
    for scenario in scenario_specs:
        results.append(await _evaluate_scenario(scenario, settings))
    passed_count = sum(1 for result in results if result.passed)
    checklist_scenarios = [scenario for scenario in scenario_specs if scenario.checklist]
    metrics = EvaluationMetrics(
        scenarios_total=len(results),
        scenarios_passed=passed_count,
        all_passed=passed_count == len(results),
        bounded=_aggregate(results, side="bounded", passed_count=passed_count),
        baseline=_aggregate(results, side="baseline", passed_count=0),
        checklist_scenarios_total=len(checklist_scenarios),
        checklist_scenarios_human_reviewed=sum(
            1 for scenario in checklist_scenarios if scenario.checklist_human_reviewed
        ),
    )
    limitations = [
        (
            "Offline evaluation uses only the deterministic heuristic provider and "
            "in-memory fixtures; no live Gemini/Groq generation call was exercised."
        ),
        (
            "The direct baseline is a deterministic raw-line copy without evidence "
            "binding, extraction or validation retries, not an LLM baseline."
        ),
        (
            "Checklists are curated from fixture facts for representative scenarios; "
            "independent human review/sign-off has not been recorded."
        ),
        (
            "Latency is wall-clock time on the local machine and therefore varies "
            "between runs; token counts for the heuristic provider are estimates."
        ),
    ]
    return EvaluationReport(
        metrics=metrics,
        scenarios=results,
        limitations=limitations,
    )


def main() -> None:
    report = asyncio.run(run_evaluation())
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    if not report.metrics.all_passed:
        raise SystemExit(1)


__all__ = [
    "AggregateMetrics",
    "ChecklistItem",
    "ChecklistMatch",
    "EvaluationMetrics",
    "EvaluationReport",
    "EvaluationScenario",
    "RunMetrics",
    "ScenarioResult",
    "main",
    "run_evaluation",
]


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
