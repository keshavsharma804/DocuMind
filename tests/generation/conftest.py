from uuid import uuid4

import pytest
from app.core.config import Settings
from app.generation.schemas import (
    GenerationEffectiveOptions,
    KnowledgeItem,
    ProviderKnowledgeItemDraft,
    TokenUsage,
)
from app.planning.sources import BlockSnapshot, SourceSnapshot


@pytest.fixture
def make_block():
    def _make(
        content: str,
        *,
        block_id=None,
        order: int = 0,
        block_type: str = "paragraph",
        heading_path: list[str] | None = None,
    ) -> BlockSnapshot:
        return BlockSnapshot(
            block_id=block_id or uuid4(),
            block_type=block_type,
            content=content,
            order_index=order,
            heading_path=list(heading_path or []),
            metadata={},
        )

    return _make


@pytest.fixture
def make_source(make_block):
    def _make(
        display_name: str,
        blocks: list[BlockSnapshot] | None = None,
        *,
        source_id=None,
        source_type: str = "pdf",
        extraction_status: str = "completed",
        original_filename: str | None = None,
        source_url: str | None = None,
    ) -> SourceSnapshot:
        return SourceSnapshot(
            source_id=source_id or uuid4(),
            source_type=source_type,
            display_name=display_name,
            extraction_status=extraction_status,
            original_filename=original_filename,
            source_url=source_url,
            blocks=list(blocks or []),
        )

    return _make


@pytest.fixture
def make_settings():
    def _make(**overrides) -> Settings:
        values = {
            "_env_file": None,
            "environment": "test",
            "postgres_user": "test-user",
            "postgres_password": "test-password",
            "gemini_api_key": None,
            "groq_api_key": None,
        }
        values.update(overrides)
        return Settings(**values)

    return _make


@pytest.fixture
def make_knowledge():
    def _make(
        content: str,
        *,
        item_type: str = "requirement",
        claim_type: str = "source_fact",
        evidence_refs=None,
        confidence: float = 0.85,
        verification_status: str | None = None,
        metadata: dict | None = None,
        source_ids=None,
        block_ids=None,
    ) -> KnowledgeItem:
        from app.generation.knowledge import _make_item

        status = (
            verification_status
            or {
                "source_fact": "verified",
                "user_provided_fact": "verified",
                "assumption": "assumed",
                "inference": "unverified",
                "ai_explanation": "unverified",
                "unsupported_or_unresolved": "unsupported",
            }[claim_type]
        )
        item = _make_item(
            item_type=item_type,  # type: ignore[arg-type]
            claim_type=claim_type,  # type: ignore[arg-type]
            content=content,
            confidence=confidence,
            verification_status=status,
            evidence_refs=list(evidence_refs or []),
            metadata=dict(metadata or {}),
        )
        if source_ids is not None or block_ids is not None:
            item = item.model_copy(
                update={
                    "source_ids": list(source_ids or item.source_ids),
                    "block_ids": list(block_ids or item.block_ids),
                }
            )
        return item

    return _make


@pytest.fixture
def make_options():
    def _make(*, allow_explanations: bool = False, **overrides):
        values = {
            "audience": "Engineering leadership",
            "detail_level": "standard",
            "tone": "professional",
            "language": "en",
            "document_type": "technical_design_document",
            "output_format": "markdown",
            "citation_required": False,
            "source_grounding_required": True,
            "allow_explanations": allow_explanations,
        }
        values.update(overrides)
        return GenerationEffectiveOptions(**values)

    return _make


@pytest.fixture
def make_usage():
    def _make(
        *,
        input_tokens: int = 10,
        output_tokens: int = 5,
        estimated: bool = True,
        cost_usd: float | None = 0.0,
        calls: int = 1,
    ) -> TokenUsage:
        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated=estimated,
            cost_usd=cost_usd,
            calls=calls,
        )

    return _make


@pytest.fixture
def provider_item():
    def _make(
        content: str,
        *,
        item_type: str = "requirement",
        claim_type: str = "source_fact",
        source_ids=None,
        block_ids=None,
        confidence: float = 0.8,
        metadata: dict | None = None,
    ) -> ProviderKnowledgeItemDraft:
        return ProviderKnowledgeItemDraft(
            item_type=item_type,  # type: ignore[arg-type]
            claim_type=claim_type,  # type: ignore[arg-type]
            content=content,
            source_ids=list(source_ids or []),
            block_ids=list(block_ids or []),
            confidence=confidence,
            metadata=dict(metadata or {}),
        )

    return _make
