from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from app.ingestion.extractors.base import RawBlock


@dataclass(slots=True)
class NormalizedBlock:
    block_id: UUID
    source_id: UUID
    block_type: str
    content: str
    order_index: int
    heading_path: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)


def stable_block_id(source_id: UUID, order_index: int, block_type: str, content: str) -> UUID:
    """Deterministic UUID5 id for a block at a given source position/content."""
    digest = sha256(content.encode("utf-8")).hexdigest()[:24]
    return uuid5(
        NAMESPACE_URL,
        f"documind:block:{source_id}:{order_index}:{block_type}:{digest}",
    )


def normalize_blocks(source_id: UUID, raw_blocks: list[RawBlock]) -> list[NormalizedBlock]:
    normalized: list[NormalizedBlock] = []
    order_index = 0
    for raw in raw_blocks:
        content = raw.content.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not content:
            continue
        block_type = raw.block_type.strip().lower() or "paragraph"
        heading_path = [str(part).strip() for part in raw.heading_path if str(part).strip()]
        block = NormalizedBlock(
            block_id=stable_block_id(source_id, order_index, block_type, content),
            source_id=source_id,
            block_type=block_type,
            content=content,
            order_index=order_index,
            heading_path=heading_path,
            metadata=dict(raw.metadata),
            provenance=dict(raw.provenance),
        )
        normalized.append(block)
        order_index += 1
    return normalized
