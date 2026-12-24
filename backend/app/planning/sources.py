"""Bounded source understanding, relevance selection and conflict detection."""

import re
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.planning.registry import DocumentTypeSpec
from app.planning.schemas import (
    ConflictStatement,
    MissingInfoItem,
    SourceAnalysisSummary,
    SourceConflict,
    SourceReference,
    SourceSectionRef,
    SourceSummary,
)

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "their",
    "this",
    "to",
    "with",
    "should",
    "must",
    "will",
    "can",
    "using",
    "use",
    "document",
    "documents",
    "create",
    "generate",
    "write",
    "draft",
    "make",
}

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+-]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_NUMERIC_PATTERNS: list[tuple[str, re.Pattern[str], dict[str, float]]] = [
    (
        "timeout",
        re.compile(
            r"\b(?:timeout|time\s+out|deadline)\b[^.\n]{0,60}?"
            r"(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?)\b",
            re.I,
        ),
        {
            "ms": 0.001,
            "millisecond": 0.001,
            "milliseconds": 0.001,
            "s": 1,
            "sec": 1,
            "secs": 1,
            "second": 1,
            "seconds": 1,
            "m": 60,
            "min": 60,
            "mins": 60,
            "minute": 60,
            "minutes": 60,
        },
    ),
    (
        "timeout",
        re.compile(
            r"\b(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?)\s+"
            r"(?:timeout|deadline)\b",
            re.I,
        ),
        {
            "ms": 0.001,
            "millisecond": 0.001,
            "milliseconds": 0.001,
            "s": 1,
            "sec": 1,
            "secs": 1,
            "second": 1,
            "seconds": 1,
            "m": 60,
            "min": 60,
            "mins": 60,
            "minute": 60,
            "minutes": 60,
        },
    ),
    (
        "latency",
        re.compile(
            r"\b(?:latency|response\s+time)\b[^.\n]{0,60}?"
            r"(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|seconds?)\b",
            re.I,
        ),
        {
            "ms": 0.001,
            "millisecond": 0.001,
            "milliseconds": 0.001,
            "s": 1,
            "second": 1,
            "seconds": 1,
        },
    ),
    (
        "replicas",
        re.compile(r"\b(\d+)\s+(?:replicas?|instances?|nodes?)\b", re.I),
        {},
    ),
    (
        "replicas",
        re.compile(r"\b(?:replicas?|instances?|nodes?)\s*(?:=|:|of)?\s*(\d+)\b", re.I),
        {},
    ),
    (
        "retention_days",
        re.compile(r"\bretention\b[^.\n]{0,60}?(\d+)\s*(days?|weeks?|months?|years?)\b", re.I),
        {
            "day": 1,
            "days": 1,
            "week": 7,
            "weeks": 7,
            "month": 30,
            "months": 30,
            "year": 365,
            "years": 365,
        },
    ),
    (
        "retention_days",
        re.compile(r"\b(\d+)\s*(days?|weeks?|months?|years?)\s+retention\b", re.I),
        {
            "day": 1,
            "days": 1,
            "week": 7,
            "weeks": 7,
            "month": 30,
            "months": 30,
            "year": 365,
            "years": 365,
        },
    ),
    (
        "rate_limit_per_minute",
        re.compile(
            r"\b(?:rate\s+limit|quota)\b[^.\n]{0,60}?(\d+)\s*(?:requests?|calls?)?\s*(?:/|per)\s*(?:minute|min)\b",
            re.I,
        ),
        {},
    ),
    (
        "max_upload_mb",
        re.compile(
            r"\b(?:max(?:imum)?\s+upload|upload\s+limit)\b[^.\n]{0,60}?(\d+(?:\.\d+)?)\s*(mb|gb)\b",
            re.I,
        ),
        {"mb": 1, "gb": 1024},
    ),
    (
        "port",
        re.compile(r"\bport\b[^.\n]{0,20}?(\d{2,5})\b", re.I),
        {},
    ),
]

_OPPOSITE_STATES: list[tuple[str, re.Pattern[str], re.Pattern[str], str]] = [
    (
        "two_factor_authentication",
        re.compile(
            r"\b(?:two[\s-]?factor\s+authentication|2fa|mfa)\s+(?:is\s+)?(?:required|enabled|mandatory)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:two[\s-]?factor\s+authentication|2fa|mfa)\s+(?:is\s+)?(?:not\s+required|disabled|optional|absent)\b"
            r"|\bno\s+(?:two[\s-]?factor\s+authentication|2fa|mfa)\b",
            re.I,
        ),
        "required",
    ),
    (
        "authentication",
        re.compile(
            r"(?<!two-factor )(?<!two factor )(?<!2fa )(?<!mfa )(?<!multi-factor )"
            r"(?<!multi factor )\bauthentication\s+(?:is\s+)?(?:required|enabled|mandatory)\b",
            re.I,
        ),
        re.compile(
            r"(?<!two-factor )(?<!two factor )(?<!2fa )(?<!mfa )(?<!multi-factor )"
            r"(?<!multi factor )\b(?:no\s+authentication|authentication\s+"
            r"(?:is\s+)?(?:not\s+required|disabled|absent))\b",
            re.I,
        ),
        "required",
    ),
    (
        "service_state_model",
        re.compile(r"\bstateless\b", re.I),
        re.compile(r"\bstateful\b", re.I),
        "stateful",
    ),
]

_TECHNOLOGY_PATTERNS: list[tuple[str, re.Pattern[str], dict[str, str]]] = [
    (
        "primary_database",
        re.compile(
            r"\b(?:uses?|using|built\s+on|backed\s+by|stored\s+in|persistence\s+(?:layer\s+)?uses?)\s+"
            r"(postgresql|postgres|mysql|mariadb|mongodb|sqlite|dynamodb|oracle|sql\s+server)\b",
            re.I,
        ),
        {
            "postgresql": "PostgreSQL",
            "postgres": "PostgreSQL",
            "mysql": "MySQL",
            "mariadb": "MariaDB",
            "mongodb": "MongoDB",
            "sqlite": "SQLite",
            "dynamodb": "DynamoDB",
            "oracle": "Oracle",
            "sql server": "SQL Server",
        },
    ),
    (
        "message_broker",
        re.compile(
            r"\b(?:uses?|using|built\s+on|backed\s+by)\s+(kafka|rabbitmq|sqs|nats|pubsub)\b",
            re.I,
        ),
        {
            "kafka": "Kafka",
            "rabbitmq": "RabbitMQ",
            "sqs": "SQS",
            "nats": "NATS",
            "pubsub": "Pub/Sub",
        },
    ),
    (
        "cache",
        re.compile(r"\b(?:uses?|using|cache\s+(?:layer\s+)?uses?)\s+(redis|memcached)\b", re.I),
        {"redis": "Redis", "memcached": "Memcached"},
    ),
]

_MISSING_CHECKS: dict[str, list[tuple[str, str, str, str, str | None]]] = {
    "product_requirements_document": [
        (
            "objectives",
            "Explicit problem statement and measurable objectives are not evident "
            "in the request or sources.",
            r"\b(?:goal|goals|objective|objectives|purpose|problem|why)\b",
            "Objectives may be weakly defined.",
            "What problem and measurable objectives should the product address?",
        ),
        (
            "success_metrics",
            "Success metrics or acceptance targets are not specified.",
            r"\b(?:metric|metrics|kpi|kpis|success|measure|target|north\s+star)\b",
            "The plan may not define how success will be evaluated.",
            "Which success metrics or acceptance targets should be used?",
        ),
        (
            "scope_boundaries",
            "In-scope and out-of-scope boundaries are not specified.",
            r"\b(?:scope|in\s+scope|out\s+of\s+scope|mvp|phase|release|v1)\b",
            "Scope boundaries may be ambiguous during generation.",
            "What is in scope and out of scope for this release?",
        ),
        (
            "constraints",
            "Timeline, budget, compliance or technical constraints are not specified.",
            r"\b(?:constraint|constraints|deadline|timeline|budget|compliance|regulatory|dependency|dependencies)\b",
            "Constraints may need confirmation before implementation.",
            None,
        ),
    ],
    "software_architecture_document": [
        (
            "components",
            "Major architecture components or services are not identified.",
            r"\b(?:component|components|service|services|module|modules|layer|gateway|worker|frontend|backend|api)\b",
            "Component boundaries may be underspecified.",
            "Which major components or services make up the system?",
        ),
        (
            "data_architecture",
            "Data stores, schemas or retention expectations are not identified.",
            r"\b(?:database|datastore|storage|postgres|postgresql|mysql|redis|mongo|s3|bucket|schema|table|queue|retention)\b",
            "Data architecture details may be incomplete.",
            "What data stores, schemas and retention requirements apply?",
        ),
        (
            "integrations",
            "Interfaces, protocols or external integrations are not identified.",
            r"\b(?:api|rest|graphql|grpc|http|webhook|event|queue|integration|interface|protocol|endpoint)\b",
            "Integration contracts may be incomplete.",
            None,
        ),
        (
            "security_and_nfr",
            "Security or non-functional requirements are not specified.",
            r"\b(?:security|auth|authentication|authorization|encryption|tls|rbac|secret|token|scalab|availability|performance|reliab)\b",
            "Quality attributes may need confirmation.",
            None,
        ),
        (
            "deployment",
            "Runtime deployment environment or topology is not specified.",
            r"\b(?:deploy|deployment|kubernetes|k8s|docker|container|cloud|aws|azure|gcp|environment|infrastructure)\b",
            "Deployment view may rely on assumptions.",
            None,
        ),
    ],
    "technical_design_document": [
        (
            "context",
            "Problem context, requirements or design goals are not clearly stated.",
            r"\b(?:requirement|requirements|goal|goals|problem|use\s+case|context|objective)\b",
            "Design context may be incomplete.",
            "What requirement or problem should this design address?",
        ),
        (
            "data_model",
            "The data model or storage changes are not described.",
            r"\b(?:data|schema|entity|table|model|payload|record|storage|database)\b",
            "Data model section may need assumptions.",
            None,
        ),
        (
            "interfaces",
            "Interfaces, APIs or contracts are not described.",
            r"\b(?:api|interface|endpoint|contract|event|protocol|request|response|message)\b",
            "Interface details may be incomplete.",
            None,
        ),
        (
            "validation",
            "Testing, validation, migration or rollout approach is not described.",
            r"\b(?:test|testing|validation|migration|rollout|monitor|verify)\b",
            "Validation approach may need confirmation.",
            None,
        ),
    ],
    "api_documentation": [
        (
            "endpoints",
            "API endpoints or OpenAPI definitions are not evident in the request or sources.",
            r"\b(?:endpoint|endpoints|path|route|openapi|swagger|get|post|put|patch|delete)\b",
            "Endpoint documentation may be incomplete.",
            "Which API endpoints and operations should be documented?",
        ),
        (
            "authentication",
            "Authentication and authorization requirements are not specified.",
            r"\b(?:auth|authentication|authorization|oauth|jwt|api\s+key|bearer|token|rbac)\b",
            "Authentication details may rely on assumptions.",
            "What authentication and authorization scheme does the API use?",
        ),
        (
            "error_handling",
            "Error response format and error codes are not specified.",
            r"\b(?:error|errors|status\s+code|400|401|403|404|422|429|500|problem\s+details)\b",
            "Error behavior may be incomplete.",
            None,
        ),
        (
            "schemas",
            "Request/response schemas or parameters are not described.",
            r"\b(?:schema|schemas|request|response|payload|field|parameter|object|model)\b",
            "Payload schemas may be incomplete.",
            None,
        ),
    ],
    "database_design_document": [
        (
            "entities",
            "Entities, tables or schema objects are not identified.",
            r"\b(?:table|tables|entity|entities|schema|column|record)\b",
            "Entity model may be incomplete.",
            "Which entities or tables should the database design cover?",
        ),
        (
            "constraints",
            "Keys, constraints or referential rules are not specified.",
            r"\b(?:primary\s+key|foreign\s+key|constraint|constraints|unique|not\s+null|index|references)\b",
            "Schema constraints may rely on assumptions.",
            None,
        ),
        (
            "performance",
            "Indexing, query patterns or performance expectations are not described.",
            r"\b(?:index|indexes|query|performance|throughput|latency|scale)\b",
            "Indexing strategy may need confirmation.",
            None,
        ),
        (
            "migration",
            "Migration, backfill or rollback strategy is not described.",
            r"\b(?:migration|migrations|backfill|rollback|version|cutover)\b",
            "Migration approach may need confirmation.",
            None,
        ),
    ],
    "implementation_plan": [
        (
            "timeline",
            "Milestones, dates or sequencing constraints are not specified.",
            r"\b(?:milestone|milestones|timeline|week|weeks|date|dates|sprint|phase|schedule)\b",
            "Timeline may rely on assumptions.",
            "What milestones or target dates constrain the implementation?",
        ),
        (
            "owners",
            "Owners, teams or resource assignments are not specified.",
            r"\b(?:owner|owners|team|teams|role|roles|assignee|responsible|resource|resources)\b",
            "Ownership may be unclear.",
            None,
        ),
        (
            "risks",
            "Dependencies, risks or blockers are not specified.",
            r"\b(?:dependenc|dependencies|risk|risks|blocker|prerequisite)\b",
            "Risk and dependency coverage may be incomplete.",
            None,
        ),
        (
            "acceptance",
            "Testing or acceptance criteria are not specified.",
            r"\b(?:test|testing|accept|acceptance|definition\s+of\s+done|verification)\b",
            "Acceptance criteria may need confirmation.",
            None,
        ),
    ],
    "test_plan": [
        (
            "scope",
            "Test scope and objectives are not clearly stated.",
            r"\b(?:scope|in\s+scope|out\s+of\s+scope|objective|objectives)\b",
            "Test scope may be unclear.",
            "What features and boundaries should the test plan cover?",
        ),
        (
            "environments",
            "Test environments or configurations are not specified.",
            r"\b(?:environment|environments|staging|development|production|browser|hardware|configuration)\b",
            "Environment details may rely on assumptions.",
            None,
        ),
        (
            "test_cases",
            "Test cases, scenarios or coverage are not described.",
            r"\b(?:test\s+case|test\s+cases|scenario|scenarios|given|when|then|coverage|acceptance)\b",
            "Test cases and coverage may be incomplete.",
            None,
        ),
        (
            "exit_criteria",
            "Entry/exit criteria or defect thresholds are not specified.",
            r"\b(?:exit\s+criteria|entry\s+criteria|pass\s+rate|defect|severity|threshold)\b",
            "Exit criteria may need confirmation.",
            None,
        ),
    ],
    "technical_research_report": [
        (
            "research_questions",
            "Research questions or scope are not explicitly stated.",
            r"\b(?:question|questions|hypothesis|objective|scope)\b",
            "Research scope may be unclear.",
            "What research questions should the report answer?",
        ),
        (
            "methodology",
            "Methodology or evaluation criteria are not described.",
            r"\b(?:method|methodology|criteria|approach|evaluation)\b",
            "Methodology may rely on assumptions.",
            None,
        ),
        (
            "evidence",
            "Findings or supporting evidence are not evident in the request or sources.",
            r"\b(?:finding|findings|result|results|evidence|data)\b",
            "Findings may lack grounding.",
            None,
        ),
        (
            "limitations",
            "Limitations or tradeoffs are not described.",
            r"\b(?:limitation|limitations|risk|risks|tradeoff|tradeoffs|bias|constraint)\b",
            "Limitations may be incomplete.",
            None,
        ),
    ],
    "troubleshooting_guide": [
        (
            "symptoms",
            "Observable symptoms, alerts or failure modes are not identified.",
            r"\b(?:symptom|symptoms|error|errors|alert|alerting|failure|failures|issue|timeout)\b",
            "Symptoms section may be incomplete.",
            "What symptoms, errors or alerts should the troubleshooting guide cover?",
        ),
        (
            "diagnostics",
            "Diagnostic steps, logs or checks are not described.",
            r"\b(?:diagnos|diagnostic|check|checks|log|logs|command|inspect|metric)\b",
            "Diagnostic steps may rely on assumptions.",
            None,
        ),
        (
            "resolution",
            "Root causes and resolutions are not described.",
            r"\b(?:root\s+cause|resolution|fix|recover|restart|rollback|mitigat)\b",
            "Resolution guidance may be incomplete.",
            None,
        ),
        (
            "escalation",
            "Escalation criteria or ownership are not specified.",
            r"\b(?:escalat|owner|on-call|contact|ticket|support)\b",
            "Escalation path may need confirmation.",
            None,
        ),
    ],
    "deployment_runbook": [
        (
            "prerequisites",
            "Access, roles or deployment prerequisites are not specified.",
            r"\b(?:prerequisite|prerequisites|access|credential|role|permission|requirement|requirements)\b",
            "Prerequisites may rely on assumptions.",
            "What access, approvals and prerequisites are required for deployment?",
        ),
        (
            "verification",
            "Verification or smoke-test steps are not described.",
            r"\b(?:verify|verification|smoke|health\s+check|check|checks|test)\b",
            "Verification steps may be incomplete.",
            None,
        ),
        (
            "rollback",
            "Rollback or recovery steps are not described.",
            r"\b(?:rollback|revert|restore|backup|recovery)\b",
            "Rollback procedure may need confirmation.",
            None,
        ),
        (
            "monitoring",
            "Monitoring, alerts or dashboards are not described.",
            r"\b(?:monitor|monitoring|alert|alerts|metric|metrics|dashboard|logs?)\b",
            "Monitoring details may be incomplete.",
            None,
        ),
    ],
}


@dataclass(slots=True)
class BlockSnapshot:
    block_id: UUID
    block_type: str
    content: str
    order_index: int
    heading_path: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SourceSnapshot:
    source_id: UUID
    source_type: str
    display_name: str
    extraction_status: str
    original_filename: str | None = None
    source_url: str | None = None
    blocks: list[BlockSnapshot] = field(default_factory=list)


def _tokens(text: str) -> set[str]:
    return {token for token in _TOKEN_RE.findall(text.lower()) if token not in _STOPWORDS}


def _spec_keywords(spec: DocumentTypeSpec) -> set[str]:
    parts = [spec.display_name, spec.description]
    for section in spec.section_specs():
        parts.append(section.title)
        parts.append(section.description)
    return _tokens(" ".join(parts))


def rank_sources(
    request_text: str,
    spec: DocumentTypeSpec,
    sources: list[SourceSnapshot],
    *,
    limit: int,
) -> tuple[list[SourceSnapshot], list[UUID]]:
    """Pick the most relevant usable-looking sources deterministically."""
    usable = [source for source in sources if source.extraction_status in {"completed", "partial"}]
    excluded_status = [s.source_id for s in sources if s not in usable]
    if len(usable) <= limit:
        return usable, excluded_status
    query = _tokens(request_text) | _spec_keywords(spec)
    scored: list[tuple[int, int, SourceSnapshot]] = []
    for index, source in enumerate(usable):
        haystack = " ".join(
            part
            for part in (
                source.display_name,
                source.original_filename or "",
                source.source_type,
                " ".join(str(value) for value in source.blocks[:1]),
            )
            if part
        )
        score = len(query & _tokens(haystack))
        scored.append((-score, index, source))
    scored.sort(key=lambda item: (item[0], item[1]))
    selected = [item[2] for item in scored[:limit]]
    selected_ids = {source.source_id for source in selected}
    excluded = excluded_status + [
        source.source_id for source in usable if source.source_id not in selected_ids
    ]
    return selected, excluded


def source_references_from_excerpt(source_id: UUID, section: SourceSectionRef) -> SourceReference:
    locator = " > ".join(section.heading_path)[:500] if section.heading_path else None
    return SourceReference(source_id=source_id, block_id=section.block_id, locator=locator)


def analyze_sources(
    request_text: str,
    spec: DocumentTypeSpec,
    sources: list[SourceSnapshot],
    *,
    max_blocks_per_source: int,
    max_block_chars: int,
    max_context_chars: int,
    excluded_source_ids: list[UUID] | None = None,
) -> SourceAnalysisSummary:
    """Select bounded relevant excerpts while preserving source and block IDs."""
    query_tokens = _tokens(request_text) | _spec_keywords(spec)
    chosen_blocks: list[tuple[SourceSnapshot, list[tuple[int, BlockSnapshot]]]] = []
    for source in sources:
        candidates: list[tuple[int, int, BlockSnapshot]] = []
        for index, block in enumerate(sorted(source.blocks, key=lambda b: b.order_index)):
            heading_tokens = _tokens(" ".join(block.heading_path))
            content_tokens = _tokens(block.content)
            score = 2 * len(query_tokens & content_tokens) + len(query_tokens & heading_tokens)
            if block.block_type in {"heading", "section", "title"} and score > 0:
                score += 1
            candidates.append((-score, index, block))
        candidates.sort(key=lambda item: (item[0], item[1]))
        # Keep the strongest matches first so a tight context budget still covers
        # the most relevant evidence for each source.
        top = sorted(
            candidates[: max(0, max_blocks_per_source)], key=lambda item: (item[0], item[1])
        )
        chosen_blocks.append((source, [(item[0], item[2]) for item in top]))

    # Round-robin across sources so limited context still represents multiple sources.
    per_source_refs: dict[UUID, list[SourceSectionRef]] = {
        source.source_id: [] for source, _ in chosen_blocks
    }
    context_chars = 0
    truncated = False
    max_depth = max((len(items) for _, items in chosen_blocks), default=0)
    for depth in range(max_depth):
        pending = [source for source, items in chosen_blocks if depth < len(items)]
        pending_count = len(pending)
        for source, items in chosen_blocks:
            if depth >= len(items):
                continue
            _, block = items[depth]
            content = block.content.strip()
            if not content:
                pending_count = max(0, pending_count - 1)
                continue
            remaining = max_context_chars - context_chars
            if remaining <= 0:
                truncated = True
                pending_count = max(0, pending_count - 1)
                continue
            # Fair-share the remaining context across the sources still waiting
            # at this round-robin depth so every source can be represented.
            allocation = remaining // max(1, pending_count)
            pending_count = max(0, pending_count - 1)
            limit = min(max_block_chars, allocation)
            if limit < 16:
                truncated = True
                continue
            excerpt = content[:limit]
            if len(content) > limit:
                excerpt = excerpt.rstrip() + "…"
                truncated = True
            if len(excerpt) > remaining:
                excerpt = excerpt[: remaining - 1].rstrip() + "…"
                truncated = True
            if not excerpt:
                continue
            context_chars += len(excerpt)
            per_source_refs[source.source_id].append(
                SourceSectionRef(
                    block_id=block.block_id,
                    heading_path=list(block.heading_path),
                    block_type=block.block_type,
                    excerpt=excerpt,
                )
            )

    summaries: list[SourceSummary] = []
    for source in sources:
        summaries.append(
            SourceSummary(
                source_id=source.source_id,
                display_name=source.display_name,
                source_type=source.source_type,
                extraction_status=source.extraction_status,
                original_filename=source.original_filename,
                source_url=source.source_url,
                total_blocks=len(source.blocks),
                relevant_sections=per_source_refs.get(source.source_id, []),
            )
        )

    conflicts = detect_conflicts(chosen_blocks)
    source_types = list(dict.fromkeys(source.source_type for source in sources))
    return SourceAnalysisSummary(
        selected_sources=summaries,
        source_types=source_types,
        conflicts=conflicts,
        context_chars_used=context_chars,
        context_truncated=truncated
        or any(source.blocks and len(source.blocks) > max_blocks_per_source for source in sources),
        excluded_source_ids=excluded_source_ids or [],
    )


def _sentences_with_blocks(
    chosen_blocks: list[tuple[SourceSnapshot, list[tuple[int, BlockSnapshot]]]],
) -> list[tuple[SourceSnapshot, BlockSnapshot, str]]:
    result: list[tuple[SourceSnapshot, BlockSnapshot, str]] = []
    for source, items in chosen_blocks:
        for _, block in items:
            for sentence in _SENTENCE_RE.split(block.content):
                cleaned = " ".join(sentence.split())
                if cleaned:
                    result.append((source, block, cleaned[:600]))
    return result


def _normalized_value(value: str, unit: str, factors: dict[str, float]) -> float:
    base = float(value)
    if not unit:
        return base
    return round(base * factors.get(unit.lower(), 1.0), 6)


def detect_conflicts(
    chosen_blocks: list[tuple[SourceSnapshot, list[tuple[int, BlockSnapshot]]]],
) -> list[SourceConflict]:
    sentences = _sentences_with_blocks(chosen_blocks)
    conflicts: list[SourceConflict] = []

    numeric_groups: dict[str, dict[float, list[tuple[UUID, UUID, str]]]] = {}
    for source, block, sentence in sentences:
        for attribute, pattern, factors in _NUMERIC_PATTERNS:
            for match in pattern.finditer(sentence):
                value = match.group(1)
                unit = match.group(2) if match.lastindex and match.lastindex >= 2 else ""
                normalized = _normalized_value(value, unit, factors)
                numeric_groups.setdefault(attribute, {}).setdefault(normalized, []).append(
                    (source.source_id, block.block_id, sentence)
                )
                break
    for attribute in sorted(numeric_groups):
        values = numeric_groups[attribute]
        if len(values) > 1:
            statements = _conflict_statements(values)
            conflicts.append(
                SourceConflict(
                    conflict_id=f"conflict_numeric_{attribute}",
                    conflict_type="numeric",
                    attribute=attribute,
                    description=(
                        f"Selected sources state different values for "
                        f"{attribute.replace('_', ' ')}: "
                        + ", ".join(_format_numeric_value(attribute, key) for key in sorted(values))
                        + "."
                    ),
                    statements=statements,
                )
            )

    for attribute, positive, negative, description_label in _OPPOSITE_STATES:
        positive_hits: list[tuple[UUID, UUID, str]] = []
        negative_hits: list[tuple[UUID, UUID, str]] = []
        for source, block, sentence in sentences:
            if positive.search(sentence):
                positive_hits.append((source.source_id, block.block_id, sentence))
            if negative.search(sentence):
                negative_hits.append((source.source_id, block.block_id, sentence))
        if positive_hits and negative_hits:
            values = {
                description_label: positive_hits,
                "not_" + description_label: negative_hits,
            }
            conflicts.append(
                SourceConflict(
                    conflict_id=f"conflict_opposite_{attribute}",
                    conflict_type="opposite_state",
                    attribute=attribute,
                    description=(
                        "Selected sources make contradictory statements about "
                        f"{attribute.replace('_', ' ')} ({description_label} vs not "
                        f"{description_label})."
                    ),
                    statements=_conflict_statements(values),
                )
            )

    for attribute, pattern, mapping in _TECHNOLOGY_PATTERNS:
        tech_hits: dict[str, list[tuple[UUID, UUID, str]]] = {}
        for source, block, sentence in sentences:
            for match in pattern.finditer(sentence):
                tech = mapping.get(match.group(1).lower(), match.group(1))
                tech_hits.setdefault(tech, []).append((source.source_id, block.block_id, sentence))
        if len(tech_hits) > 1:
            unique_blocks = {
                (source_id, block_id)
                for hits in tech_hits.values()
                for source_id, block_id, _ in hits
            }
            if len(unique_blocks) > 1:
                conflicts.append(
                    SourceConflict(
                        conflict_id=f"conflict_technology_{attribute}",
                        conflict_type="technology",
                        attribute=attribute,
                        description=(
                            "Selected sources name different "
                            f"{attribute.replace('_', ' ')} choices: "
                            + ", ".join(sorted(tech_hits))
                            + "."
                        ),
                        statements=_conflict_statements(tech_hits),
                    )
                )

    conflicts.sort(key=lambda item: item.conflict_id)
    return conflicts


def _conflict_statements(
    groups: dict[str, list[tuple[UUID, UUID, str]]] | dict[float, list[tuple[UUID, UUID, str]]],
) -> list[ConflictStatement]:
    statements: list[ConflictStatement] = []
    seen: set[tuple[UUID, UUID, str]] = set()
    for hits in groups.values():
        for source_id, block_id, sentence in hits:
            key = (source_id, block_id, sentence)
            if key in seen:
                continue
            seen.add(key)
            statements.append(
                ConflictStatement(source_id=source_id, block_id=block_id, statement=sentence)
            )
    statements.sort(key=lambda item: (str(item.source_id), str(item.block_id), item.statement))
    return statements[:8]


def _format_numeric_value(attribute: str, value: float) -> str:
    if attribute == "timeout" or attribute == "latency":
        return f"{value:g}s"
    if attribute == "retention_days":
        return f"{value:g} days"
    if attribute == "max_upload_mb":
        return f"{value:g} MB"
    if attribute == "rate_limit_per_minute":
        return f"{value:g} requests/min"
    return f"{value:g}"


def detect_document_missing_information(
    spec: DocumentTypeSpec,
    evidence_text: str,
) -> list[MissingInfoItem]:
    checks = _MISSING_CHECKS.get(spec.identifier, [])
    evidence = evidence_text.lower()
    items: list[MissingInfoItem] = []
    for item_id, description, pattern, impact, question in checks:
        if re.search(pattern, evidence, re.I):
            continue
        items.append(
            MissingInfoItem(
                item_id=f"missing_{item_id}",
                description=description,
                category="document_content",
                impact=impact,
                blocking=False,
                clarification_question=question,
            )
        )
    return items


def evidence_text_from_analysis(analysis: SourceAnalysisSummary) -> str:
    parts: list[str] = []
    for source in analysis.selected_sources:
        for section in source.relevant_sections:
            parts.append(section.excerpt)
    return "\n".join(parts)
