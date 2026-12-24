"""Deterministic parent-child document chunker with full provenance preservation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from uuid import UUID, uuid5

from app.planning.sources import BlockSnapshot, SourceSnapshot
from app.retrieval.schemas import ChunkingConfig, ChunkType, DocumentChunkRecord
from app.retrieval.tokenizer import count_tokens

_CHUNK_NAMESPACE = UUID("6f4d8e2c-9a1b-4c3d-8e5f-2a7b6c4d9e1f")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")
_API_SPEC_RE = re.compile(
    r"\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+/[A-Za-z0-9_{}./:-]*", re.I
)
_SQL_RE = re.compile(
    r"\b(?:CREATE\s+TABLE|ALTER\s+TABLE|CREATE\s+INDEX|SELECT\s+|INSERT\s+INTO|"
    r"FOREIGN\s+KEY|PRIMARY\s+KEY)\b",
    re.I,
)

_ATOMIC_BLOCK_TYPES = {"code", "code_block", "sql", "table", "openapi", "json", "yaml"}


def config_hash(config: ChunkingConfig) -> str:
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def stable_chunk_id(
    *,
    project_id: UUID,
    source_id: UUID,
    level: str,
    order_index: int,
    c_hash: str,
    cfg_hash: str,
) -> UUID:
    key = f"{project_id}|{source_id}|{level}|{order_index}|{c_hash}|{cfg_hash}"
    return uuid5(_CHUNK_NAMESPACE, key)


def classify_chunk_type(blocks: list[BlockSnapshot], source_type: str) -> ChunkType:
    if not blocks:
        return "paragraph"
    block_types = {b.block_type.lower() for b in blocks}
    if len(block_types) > 1:
        return "mixed"
    only = next(iter(block_types))
    if only == "sql" or source_type == "sql":
        return "sql"
    if only in {"code", "code_block"}:
        if source_type == "openapi" or any(_API_SPEC_RE.search(b.content) for b in blocks):
            return "api_spec"
        if any(_SQL_RE.search(b.content) for b in blocks):
            return "sql"
        return "code"
    if only == "table":
        return "table"
    if only == "transcript" or source_type == "transcript":
        return "transcript"
    if source_type in {"openapi", "json", "yaml", "docker_compose"}:
        return "structured"
    return "paragraph"


def _common_heading_path(blocks: list[BlockSnapshot]) -> list[str]:
    paths = [b.heading_path for b in blocks if b.heading_path]
    if not paths:
        return []
    prefix: list[str] = []
    for parts in zip(*paths, strict=False):
        if len(set(parts)) == 1:
            prefix.append(parts[0])
        else:
            break
    return prefix or list(paths[0])


def _extract_range_metadata(
    blocks: list[BlockSnapshot],
) -> tuple[int | None, int | None, str | None, str | None, list[str]]:
    pages: list[int] = []
    slides: list[int] = []
    timestamps_start: list[str] = []
    timestamps_end: list[str] = []
    locators: list[str] = []

    for block in blocks:
        meta = block.metadata or {}
        page = meta.get("page")
        if isinstance(page, int) and page >= 1:
            pages.append(page)
        slide = meta.get("slide")
        if isinstance(slide, int) and slide >= 1:
            slides.append(slide)
        ts_start = meta.get("timestamp_start")
        ts_end = meta.get("timestamp_end")
        if isinstance(ts_start, str) and ts_start:
            timestamps_start.append(ts_start)
        if isinstance(ts_end, str) and ts_end:
            timestamps_end.append(ts_end)
        if block.heading_path:
            loc = " > ".join(block.heading_path)
            if loc not in locators:
                locators.append(loc)

    page_start = min(pages) if pages else None
    page_end = max(pages) if pages else None
    ts_s = timestamps_start[0] if timestamps_start else None
    ts_e = (
        timestamps_end[-1]
        if timestamps_end
        else (timestamps_start[-1] if timestamps_start else None)
    )
    return page_start, page_end, ts_s, ts_e, locators[:10]


def _format_block_text(block: BlockSnapshot) -> str:
    return block.content.strip()


def _split_long_block(
    block: BlockSnapshot,
    *,
    target_tokens: int,
    overlap_tokens: int,
    model: str | None = None,
) -> list[str]:
    text = _format_block_text(block)
    if not text:
        return []
    if block.block_type.lower() in _ATOMIC_BLOCK_TYPES:
        # Preserve technical structures intact unless wildly exceeding target.
        if count_tokens(text, model=model).count <= target_tokens * 2:
            return [text]
        lines = text.splitlines()
        parts: list[str] = []
        current: list[str] = []
        cur_tok = 0
        for line in lines:
            lt = max(1, count_tokens(line, model=model).count)
            if current and cur_tok + lt > target_tokens:
                parts.append("\n".join(current))
                overlap_lines: list[str] = []
                ot = 0
                for prev in reversed(current):
                    pt = max(1, count_tokens(prev, model=model).count)
                    if ot + pt > overlap_tokens:
                        break
                    overlap_lines.insert(0, prev)
                    ot += pt
                current = overlap_lines
                cur_tok = ot
            current.append(line)
            cur_tok += lt
        if current:
            parts.append("\n".join(current))
        return parts

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if len(sentences) <= 1:
        return [text]

    chunks: list[str] = []
    cur: list[str] = []
    cur_tok = 0
    for sent in sentences:
        st = max(1, count_tokens(sent, model=model).count)
        if cur and cur_tok + st > target_tokens:
            chunks.append(" ".join(cur))
            overlap: list[str] = []
            ot = 0
            for prev in reversed(cur):
                pt = max(1, count_tokens(prev, model=model).count)
                if ot + pt > overlap_tokens:
                    break
                overlap.insert(0, prev)
                ot += pt
            cur = overlap
            cur_tok = ot
        cur.append(sent)
        cur_tok += st
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _build_record(
    *,
    project_id: UUID,
    source: SourceSnapshot,
    level: str,
    order_index: int,
    parent_chunk_id: UUID | None,
    blocks: list[BlockSnapshot],
    content: str,
    cfg_hash: str,
    model: str | None = None,
) -> DocumentChunkRecord:
    heading = _common_heading_path(blocks)
    page_start, page_end, ts_start, ts_end, locators = _extract_range_metadata(blocks)
    tc = count_tokens(content, model=model)
    c_hash = content_sha256(content)
    chunk_id = stable_chunk_id(
        project_id=project_id,
        source_id=source.source_id,
        level=level,
        order_index=order_index,
        c_hash=c_hash,
        cfg_hash=cfg_hash,
    )
    block_ids = list(dict.fromkeys(b.block_id for b in blocks))
    chunk_type = classify_chunk_type(blocks, source.source_type)
    provenance: dict[str, Any] = {
        "source_id": str(source.source_id),
        "source_type": source.source_type,
        "display_name": source.display_name,
        "source_block_ids": [str(bid) for bid in block_ids],
        "heading_path": heading,
        "page_start": page_start,
        "page_end": page_end,
        "timestamp_start": ts_start,
        "timestamp_end": ts_end,
        "locators": locators,
    }
    if source.original_filename:
        provenance["original_filename"] = source.original_filename
    if source.source_url:
        provenance["source_url"] = source.source_url
    return DocumentChunkRecord(
        chunk_id=chunk_id,
        project_id=project_id,
        source_id=source.source_id,
        parent_chunk_id=parent_chunk_id,
        level=level,  # type: ignore[arg-type]
        chunk_type=chunk_type,
        order_index=order_index,
        content=content,
        content_hash=c_hash,
        token_count=max(1, tc.count),
        token_count_method=tc.method,
        heading_path=heading,
        source_type=source.source_type,
        source_block_ids=block_ids,
        page_start=page_start,
        page_end=page_end,
        timestamp_start=ts_start,
        timestamp_end=ts_end,
        provenance=provenance,
        metadata={
            "config_hash": cfg_hash,
            "block_types": sorted({b.block_type for b in blocks}),
        },
    )


def chunk_source(
    project_id: UUID,
    source: SourceSnapshot,
    *,
    config: ChunkingConfig | None = None,
    model: str | None = None,
) -> list[DocumentChunkRecord]:
    """Chunk a source into deterministic parent and child retrieval chunks.

    - Parent chunks group blocks under the same top heading section up to ``parent_target_tokens``.
    - Child chunks sit inside each parent, preserving block boundaries and technical structures.
    - Every child references its parent chunk and retains original
      ``source_block_ids`` and provenance.
    """
    cfg = config or ChunkingConfig()
    cfg_h = config_hash(cfg)
    ordered_blocks = [
        b for b in sorted(source.blocks, key=lambda x: x.order_index) if b.content.strip()
    ]
    if not ordered_blocks:
        return []

    overlap_tokens = max(0, int(cfg.child_target_tokens * cfg.overlap_ratio))

    # Group blocks into parent sections honoring heading boundaries and parent token budget.
    parent_groups: list[list[BlockSnapshot]] = []
    cur_group: list[BlockSnapshot] = []
    cur_tokens = 0
    cur_top_heading: str | None = None

    for block in ordered_blocks:
        btok = max(1, count_tokens(block.content, model=model).count)
        top_heading = block.heading_path[0] if block.heading_path else None
        heading_changed = (
            cur_group
            and top_heading is not None
            and cur_top_heading is not None
            and top_heading != cur_top_heading
        )
        if cur_group and (heading_changed or cur_tokens + btok > cfg.parent_target_tokens):
            parent_groups.append(cur_group)
            cur_group = []
            cur_tokens = 0
        cur_group.append(block)
        cur_tokens += btok
        if top_heading is not None:
            cur_top_heading = top_heading
    if cur_group:
        parent_groups.append(cur_group)

    records: list[DocumentChunkRecord] = []
    parent_idx = 0
    child_idx = 0
    seen_child_keys: set[tuple[str, tuple[UUID, ...]]] = set()

    for group in parent_groups:
        parent_text = "\n\n".join(_format_block_text(b) for b in group)
        parent_rec = _build_record(
            project_id=project_id,
            source=source,
            level="parent",
            order_index=parent_idx,
            parent_chunk_id=None,
            blocks=group,
            content=parent_text,
            cfg_hash=cfg_h,
            model=model,
        )
        records.append(parent_rec)
        parent_idx += 1

        # Build child chunks inside this parent group.
        # Keep atomic/short distinct blocks as individual child chunks when they are
        # under a different heading path so retrieval pins the exact source block cleanly.
        child_bucket: list[BlockSnapshot] = []
        bucket_tokens = 0
        bucket_heading: tuple[str, ...] | None = None

        def flush_bucket() -> None:
            nonlocal child_idx, child_bucket, bucket_tokens, bucket_heading
            if not child_bucket:
                return
            combined = "\n\n".join(_format_block_text(b) for b in child_bucket)
            dedup_key = (content_sha256(combined), tuple(b.block_id for b in child_bucket))
            if dedup_key not in seen_child_keys:
                seen_child_keys.add(dedup_key)
                child_rec = _build_record(
                    project_id=project_id,
                    source=source,
                    level="child",
                    order_index=child_idx,
                    parent_chunk_id=parent_rec.chunk_id,
                    blocks=child_bucket,
                    content=combined,
                    cfg_hash=cfg_h,
                    model=model,
                )
                records.append(child_rec)
                child_idx += 1
            child_bucket = []
            bucket_tokens = 0
            bucket_heading = None

        for block in group:
            btok = max(1, count_tokens(block.content, model=model).count)
            b_heading = tuple(block.heading_path)
            is_atomic = block.block_type.lower() in _ATOMIC_BLOCK_TYPES

            if btok > cfg.child_target_tokens:
                flush_bucket()
                segments = _split_long_block(
                    block,
                    target_tokens=cfg.child_target_tokens,
                    overlap_tokens=overlap_tokens,
                    model=model,
                )
                for seg in segments:
                    dedup_key = (content_sha256(seg), (block.block_id,))
                    if dedup_key in seen_child_keys:
                        continue
                    seen_child_keys.add(dedup_key)
                    child_rec = _build_record(
                        project_id=project_id,
                        source=source,
                        level="child",
                        order_index=child_idx,
                        parent_chunk_id=parent_rec.chunk_id,
                        blocks=[block],
                        content=seg,
                        cfg_hash=cfg_h,
                        model=model,
                    )
                    records.append(child_rec)
                    child_idx += 1
                continue

            heading_diff = (
                child_bucket
                and b_heading
                and bucket_heading is not None
                and b_heading != bucket_heading
            )
            if child_bucket and (
                is_atomic
                or child_bucket[-1].block_type.lower() in _ATOMIC_BLOCK_TYPES
                or heading_diff
                or bucket_tokens + btok > cfg.child_target_tokens
            ):
                flush_bucket()

            child_bucket.append(block)
            bucket_tokens += btok
            bucket_heading = b_heading

        flush_bucket()

    return records
