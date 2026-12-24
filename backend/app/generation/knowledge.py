"""Bounded lexical knowledge extraction, deduplication and evidence indexing."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.generation.schemas import (
    Citation,
    ClaimType,
    EvidenceReference,
    GenerationIssue,
    GenerationValidationIssue,
    KnowledgeConflict,
    KnowledgeConflictStatement,
    KnowledgeItem,
    KnowledgeItemType,
    ProviderKnowledgeBatchDraft,
    ProviderKnowledgeItemDraft,
)
from app.planning.schemas import DocumentPlanContent, SourceConflict
from app.planning.sources import (
    BlockSnapshot,
    SourceSnapshot,
    _tokens,
    detect_conflicts,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WHITESPACE_RE = re.compile(r"\s+")
_TRIM_PUNCTUATION = " .,;:!?"

_CODE_BLOCK_TYPES = {"code", "code_block", "sql"}
_FORMULA_RE = re.compile(
    r"\b(?:formula|equation)\b|^\s*[A-Za-z][A-Za-z0-9_]*\s*=\s*[^=\n]{1,120}$", re.I
)
_API_RE = re.compile(
    r"\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+/[A-Za-z0-9_{}./:-]*"
    r"|\b(?:endpoint|endpoints|api\s+route|openapi|rest\s+api)\b",
    re.I,
)
_DATABASE_RE = re.compile(
    r"\b(?:create\s+table|alter\s+table|primary\s+key|foreign\s+key|"
    r"database\s+table|table\s+[a-z_][a-z0-9_]*|schema|column|columns)\b",
    re.I,
)
_REQUIREMENT_RE = re.compile(
    r"\b(?:must|shall|should|required|requirement|requirements|needs?\s+to|"
    r"has\s+to|mandatory|acceptance\s+criteria)\b",
    re.I,
)
_CONSTRAINT_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s*(?:ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?|"
    r"hours?|days?|weeks?|months?|years?|mb|gb|kb|%|replicas?|instances?|nodes?)\b|"
    r"limit|maximum|minimum|at\s+least|at\s+most|no\s+more\s+than|timeout|retention|"
    r"rate\s+limit|quota|cap(?:ped)?\s+at|port\s+\d+|expires?|constraint|unique|"
    r"not\s+null|one\s+request\s+per)\b",
    re.I,
)
_RISK_RE = re.compile(
    r"\b(?:risk|risks|threat|failure|failures|downtime|vulnerab\w*|bottleneck|"
    r"single\s+point\s+of\s+failure|mitigat\w*|concern|limitation|limitations)\b",
    re.I,
)
_DECISION_RE = re.compile(
    r"\b(?:decided|decision|chosen|selected|will\s+use|adopt(?:ed|s)?|"
    r"we\s+choose|instead\s+of|approved\s+choice)\b",
    re.I,
)
_ASSUMPTION_RE = re.compile(r"\b(?:assum(?:e|es|ed|ption|ptions)|presumably|hypothetical)\b", re.I)
_EXAMPLE_RE = re.compile(r"\b(?:for\s+example|e\.g\.|such\s+as|example)\b", re.I)
_DEFINITION_RE = re.compile(
    r"\b(?:is\s+defined\s+as|refers?\s+to|means|definition\s+of|is\s+known\s+as)\b", re.I
)
_RELATIONSHIP_RE = re.compile(
    r"\b(?:depends?\s+on|calls?|sends?\s+(?:to|requests?)|connects?\s+to|"
    r"communicates?\s+with|relates?\s+to|references?|integrates?\s+with|"
    r"publishes?\s+to|subscribes?\s+to|triggers?|routes?\s+to)\b",
    re.I,
)
_COMPONENT_RE = re.compile(
    r"\b(?:service|services|component|components|module|modules|gateway|worker|workers|"
    r"frontend|backend|microservice|microservices|pipeline|processor|queue|broker|"
    r"cache|load\s+balancer|platform)\b",
    re.I,
)
_TECHNICAL_CONCEPT_RE = re.compile(
    r"\b(?:architecture|protocol|pattern|concept|algorithm|encryption|authentication|"
    r"authorization|oauth|jwt|tls|http|rest|graphql|grpc|index|indexing|sharding|"
    r"replication|event|events|transaction|concurrency|idempotency|container|"
    r"containers|kubernetes|docker|postgresql|postgres|mysql|redis|sql|queue|"
    r"cache|schema|api)\b",
    re.I,
)
_ENTITY_RE = re.compile(
    r"\b(?:entity|entities|domain\s+object|aggregate|invoice|payment|order|"
    r"customer|account|user|document|source|project|record)\b",
    re.I,
)
_UNRESOLVED_RE = re.compile(
    r"\b(?:tbd|to\s+be\s+determined|unknown|not\s+specified|unresolved|"
    r"open\s+question|pending\s+decision)\b",
    re.I,
)
_INFERENCE_RE = re.compile(r"\b(?:likely|probably|inferred|suggests?|appears?\s+to)\b", re.I)

_VERIFICATION_ORDER = {
    "verified": 0,
    "assumed": 1,
    "unverified": 2,
    "conflicting": 3,
    "unsupported": 4,
}

_TYPE_PRIORITY = {
    "requirement": 0,
    "constraint": 1,
    "api_endpoint": 2,
    "database_entity": 3,
    "component": 4,
    "relationship": 5,
    "decision": 6,
    "risk": 7,
    "technical_concept": 8,
    "entity": 9,
    "definition": 10,
    "fact": 11,
    "example": 12,
    "code_snippet": 13,
    "formula": 14,
    "assumption": 15,
}


def normalize_content(text: str) -> str:
    value = _WHITESPACE_RE.sub(" ", text.strip().lower()).strip(_TRIM_PUNCTUATION)
    return value or text.strip().lower()[:2000]


def knowledge_item_id(item_type: str, claim_type: str, normalized_content: str) -> str:
    digest = hashlib.sha256(f"{item_type}|{claim_type}|{normalized_content}".encode()).hexdigest()[
        :16
    ]
    return f"ki_{digest}"


def citation_id_for(source_id: UUID, block_id: UUID) -> str:
    digest = hashlib.sha256(f"{source_id}|{block_id}".encode()).hexdigest()[:16]
    return f"cite_{digest}"


@dataclass(slots=True)
class BatchBlock:
    source_id: UUID
    source_type: str
    display_name: str
    block_id: UUID
    block_type: str
    heading_path: list[str]
    content: str
    order_index: int
    truncated: bool = False


@dataclass(slots=True)
class KnowledgeBatch:
    batch_index: int
    blocks: list[BatchBlock] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return sum(len(block.content) for block in self.blocks)

    @property
    def source_ids(self) -> list[UUID]:
        return list(dict.fromkeys(block.source_id for block in self.blocks))

    @property
    def block_ids(self) -> list[UUID]:
        return [block.block_id for block in self.blocks]

    @property
    def truncated(self) -> bool:
        return any(block.truncated for block in self.blocks)


@dataclass(slots=True)
class BatchBuildResult:
    batches: list[KnowledgeBatch]
    source_block_count: int
    processed_block_count: int
    skipped_block_count: int
    total_chars_processed: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class EvidenceBlock:
    source_id: UUID
    source_type: str
    display_name: str
    block_id: UUID
    block_type: str
    heading_path: list[str]
    content: str

    def locator(self) -> str | None:
        if not self.heading_path:
            return None
        return " > ".join(self.heading_path)[:500]


class EvidenceIndex:
    """In-memory source/block evidence lookup for a generation run."""

    def __init__(self, blocks: dict[tuple[UUID, UUID], EvidenceBlock]) -> None:
        self._blocks = blocks

    @classmethod
    def from_sources(cls, sources: list[SourceSnapshot]) -> EvidenceIndex:
        blocks: dict[tuple[UUID, UUID], EvidenceBlock] = {}
        for source in sources:
            for block in sorted(source.blocks, key=lambda item: item.order_index):
                blocks[(source.source_id, block.block_id)] = EvidenceBlock(
                    source_id=source.source_id,
                    source_type=source.source_type,
                    display_name=source.display_name,
                    block_id=block.block_id,
                    block_type=block.block_type,
                    heading_path=list(block.heading_path),
                    content=block.content,
                )
        return cls(blocks)

    def has(self, source_id: UUID, block_id: UUID) -> bool:
        return (source_id, block_id) in self._blocks

    def get(self, source_id: UUID, block_id: UUID) -> EvidenceBlock | None:
        return self._blocks.get((source_id, block_id))

    def __len__(self) -> int:
        return len(self._blocks)

    def reference(
        self,
        source_id: UUID,
        block_id: UUID,
        *,
        excerpt: str | None = None,
    ) -> EvidenceReference | None:
        block = self.get(source_id, block_id)
        if block is None:
            return None
        text = (excerpt if excerpt is not None else block.content).strip()
        return EvidenceReference(
            source_id=source_id,
            block_id=block_id,
            locator=block.locator(),
            excerpt=text[:300],
        )

    def citation(self, source_id: UUID, block_id: UUID) -> Citation | None:
        block = self.get(source_id, block_id)
        if block is None:
            return None
        label_parts = [block.display_name]
        if block.heading_path:
            label_parts.append(" > ".join(block.heading_path))
        label_parts.append(f"block {str(block.block_id)[:8]}")
        return Citation(
            citation_id=citation_id_for(source_id, block_id),
            source_id=source_id,
            block_id=block_id,
            label=" — ".join(label_parts)[:500],
            locator=block.locator(),
            excerpt=block.content.strip()[:300],
        )


def build_batches(
    sources: list[SourceSnapshot],
    *,
    max_batches: int,
    max_blocks_per_batch: int,
    max_batch_chars: int,
) -> BatchBuildResult:
    """Pack ordered source blocks into bounded document/heading-preserving batches."""
    batches: list[KnowledgeBatch] = []
    current = KnowledgeBatch(batch_index=0)
    total_blocks = 0
    processed_blocks = 0
    chars_processed = 0
    truncated = False

    def flush() -> None:
        nonlocal current
        if current.blocks:
            batches.append(current)
            current = KnowledgeBatch(batch_index=len(batches))

    for source in sources:
        for block in sorted(source.blocks, key=lambda item: item.order_index):
            total_blocks += 1
            content = block.content.strip()
            if not content:
                continue
            if len(batches) >= max_batches:
                truncated = True
                continue
            if len(current.blocks) >= max_blocks_per_batch:
                flush()
                if len(batches) >= max_batches:
                    truncated = True
                    continue
            block_text = content
            was_truncated = False
            if len(block_text) > max_batch_chars:
                block_text = block_text[:max_batch_chars]
                was_truncated = True
                truncated = True
            if current.blocks and current.char_count + len(block_text) > max_batch_chars:
                flush()
                if len(batches) >= max_batches:
                    truncated = True
                    continue
            current.blocks.append(
                BatchBlock(
                    source_id=source.source_id,
                    source_type=source.source_type,
                    display_name=source.display_name,
                    block_id=block.block_id,
                    block_type=block.block_type,
                    heading_path=list(block.heading_path),
                    content=block_text,
                    order_index=block.order_index,
                    truncated=was_truncated,
                )
            )
            processed_blocks += 1
            chars_processed += len(block_text)
    flush()
    skipped = max(0, total_blocks - processed_blocks)
    return BatchBuildResult(
        batches=batches,
        source_block_count=total_blocks,
        processed_block_count=processed_blocks,
        skipped_block_count=skipped,
        total_chars_processed=chars_processed,
        truncated=truncated,
    )


def _classify_item_type(sentence: str, block_type: str) -> KnowledgeItemType:
    lowered_block = block_type.lower()
    if _FORMULA_RE.search(sentence) or lowered_block in {"formula", "equation"}:
        return "formula"
    if _API_RE.search(sentence):
        return "api_endpoint"
    if (
        _DATABASE_RE.search(sentence)
        or lowered_block == "sql"
        and re.search(r"\b(?:create|alter|table|insert|select)\b", sentence, re.I)
    ):
        return "database_entity"
    if lowered_block in _CODE_BLOCK_TYPES:
        return "code_snippet"
    if _DEFINITION_RE.search(sentence):
        return "definition"
    if _REQUIREMENT_RE.search(sentence):
        return "requirement"
    if _CONSTRAINT_RE.search(sentence):
        return "constraint"
    if _RISK_RE.search(sentence):
        return "risk"
    if _DECISION_RE.search(sentence):
        return "decision"
    if _ASSUMPTION_RE.search(sentence):
        return "assumption"
    if _EXAMPLE_RE.search(sentence):
        return "example"
    if _RELATIONSHIP_RE.search(sentence):
        return "relationship"
    if _COMPONENT_RE.search(sentence):
        return "component"
    if _TECHNICAL_CONCEPT_RE.search(sentence):
        return "technical_concept"
    if _ENTITY_RE.search(sentence):
        return "entity"
    return "fact"


def _classify_claim(sentence: str) -> tuple[ClaimType, str, float]:
    if _UNRESOLVED_RE.search(sentence):
        return "unsupported_or_unresolved", "unsupported", 0.35
    if _ASSUMPTION_RE.search(sentence):
        return "assumption", "assumed", 0.55
    if _INFERENCE_RE.search(sentence):
        return "inference", "unverified", 0.55
    return "source_fact", "verified", 0.85


def _split_block_sentences(content: str, block_type: str) -> list[str]:
    cleaned = content.strip()
    if not cleaned:
        return []
    if block_type.lower() in _CODE_BLOCK_TYPES:
        return [cleaned[:2000]]
    sentences = [
        _WHITESPACE_RE.sub(" ", part).strip() for part in _SENTENCE_SPLIT_RE.split(cleaned)
    ]
    return [sentence[:600] for sentence in sentences if sentence][:20]


def heuristic_extract_batch(batch: KnowledgeBatch) -> ProviderKnowledgeBatchDraft:
    """Deterministically extract structured candidate items from one source batch."""
    items: list[ProviderKnowledgeItemDraft] = []
    for block in batch.blocks:
        for sentence in _split_block_sentences(block.content, block.block_type):
            if len(items) >= 100:
                break
            item_type = _classify_item_type(sentence, block.block_type)
            claim_type, _verification, confidence = _classify_claim(sentence)
            if item_type == "assumption" and claim_type == "source_fact":
                claim_type, confidence = "assumption", 0.55
            items.append(
                ProviderKnowledgeItemDraft(
                    item_type=item_type,
                    claim_type=claim_type,
                    content=sentence[:2000],
                    source_ids=[block.source_id],
                    block_ids=[block.block_id],
                    confidence=confidence,
                    metadata={
                        "heading_path": list(block.heading_path),
                        "block_type": block.block_type,
                        "batch_index": batch.batch_index,
                        "source_type": block.source_type,
                        "extraction_method": "heuristic_lexical",
                    },
                )
            )
        if len(items) >= 100:
            break
    return ProviderKnowledgeBatchDraft(items=items, conflicts=[])


def _verification_for_claim(claim_type: ClaimType) -> str:
    return {
        "source_fact": "verified",
        "user_provided_fact": "verified",
        "assumption": "assumed",
        "inference": "unverified",
        "ai_explanation": "unverified",
        "unsupported_or_unresolved": "unsupported",
    }[claim_type]


def _make_item(
    *,
    item_type: KnowledgeItemType,
    claim_type: ClaimType,
    content: str,
    confidence: float,
    verification_status: str,
    evidence_refs: list[EvidenceReference] | None = None,
    metadata: dict[str, Any] | None = None,
) -> KnowledgeItem:
    normalized = normalize_content(content)
    refs = list(evidence_refs or [])
    return KnowledgeItem(
        item_id=knowledge_item_id(item_type, claim_type, normalized),
        item_type=item_type,
        claim_type=claim_type,
        content=content.strip()[:2000],
        normalized_content=normalized[:2000],
        source_ids=list(dict.fromkeys(ref.source_id for ref in refs)),
        block_ids=list(dict.fromkeys(ref.block_id for ref in refs)),
        evidence_refs=refs,
        confidence=max(0.0, min(1.0, confidence)),
        verification_status=verification_status,  # type: ignore[arg-type]
        metadata=dict(metadata or {}),
    )


def convert_provider_items(
    draft_items: list[ProviderKnowledgeItemDraft],
    batch: KnowledgeBatch,
    index: EvidenceIndex,
    *,
    allow_explanations: bool,
) -> tuple[list[KnowledgeItem], list[GenerationValidationIssue]]:
    """Validate provider citations against the current batch and build stable items."""
    batch_by_block = {block.block_id: block for block in batch.blocks}
    batch_source_ids = {block.source_id for block in batch.blocks}
    items: list[KnowledgeItem] = []
    issues: list[GenerationValidationIssue] = []

    for position, draft in enumerate(draft_items):
        if draft.claim_type in {"ai_explanation", "inference"} and not allow_explanations:
            issues.append(
                GenerationValidationIssue(
                    code="explanation_disallowed",
                    message=(
                        "Provider produced explanatory or inferential knowledge while "
                        "explanations are disabled; the item was omitted."
                    ),
                    severity="warning",
                )
            )
            continue

        valid_pairs: list[tuple[UUID, UUID]] = []
        invalid_reasons: list[str] = []
        for source_id in draft.source_ids:
            if source_id not in batch_source_ids:
                invalid_reasons.append("source_not_in_batch")
        for block_id in draft.block_ids:
            block = batch_by_block.get(block_id)
            if block is None:
                invalid_reasons.append("block_not_in_batch")
                continue
            if draft.source_ids and block.source_id not in draft.source_ids:
                invalid_reasons.append("block_source_mismatch")
                continue
            valid_pairs.append((block.source_id, block.block_id))
        # Deduplicate pairs deterministically.
        valid_pairs = list(dict.fromkeys(valid_pairs))
        metadata = dict(draft.metadata)
        metadata.update(
            {
                "provider_extracted": True,
                "batch_index": batch.batch_index,
            }
        )
        claim_type: ClaimType = draft.claim_type
        confidence = draft.confidence
        if claim_type == "source_fact" and not valid_pairs:
            invalid_reasons.append("missing_evidence")
        if claim_type == "user_provided_fact" and metadata.get("origin") != (
            "plan_information_provenance"
        ):
            invalid_reasons.append("unverified_user_fact_origin")
        if invalid_reasons:
            metadata["invalid_evidence"] = sorted(set(invalid_reasons))
            claim_type = "unsupported_or_unresolved"
            confidence = min(confidence, 0.3)
            issues.append(
                GenerationValidationIssue(
                    code="provider_item_evidence_invalid",
                    message=(
                        "Provider knowledge item was downgraded to unsupported because "
                        "its source/block citations were not valid for the current batch."
                    ),
                    severity="warning",
                )
            )
        refs = [
            ref
            for source_id, block_id in valid_pairs
            if (ref := index.reference(source_id, block_id)) is not None
        ]
        if refs and "heading_path" not in metadata:
            first_block = index.get(refs[0].source_id, refs[0].block_id)
            if first_block is not None:
                metadata["heading_path"] = list(first_block.heading_path)
                metadata["block_type"] = first_block.block_type
        if not metadata.get("extraction_method"):
            metadata["extraction_method"] = "provider"
        content = draft.content.strip()[:2000]
        if not content:
            continue
        item = _make_item(
            item_type=draft.item_type,
            claim_type=claim_type,
            content=content,
            confidence=confidence,
            verification_status=_verification_for_claim(claim_type),
            evidence_refs=refs,
            metadata=metadata,
        )
        if (
            claim_type == "unsupported_or_unresolved"
            and draft.claim_type == "source_fact"
            and not refs
            and not valid_pairs
        ):
            # Preserve the invalid provider attempt as unresolved metadata only;
            # factual content without valid evidence must not become a fact.
            item.metadata["downgraded_from"] = "source_fact"
        items.append(item)
    return items, issues


def plan_knowledge_items(plan: DocumentPlanContent) -> list[KnowledgeItem]:
    """Explicitly ingest plan provenance as labeled knowledge items."""
    items: list[KnowledgeItem] = []
    for fact in plan.information_provenance.user_supplied:
        statement = fact.statement.strip()
        if not statement:
            continue
        items.append(
            _make_item(
                item_type="fact",
                claim_type="user_provided_fact",
                content=statement,
                confidence=0.95,
                verification_status="verified",
                metadata={
                    "origin": "plan_information_provenance",
                    "category": fact.category,
                    "extraction_method": "plan_provenance",
                },
            )
        )
    for assumption in plan.assumptions:
        items.append(
            _make_item(
                item_type="assumption",
                claim_type="assumption",
                content=assumption.statement,
                confidence=0.5,
                verification_status="assumed",
                metadata={
                    "origin": "plan_assumption",
                    "assumption_origin": assumption.origin,
                    "rationale": assumption.rationale,
                    "extraction_method": "plan_provenance",
                },
            )
        )
    for missing in plan.missing_information:
        items.append(
            _make_item(
                item_type="risk",
                claim_type="unsupported_or_unresolved",
                content=missing.description,
                confidence=0.3,
                verification_status="unsupported",
                metadata={
                    "origin": "plan_missing_information",
                    "item_id": missing.item_id,
                    "category": missing.category,
                    "impact": missing.impact,
                    "blocking": missing.blocking,
                    "clarification_question": missing.clarification_question,
                    "related_section_ids": list(missing.related_section_ids),
                    "extraction_method": "plan_provenance",
                },
            )
        )
    return items


def source_analysis_conflicts(plan: DocumentPlanContent) -> list[KnowledgeConflict]:
    conflicts: list[KnowledgeConflict] = []
    for conflict in plan.source_analysis.conflicts:
        statements = [
            KnowledgeConflictStatement(
                source_id=statement.source_id,
                block_id=statement.block_id,
                statement=statement.statement[:1000],
            )
            for statement in conflict.statements
            if statement.statement.strip()
        ]
        if len(statements) < 2:
            continue
        conflicts.append(
            KnowledgeConflict(
                conflict_id=conflict.conflict_id,
                conflict_type=conflict.conflict_type,
                attribute=conflict.attribute,
                description=conflict.description[:1000],
                statements=statements[:16],
                related_item_ids=[],
                affected_section_ids=list(conflict.affected_section_ids),
            )
        )
    return conflicts


def detect_source_conflicts(sources: list[SourceSnapshot]) -> list[KnowledgeConflict]:
    chosen: list[tuple[SourceSnapshot, list[tuple[int, BlockSnapshot]]]] = []
    for source in sources:
        ordered = sorted(source.blocks, key=lambda item: item.order_index)
        chosen.append((source, list(enumerate(ordered))))
    raw: list[SourceConflict] = detect_conflicts(chosen)
    conflicts: list[KnowledgeConflict] = []
    for conflict in raw:
        statements = [
            KnowledgeConflictStatement(
                source_id=statement.source_id,
                block_id=statement.block_id,
                statement=statement.statement[:1000],
            )
            for statement in conflict.statements
            if statement.statement.strip()
        ]
        if len(statements) < 2:
            continue
        conflicts.append(
            KnowledgeConflict(
                conflict_id=conflict.conflict_id,
                conflict_type=conflict.conflict_type,
                attribute=conflict.attribute,
                description=conflict.description[:1000],
                statements=statements[:16],
                related_item_ids=[],
                affected_section_ids=list(conflict.affected_section_ids),
            )
        )
    return conflicts


def merge_conflicts(
    *conflict_groups: list[KnowledgeConflict],
) -> list[KnowledgeConflict]:
    by_id: dict[str, KnowledgeConflict] = {}
    for group in conflict_groups:
        for conflict in group:
            existing = by_id.get(conflict.conflict_id)
            if existing is None:
                by_id[conflict.conflict_id] = conflict
                continue
            statements = list(existing.statements)
            seen = {(item.source_id, item.block_id, item.statement) for item in statements}
            for statement in conflict.statements:
                key = (statement.source_id, statement.block_id, statement.statement)
                if key not in seen and len(statements) < 16:
                    statements.append(statement)
                    seen.add(key)
            affected = list(
                dict.fromkeys([*existing.affected_section_ids, *conflict.affected_section_ids])
            )
            by_id[conflict.conflict_id] = existing.model_copy(
                update={
                    "statements": statements,
                    "affected_section_ids": affected,
                    "description": existing.description or conflict.description,
                }
            )
    return [by_id[key] for key in sorted(by_id)]


def convert_provider_conflicts(
    drafts: list[Any],
    batch: KnowledgeBatch,
    index: EvidenceIndex,
) -> tuple[list[KnowledgeConflict], list[GenerationIssue]]:
    """Validate provider conflict statements against the current batch."""
    batch_keys = {(block.source_id, block.block_id) for block in batch.blocks}
    conflicts: list[KnowledgeConflict] = []
    issues: list[GenerationIssue] = []
    for draft in drafts:
        statements: list[KnowledgeConflictStatement] = []
        for statement in draft.statements:
            key = (statement.source_id, statement.block_id)
            if key not in batch_keys:
                continue
            statements.append(
                KnowledgeConflictStatement(
                    source_id=statement.source_id,
                    block_id=statement.block_id,
                    statement=statement.statement.strip()[:1000],
                )
            )
        if len(statements) < 2:
            issues.append(
                GenerationIssue(
                    code="provider_conflict_evidence_invalid",
                    message=(
                        "Provider conflict report was omitted because fewer than two "
                        "statements cited valid blocks in the current batch."
                    ),
                    severity="warning",
                    stage="extracting_knowledge",
                )
            )
            continue
        digest = hashlib.sha256(f"{draft.attribute}|{draft.description}".encode()).hexdigest()[:8]
        conflicts.append(
            KnowledgeConflict(
                conflict_id=f"conflict_provider_{draft.conflict_type}_{digest}",
                conflict_type=draft.conflict_type,
                attribute=draft.attribute.strip()[:100],
                description=draft.description.strip()[:1000],
                statements=statements[:16],
                related_item_ids=[],
            )
        )
    return conflicts, issues


def _merge_refs(
    left: list[EvidenceReference], right: list[EvidenceReference]
) -> list[EvidenceReference]:
    merged: dict[tuple[UUID, UUID], EvidenceReference] = {}
    for ref in [*left, *right]:
        key = (ref.source_id, ref.block_id)
        existing = merged.get(key)
        if existing is None:
            merged[key] = ref
        elif len(ref.excerpt) > len(existing.excerpt):
            merged[key] = existing.model_copy(update={"excerpt": ref.excerpt})
    return [merged[key] for key in sorted(merged, key=lambda pair: (str(pair[0]), str(pair[1])))]


def merge_knowledge_items(
    raw_items: list[KnowledgeItem],
    *,
    max_items: int,
) -> tuple[list[KnowledgeItem], int]:
    """Deduplicate identical typed claims while merging their evidence."""
    merged: dict[tuple[str, str, str], KnowledgeItem] = {}
    order: list[tuple[str, str, str]] = []
    for item in raw_items:
        key = (item.item_type, item.claim_type, item.normalized_content)
        existing = merged.get(key)
        if existing is None:
            merged[key] = item
            order.append(key)
            continue
        refs = _merge_refs(existing.evidence_refs, item.evidence_refs)
        source_ids = list(dict.fromkeys([*existing.source_ids, *item.source_ids]))
        block_ids = list(dict.fromkeys([*existing.block_ids, *item.block_ids]))
        batch_indices = set(
            int(value)
            for value in (
                existing.metadata.get("batch_indices")
                or [existing.metadata.get("batch_index")] + [item.metadata.get("batch_index")]
            )
            if isinstance(value, (int, float))
        )
        metadata = dict(existing.metadata)
        if batch_indices:
            metadata["batch_indices"] = sorted(batch_indices)
        if item.metadata.get("extraction_method") == "provider":
            metadata["provider_extracted"] = True
        if existing.metadata.get("extraction_method") != item.metadata.get("extraction_method"):
            metadata.setdefault("extraction_methods", [])
            methods = list(metadata.get("extraction_methods", []))
            for method in (
                existing.metadata.get("extraction_method"),
                item.metadata.get("extraction_method"),
            ):
                if method and method not in methods:
                    methods.append(method)
            metadata["extraction_methods"] = sorted(methods)
        existing_priority = _VERIFICATION_ORDER.get(existing.verification_status, 0)
        item_priority = _VERIFICATION_ORDER.get(item.verification_status, 0)
        verification = (
            existing.verification_status
            if existing_priority >= item_priority
            else item.verification_status
        )
        merged[key] = existing.model_copy(
            update={
                "source_ids": source_ids,
                "block_ids": block_ids,
                "evidence_refs": refs,
                "confidence": max(existing.confidence, item.confidence),
                "verification_status": verification,
                "metadata": metadata,
            }
        )
    ordered_keys = order
    truncated = max(0, len(ordered_keys) - max_items)
    if truncated:
        # Preserve higher-signal explicit claims first when the cap applies.
        ordered_keys = sorted(
            ordered_keys,
            key=lambda key: (
                _TYPE_PRIORITY.get(key[0], 50),
                0 if key[1] in {"source_fact", "user_provided_fact"} else 1,
                key[2],
            ),
        )[:max_items]
    return [merged[key] for key in ordered_keys], truncated


def link_conflicts(
    items: list[KnowledgeItem], conflicts: list[KnowledgeConflict]
) -> tuple[list[KnowledgeItem], list[KnowledgeConflict]]:
    """Mark conflicting item verification and cross-link preserved conflicts."""
    by_normalized: dict[str, list[str]] = {}
    for item in items:
        by_normalized.setdefault(item.normalized_content, []).append(item.item_id)
    conflict_normalized: set[str] = set()
    linked_conflicts: list[KnowledgeConflict] = []
    for conflict in conflicts:
        related: list[str] = []
        for statement in conflict.statements:
            normalized = normalize_content(statement.statement)
            conflict_normalized.add(normalized)
            for item_id in by_normalized.get(normalized, []):
                if item_id not in related:
                    related.append(item_id)
        linked_conflicts.append(conflict.model_copy(update={"related_item_ids": sorted(related)}))
    updated_items = [
        (
            item.model_copy(update={"verification_status": "conflicting"})
            if item.normalized_content in conflict_normalized
            and item.verification_status == "verified"
            else item
        )
        for item in items
    ]
    return updated_items, linked_conflicts


def _item_type_section_tokens(item_type: str) -> set[str]:
    hints: list[str] = []
    if item_type in {"requirement", "constraint"}:
        hints = ["requirement", "scope", "functional", "constraint", "success", "goals"]
    elif item_type in {"entity", "database_entity", "relationship"}:
        hints = ["data", "model", "database", "schema", "entity", "entities", "storage"]
    elif item_type in {"api_endpoint", "component", "code_snippet", "formula", "technical_concept"}:
        hints = [
            "architecture",
            "design",
            "component",
            "interface",
            "api",
            "implementation",
            "technical",
        ]
    elif item_type in {"decision", "example"}:
        hints = ["design", "alternatives", "decision", "tradeoff", "example", "overview"]
    elif item_type in {"risk", "definition"}:
        hints = ["constraint", "assumption", "risk", "security", "scope", "context"]
    else:
        hints = ["overview", "context", "summary", "background", "design"]
    return set(hints)


def _section_tokens(section: Any) -> set[str]:
    return _tokens(
        " ".join(
            [
                section.title,
                section.description,
                " ".join(section.required_content),
                section.section_id.replace("_", " "),
            ]
        )
    )


def _section_ref_data(section: Any) -> tuple[set[tuple[Any, Any]], set[Any]]:
    ref_keys = {
        (reference.source_id, reference.block_id)
        for reference in section.source_references
        if reference.block_id is not None
    }
    ref_sources = {reference.source_id for reference in section.source_references}
    return ref_keys, ref_sources


def _section_keyword_bonus(section_id: str, item_tokens: set[str]) -> float:
    """Small semantic vocabulary boost keyed by section identifier."""
    section_terms = set(section_id.split("_"))
    bonus = 0.0
    vocab: dict[str, set[str]] = {
        "data": {
            "data",
            "database",
            "schema",
            "table",
            "tables",
            "entity",
            "entities",
            "storage",
            "postgres",
            "postgresql",
            "pgvector",
            "redis",
            "cache",
            "record",
            "records",
            "sql",
            "migration",
        },
        "model": {"model", "schema", "database", "data", "entity", "entities"},
        "interface": {
            "api",
            "endpoint",
            "endpoints",
            "contract",
            "contracts",
            "http",
            "rest",
            "grpc",
            "jwt",
            "token",
            "auth",
            "authentication",
            "request",
            "response",
            "event",
            "events",
        },
        "api": {"api", "endpoint", "endpoints", "http", "rest", "contract", "jwt"},
        "test": {"test", "tests", "testing", "validation", "verify", "criteria", "qa"},
        "testing": {"test", "tests", "testing", "validation", "verify", "criteria"},
        "validation": {"validation", "test", "tests", "verify", "criteria", "rollout"},
        "alternative": {"alternative", "alternatives", "option", "options", "versus", "tradeoff"},
        "tradeoff": {"tradeoff", "tradeoffs", "risk", "risks", "alternative", "alternatives"},
        "component": {
            "component",
            "components",
            "service",
            "services",
            "module",
            "modules",
            "fastapi",
            "backend",
            "frontend",
            "worker",
            "cache",
        },
        "design": {"design", "architecture", "pattern", "stack", "flow", "system", "fastapi"},
        "architecture": {"architecture", "design", "system", "stack", "component", "services"},
        "context": {"context", "problem", "goal", "goals", "objective", "objectives", "background"},
        "goal": {"goal", "goals", "objective", "objectives", "requirement", "requirements"},
    }
    for term in section_terms:
        if term in vocab:
            bonus += min(3.0, 1.0 * len(vocab[term] & item_tokens))
    return bonus


def _score_item_for_section(
    section: Any,
    plan: DocumentPlanContent,
    item: KnowledgeItem,
    *,
    section_tokens: set[str],
    plan_tokens: set[str],
    ref_keys: set[tuple[Any, Any]],
    ref_sources: set[Any],
) -> float | None:
    metadata = item.metadata
    if item.claim_type == "unsupported_or_unresolved":
        related = set(metadata.get("related_section_ids") or [])
        if related and section.section_id not in related:
            return None
    evidence_keys = {(ref.source_id, ref.block_id) for ref in item.evidence_refs}
    heading_text = " ".join(str(value) for value in metadata.get("heading_path") or [])
    item_tokens = _tokens(
        f"{item.content} {heading_text} {item.item_type.replace('_', ' ')} {item.claim_type}"
    )
    section_overlap = len(section_tokens & item_tokens)
    plan_overlap = len(plan_tokens & item_tokens)
    reference_bonus = 0.0
    if evidence_keys and ref_keys & evidence_keys:
        reference_bonus += 5.0
    if item.source_ids and ref_sources & set(item.source_ids):
        reference_bonus += 1.0
    if not ref_keys and item.claim_type == "user_provided_fact":
        reference_bonus += 0.5
    if not ref_keys and item.claim_type == "unsupported_or_unresolved":
        reference_bonus += 0.25
    if item.claim_type == "unsupported_or_unresolved":
        related = set(metadata.get("related_section_ids") or [])
        if section.section_id in related:
            reference_bonus += 4.0
    semantic_bonus = 0.5 * len(
        _item_type_section_tokens(item.item_type) & section_tokens
    ) + _section_keyword_bonus(section.section_id, item_tokens)
    score = (
        float(2 * section_overlap) + 0.1 * float(plan_overlap) + reference_bonus + semantic_bonus
    )
    if item.claim_type in {"source_fact", "user_provided_fact"}:
        score += 0.25
    return score


def assign_items_to_sections(
    plan: DocumentPlanContent,
    items: list[KnowledgeItem],
) -> dict[str, list[KnowledgeItem]]:
    """Assign each knowledge item to its best-matching plan section.

    Assignment prevents cross-section repetition while keeping every item
    discoverable in section context. Unsupported items honour explicit
    ``related_section_ids`` when present.
    """
    sections = list(plan.sections)
    result: dict[str, list[KnowledgeItem]] = {s.section_id: [] for s in sections}
    if not sections:
        return result
    plan_tokens = _tokens(f"{plan.title} {plan.executive_summary}")
    section_info: list[tuple[Any, set[str], set[tuple[Any, Any]], set[Any]]] = []
    for section in sections:
        ref_keys, ref_sources = _section_ref_data(section)
        section_info.append((section, _section_tokens(section), ref_keys, ref_sources))
    for item in items:
        best: tuple[float, int, str] | None = None
        for order, (section, tokens, ref_keys, ref_sources) in enumerate(section_info):
            score = _score_item_for_section(
                section,
                plan,
                item,
                section_tokens=tokens,
                plan_tokens=plan_tokens,
                ref_keys=ref_keys,
                ref_sources=ref_sources,
            )
            if score is None:
                continue
            candidate = (-score, order, section.section_id)
            if best is None or candidate < best:
                best = candidate
        if best is not None:
            result[best[2]].append(item)
    return result


def rank_items_for_section(
    section: Any,
    plan: DocumentPlanContent,
    items: list[KnowledgeItem],
    *,
    limit: int,
    max_chars: int,
    used_normalized: set[str] | None = None,
) -> list[KnowledgeItem]:
    """Select a bounded, lexically relevant evidence slice for one section."""
    used = used_normalized or set()
    query_text = " ".join(
        [
            section.title,
            section.description,
            " ".join(section.required_content),
            section.section_id.replace("_", " "),
        ]
    )
    section_tokens = _tokens(query_text)
    plan_tokens = _tokens(f"{plan.title} {plan.executive_summary}")
    ref_keys, ref_sources = _section_ref_data(section)
    scored: list[tuple[float, int, KnowledgeItem]] = []
    for position, item in enumerate(items):
        if item.normalized_content in used:
            continue
        score = _score_item_for_section(
            section,
            plan,
            item,
            section_tokens=section_tokens,
            plan_tokens=plan_tokens,
            ref_keys=ref_keys,
            ref_sources=ref_sources,
        )
        if score is None or score <= 0:
            continue
        scored.append((-score, position, item))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    selected: list[KnowledgeItem] = []
    chars = 0
    for _, _, item in scored:
        if len(selected) >= limit:
            break
        cost = len(item.content) + min(
            len(item.evidence_refs[0].excerpt) if item.evidence_refs else 0, 300
        )
        if selected and chars + cost > max_chars:
            break
        if not selected and cost > max_chars:
            # A single oversized item is still truncated by the provider payload cap.
            pass
        selected.append(item)
        chars += cost
    return selected


def batch_prompt_payload(batch: KnowledgeBatch) -> dict[str, Any]:
    return {
        "batch_index": batch.batch_index,
        "blocks": [
            {
                "source_id": str(block.source_id),
                "source_type": block.source_type,
                "source_display_name": block.display_name,
                "block_id": str(block.block_id),
                "block_type": block.block_type,
                "order_index": block.order_index,
                "heading_path": list(block.heading_path),
                "content": block.content,
                "truncated": block.truncated,
            }
            for block in batch.blocks
        ],
    }


__all__ = [
    "BatchBlock",
    "BatchBuildResult",
    "EvidenceBlock",
    "EvidenceIndex",
    "KnowledgeBatch",
    "batch_prompt_payload",
    "build_batches",
    "citation_id_for",
    "convert_provider_conflicts",
    "convert_provider_items",
    "detect_source_conflicts",
    "heuristic_extract_batch",
    "knowledge_item_id",
    "link_conflicts",
    "merge_conflicts",
    "merge_knowledge_items",
    "normalize_content",
    "plan_knowledge_items",
    "rank_items_for_section",
    "source_analysis_conflicts",
]
