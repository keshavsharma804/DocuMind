"""Strict, HTML-free Tiptap JSON <-> CanonicalDocument 1.0 rich-text codec.

Supported nodes:
- Root: ``doc``
- Blocks: ``paragraph``, ``bulletList``, ``orderedList``, ``listItem``, ``codeBlock``,
  ``heading`` (level 1-6), ``blockquote``, ``table``, ``tableRow``, ``tableHeader``,
  ``tableCell``
- Inline: ``text``, ``hardBreak``
- Marks: ``bold``, ``italic``, ``code`` (inline code), ``link`` (with href), ``strike``

Any unsupported node/mark type or HTML injection payload is rejected by Pydantic validation.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AllowedMarkType = Literal["bold", "italic", "code", "link", "strike"]
_MAX_BLOCKS = 200
_MAX_LIST_ITEMS = 100
_MAX_INLINE_NODES = 500
_MAX_TEXT_LEN = 20_000
_MAX_TABLE_ROWS = 50
_MAX_TABLE_COLS = 20

_ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}


def _is_safe_url(url: str) -> bool:
    """Return True only for http/https/mailto URLs with no javascript/data scheme."""
    try:
        from urllib.parse import urlparse

        parsed = urlparse(url.strip())
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    if scheme not in _ALLOWED_URL_SCHEMES:
        return False
    if not parsed.netloc and scheme in {"http", "https"}:
        return False
    return True


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RichMarkAttrs(_Strict):
    href: str | None = Field(default=None, max_length=2048)


class RichMark(_Strict):
    type: AllowedMarkType
    attrs: RichMarkAttrs | None = None

    @model_validator(mode="after")
    def validate_link_attrs(self) -> RichMark:
        if self.type == "link":
            href = (self.attrs and self.attrs.href) or None
            if not href or not _is_safe_url(href):
                raise ValueError("link marks require a valid http/https/mailto href")
        elif self.attrs is not None and self.attrs.href is not None:
            raise ValueError("only link marks may carry an href attribute")
        return self


class RichInlineNode(_Strict):
    type: Literal["text", "hardBreak"]
    text: str | None = Field(default=None, max_length=_MAX_TEXT_LEN)
    marks: list[RichMark] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def validate_inline(self) -> RichInlineNode:
        if self.type == "text" and self.text is None:
            raise ValueError("text nodes must include a 'text' string.")
        if self.type == "hardBreak" and self.text is not None:
            raise ValueError("hardBreak nodes cannot include 'text'.")
        seen: set[str] = set()
        for m in self.marks:
            if m.type in seen:
                raise ValueError(f"Duplicate mark '{m.type}' on text node.")
            seen.add(m.type)
        return self


class RichParagraphAttrs(_Strict):
    pass


class RichCodeBlockAttrs(_Strict):
    language: str | None = Field(default=None, max_length=30)


class RichHeadingAttrs(_Strict):
    level: int = Field(default=2, ge=1, le=6)


class RichParagraphNode(_Strict):
    type: Literal["paragraph"] = "paragraph"
    content: list[RichInlineNode] = Field(default_factory=list, max_length=_MAX_INLINE_NODES)


class RichListItemNode(_Strict):
    type: Literal["listItem"] = "listItem"
    # Nested lists: a list item may contain paragraphs OR nested lists.
    content: list[
        RichParagraphNode | RichBulletListNode | RichOrderedListNode
    ] = Field(min_length=1, max_length=_MAX_LIST_ITEMS)


class RichBulletListNode(_Strict):
    type: Literal["bulletList"] = "bulletList"
    content: list[RichListItemNode] = Field(min_length=1, max_length=_MAX_LIST_ITEMS)


class RichOrderedListAttrs(_Strict):
    start: int | None = Field(default=1, ge=1)


class RichOrderedListNode(_Strict):
    type: Literal["orderedList"] = "orderedList"
    attrs: RichOrderedListAttrs | None = None
    content: list[RichListItemNode] = Field(min_length=1, max_length=_MAX_LIST_ITEMS)


class RichCodeBlockNode(_Strict):
    type: Literal["codeBlock"] = "codeBlock"
    attrs: RichCodeBlockAttrs | None = None
    content: list[RichInlineNode] = Field(default_factory=list, max_length=_MAX_INLINE_NODES)


class RichHeadingNode(_Strict):
    type: Literal["heading"] = "heading"
    attrs: RichHeadingAttrs = Field(default_factory=RichHeadingAttrs)
    content: list[RichInlineNode] = Field(default_factory=list, max_length=_MAX_INLINE_NODES)


class RichBlockquoteNode(_Strict):
    type: Literal["blockquote"] = "blockquote"
    content: list[RichParagraphNode] = Field(min_length=1, max_length=_MAX_LIST_ITEMS)


# --- Table nodes ---


class RichTableCellAttrs(_Strict):
    header: bool = False
    colspan: int | None = Field(default=None, ge=1, le=_MAX_TABLE_COLS)
    rowspan: int | None = Field(default=None, ge=1, le=_MAX_TABLE_ROWS)


class RichTableCellNode(_Strict):
    type: Literal["tableCell"] = "tableCell"
    attrs: RichTableCellAttrs | None = None
    # A table cell may contain paragraphs and/or nested lists.
    content: list[
        RichParagraphNode | RichBulletListNode | RichOrderedListNode
    ] = Field(min_length=1, max_length=_MAX_LIST_ITEMS)


class RichTableRowNode(_Strict):
    type: Literal["tableRow"] = "tableRow"
    content: list[RichTableCellNode] = Field(min_length=1, max_length=_MAX_TABLE_COLS)


class RichTableHeaderNode(_Strict):
    type: Literal["tableHeader"] = "tableHeader"
    content: list[RichTableCellNode] = Field(min_length=1, max_length=_MAX_TABLE_COLS)


class RichTableNode(_Strict):
    type: Literal["table"] = "table"
    content: list[RichTableRowNode | RichTableHeaderNode] = Field(
        min_length=1, max_length=_MAX_TABLE_ROWS
    )


RichBlockNode = (
    RichParagraphNode
    | RichBulletListNode
    | RichOrderedListNode
    | RichCodeBlockNode
    | RichHeadingNode
    | RichBlockquoteNode
    | RichTableNode
)


class RichDocument(_Strict):
    type: Literal["doc"] = "doc"
    content: list[RichBlockNode] = Field(default_factory=list, max_length=_MAX_BLOCKS)


def _inline_to_runs(nodes: list[RichInlineNode]) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for node in nodes:
        if node.type == "hardBreak":
            runs.append({"text": "\n", "marks": []})
        else:
            marks: list[dict[str, Any]] = []
            for m in node.marks:
                entry: dict[str, Any] = {"type": m.type}
                if m.type == "link" and m.attrs and m.attrs.href:
                    entry["href"] = m.attrs.href
                marks.append(entry)
            runs.append(
                {
                    "text": node.text or "",
                    "marks": marks,
                }
            )
    return runs


def _runs_to_text(runs: list[dict[str, Any]]) -> str:
    return "".join(str(r.get("text", "")) for r in runs)


def _mark_from_entry(entry: dict[str, Any]) -> dict[str, Any]:
    mtype = str(entry.get("type", ""))
    mark: dict[str, Any] = {"type": mtype}
    if mtype == "link" and entry.get("href"):
        mark["attrs"] = {"href": str(entry["href"])}
    return mark


def _mark_types(marks: list[dict[str, Any]] | None) -> set[str]:
    """Extract the set of mark type strings from a list of mark dicts."""
    types: set[str] = set()
    for m in marks or []:
        if isinstance(m, dict):
            t = str(m.get("type", ""))
            if t:
                types.add(t)
        elif isinstance(m, str):
            types.add(m)
    return types


def _mark_href(marks: list[dict[str, Any]] | None) -> str | None:
    """Extract the href from the first link mark, if any."""
    for m in marks or []:
        if isinstance(m, dict) and str(m.get("type")) == "link" and m.get("href"):
            return str(m["href"])
    return None


def _runs_to_tiptap_inline(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for run in runs:
        text = str(run.get("text", ""))
        mark_types = _mark_types(run.get("marks"))
        hrefs: list[str] = []
        for m in (run.get("marks") or []):
            if isinstance(m, dict) and str(m.get("type")) == "link" and m.get("href"):
                hrefs.append(str(m["href"]))
        if text == "\n" and not mark_types and not hrefs:
            nodes.append({"type": "hardBreak"})
            continue
        if not text and not mark_types and not hrefs:
            continue
        entry: dict[str, Any] = {"type": "text", "text": text}
        if mark_types:
            entry["marks"] = [_mark_from_entry({"type": m}) for m in sorted(mark_types)]
        if hrefs:
            # attach href to the link mark if present
            link_marks = [mm for mm in entry.get("marks", []) if str(mm.get("type")) == "link"]
            for idx, mm in enumerate(link_marks):
                if idx < len(hrefs):
                    mm["attrs"] = {"href": hrefs[idx]}
        nodes.append(entry)
    return nodes


def _text_to_tiptap_inline(text: str) -> list[dict[str, Any]]:
    if not text:
        return []
    parts = text.split("\n")
    nodes: list[dict[str, Any]] = []
    for idx, part in enumerate(parts):
        if idx > 0:
            nodes.append({"type": "hardBreak"})
        if part:
            nodes.append({"type": "text", "text": part})
    return nodes


def tiptap_doc_to_plain_text(rich_doc: RichDocument) -> str:
    """Flatten a validated RichDocument into readable plain text for revision history/diffs."""
    parts: list[str] = []
    for block in rich_doc.content:
        if isinstance(block, RichParagraphNode):
            parts.append(_runs_to_text(_inline_to_runs(block.content)))
        elif isinstance(block, RichHeadingNode):
            parts.append(_runs_to_text(_inline_to_runs(block.content)))
        elif isinstance(block, RichCodeBlockNode):
            parts.append(_runs_to_text(_inline_to_runs(block.content)))
        elif isinstance(block, RichBlockquoteNode):
            q_lines = [_runs_to_text(_inline_to_runs(p.content)) for p in block.content]
            parts.append("\n".join(f"> {line}" for line in q_lines))
        elif isinstance(block, RichBulletListNode):
            for item in block.content:
                item_text = _list_item_plain_text(item, indent=0)
                parts.append(f"- {item_text}")
        elif isinstance(block, RichOrderedListNode):
            start = block.attrs.start if block.attrs and block.attrs.start else 1
            for idx, item in enumerate(block.content, start=start):
                item_text = _list_item_plain_text(item, indent=0)
                parts.append(f"{idx}. {item_text}")
        elif isinstance(block, RichTableNode):
            for row in block.content:
                cells = []
                for cell in row.content:
                    cell_parts: list[str] = []
                    for c in cell.content:
                        if isinstance(c, RichParagraphNode):
                            cell_parts.append(_runs_to_text(_inline_to_runs(c.content)))
                        elif isinstance(c, RichBulletListNode):
                            for item in c.content:
                                cell_parts.append(f"- {_list_item_plain_text(item, indent=0)}")
                        elif isinstance(c, RichOrderedListNode):
                            c_start = c.attrs.start if c.attrs and c.attrs.start else 1
                            for idx, item in enumerate(c.content, start=c_start):
                                cell_parts.append(f"{idx}. {_list_item_plain_text(item, indent=0)}")
                    cells.append(" ".join(cell_parts))
                parts.append(" | ".join(cells))
    return "\n\n".join(p for p in parts if p != "").strip()


def _list_item_plain_text(item: RichListItemNode, indent: int = 0) -> str:
    """Render a list item (and any nested lists) as plain text with indentation."""
    lines: list[str] = []
    for p_idx, p in enumerate(item.content):
        if p_idx > 0:
            lines.append("")
        if isinstance(p, RichParagraphNode):
            text = _runs_to_text(_inline_to_runs(p.content))
            prefix = "    " * indent
            lines.append(f"{prefix}{text}")
        elif isinstance(p, (RichBulletListNode, RichOrderedListNode)):
            for sub_item in p.content:
                sub_text = _list_item_plain_text(sub_item, indent=indent + 1)
                marker = "- " if isinstance(p, RichBulletListNode) else "1. "
                prefix = "    " * (indent + 1)
                lines.append(f"{prefix}{marker}{sub_text}")
    return "\n".join(lines)


def _normalize_list_item(
    item: Any,
) -> dict[str, Any]:
    """Normalize a canonical list item to a dict with text, runs, and optional nested items.

    Backward compatible: accepts a plain string (existing canonical data) or a dict.
    Additive B2.1 fields: optional ``list_type`` ("bullet_list" | "numbered_list") and ``start``.
    """
    if isinstance(item, str):
        return {"text": item, "runs": [], "items": None, "list_type": None, "start": None}
    if isinstance(item, dict):
        text = str(item.get("text", ""))
        runs = item.get("runs")
        if not isinstance(runs, list):
            runs = []
        nested = item.get("items")
        if nested is not None and not isinstance(nested, list):
            nested = None
        list_type = item.get("list_type")
        if list_type not in {"bullet_list", "numbered_list"}:
            list_type = None
        start = item.get("start")
        try:
            start_val = int(start) if start is not None and int(start) >= 1 else None
        except (TypeError, ValueError):
            start_val = None
        return {
            "text": text,
            "runs": runs,
            "items": nested,
            "list_type": list_type,
            "start": start_val,
        }
    return {"text": str(item), "runs": [], "items": None, "list_type": None, "start": None}


def tiptap_doc_to_canonical_blocks(
    rich_doc: RichDocument,
    *,
    preserved_evidence: list[dict[str, Any]],
    preserved_citations: list[str],
    existing_blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Convert validated Tiptap JSON into CanonicalDocument 1.0 blocks preserving formatting."""
    all_ev: list[dict[str, Any]] = list(preserved_evidence)
    seen_ev = {(str(e.get("source_id")), str(e.get("block_id"))) for e in all_ev}
    all_cites: list[str] = list(dict.fromkeys(preserved_citations))

    for blk in existing_blocks:
        for ev in blk.get("evidence_refs") or []:
            if isinstance(ev, dict):
                key = (str(ev.get("source_id")), str(ev.get("block_id")))
                if key not in seen_ev:
                    seen_ev.add(key)
                    all_ev.append(ev)
        for cid in blk.get("citation_ids") or []:
            s = str(cid)
            if s not in all_cites:
                all_cites.append(s)

    blocks: list[dict[str, Any]] = []
    for idx, node in enumerate(rich_doc.content):
        is_first = idx == 0
        ev_refs = all_ev if is_first else []
        cite_ids = all_cites if is_first else []

        if isinstance(node, RichParagraphNode):
            runs = _inline_to_runs(node.content)
            text = _runs_to_text(runs)
            meta: dict[str, Any] = {"content_origin": "user_edited", "runs": runs}
            if not text:
                meta["empty_paragraph"] = True
            blocks.append(
                {
                    "block_type": "paragraph",
                    "text": text,
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": meta,
                }
            )
        elif isinstance(node, RichHeadingNode):
            runs = _inline_to_runs(node.content)
            blocks.append(
                {
                    "block_type": "heading",
                    "text": _runs_to_text(runs),
                    "level": int(node.attrs.level),
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": {"content_origin": "user_edited", "runs": runs},
                }
            )
        elif isinstance(node, RichBulletListNode):
            items, item_runs = _list_items_to_runs(node.content)
            blocks.append(
                {
                    "block_type": "bullet_list",
                    "items": items,
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": {"content_origin": "user_edited", "item_runs": item_runs},
                }
            )
        elif isinstance(node, RichOrderedListNode):
            items, item_runs = _list_items_to_runs(node.content)
            start = int(node.attrs.start) if node.attrs and node.attrs.start else 1
            blocks.append(
                {
                    "block_type": "numbered_list",
                    "items": items,
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": {
                        "content_origin": "user_edited",
                        "start": start,
                        "item_runs": item_runs,
                    },
                }
            )
        elif isinstance(node, RichCodeBlockNode):
            code = _runs_to_text(_inline_to_runs(node.content))
            lang = node.attrs.language if node.attrs else None
            blocks.append(
                {
                    "block_type": "code_block",
                    "code": code,
                    "language": lang,
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": {"content_origin": "user_edited"},
                }
            )
        elif isinstance(node, RichBlockquoteNode):
            para_runs = [_inline_to_runs(p.content) for p in node.content]
            text = "\n\n".join(_runs_to_text(r) for r in para_runs)
            blocks.append(
                {
                    "block_type": "quote",
                    "text": text,
                    "provenance_kind": "user_input",
                    "evidence_refs": ev_refs,
                    "citation_ids": cite_ids,
                    "metadata": {"content_origin": "user_edited", "paragraph_runs": para_runs},
                }
            )
        elif isinstance(node, RichTableNode):
            table_blocks = _table_to_canonical(node, ev_refs, cite_ids)
            blocks.extend(table_blocks)

    if not blocks:
        blocks.append(
            {
                "block_type": "paragraph",
                "text": "",
                "provenance_kind": "user_input",
                "evidence_refs": all_ev,
                "citation_ids": all_cites,
                "metadata": {"content_origin": "user_edited", "empty_paragraph": True, "runs": []},
            }
        )
    return blocks


def _list_items_to_runs(
    items: list[RichListItemNode],
) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]]]:
    """Convert list items to (item dicts, runs) supporting nested lists.

    Each item dict has keys:
    - text (str)
    - runs (list)
    - items (list[dict] | None)
    - list_type ("bullet_list" | "numbered_list" | None) — additive B2.1 field
    - start (int | None) — additive B2.1 field for ordered nested lists
    Backward compatible: existing canonical data with flat string items or dicts
    without list_type is normalized by _normalize_list_item on read.
    """
    item_dicts: list[dict[str, Any]] = []
    runs_list: list[list[dict[str, Any]]] = []
    for item in items:
        merged_runs: list[dict[str, Any]] = []
        nested_items: list[dict[str, Any]] | None = None
        nested_list_type: str | None = None
        nested_start: int | None = None
        for p_idx, p in enumerate(item.content):
            if isinstance(p, RichParagraphNode):
                if p_idx > 0 and merged_runs:
                    merged_runs.append({"text": "\n", "marks": []})
                merged_runs.extend(_inline_to_runs(p.content))
            elif isinstance(p, RichBulletListNode):
                sub_items, _ = _list_items_to_runs(p.content)
                if nested_items is None:
                    nested_items = sub_items
                    nested_list_type = "bullet_list"
                else:
                    nested_items.extend(sub_items)
            elif isinstance(p, RichOrderedListNode):
                sub_items, _ = _list_items_to_runs(p.content)
                p_start = int(p.attrs.start) if p.attrs and p.attrs.start else 1
                if nested_items is None:
                    nested_items = sub_items
                    nested_list_type = "numbered_list"
                    if p_start > 1:
                        nested_start = p_start
                else:
                    nested_items.extend(sub_items)
        text_items_part = _runs_to_text(merged_runs)
        entry: dict[str, Any] = {
            "text": text_items_part,
            "runs": merged_runs,
            "items": nested_items,
        }
        if nested_list_type is not None:
            entry["list_type"] = nested_list_type
        if nested_start is not None:
            entry["start"] = nested_start
        item_dicts.append(entry)
        runs_list.append(merged_runs)
    return item_dicts, runs_list


def _cell_content_to_canonical(
    cell: RichTableCellNode,
) -> list[dict[str, Any]]:
    """Convert a table cell's content to a canonical representation.

    Each entry is either a paragraph dict {"type": "paragraph", "runs": [...]}
    or a nested list dict {"type": "bullet_list"|"numbered_list", "items": [...]}.
    """
    canonical: list[dict[str, Any]] = []
    for p in cell.content:
        if isinstance(p, RichParagraphNode):
            runs = _inline_to_runs(p.content)
            canonical.append({"type": "paragraph", "runs": runs})
        elif isinstance(p, RichBulletListNode):
            items, _ = _list_items_to_runs(p.content)
            canonical.append(
                {"type": "bullet_list", "items": items}
            )
        elif isinstance(p, RichOrderedListNode):
            items, _ = _list_items_to_runs(p.content)
            start = int(p.attrs.start) if p.attrs and p.attrs.start else 1
            canonical.append(
                {"type": "numbered_list", "items": items, "start": start}
            )
    return canonical


def _table_to_canonical(
    node: RichTableNode,
    ev_refs: list[dict[str, Any]],
    cite_ids: list[str],
) -> list[dict[str, Any]]:
    """Convert a Tiptap table node into CanonicalDocument table blocks."""
    headers: list[list[dict[str, Any]]] = []
    rows: list[list[list[dict[str, Any]]]] = []
    for row in node.content:
        if isinstance(row, RichTableHeaderNode):
            headers = [_cell_content_to_canonical(cell) for cell in row.content]
        elif isinstance(row, RichTableRowNode):
            rows.append([_cell_content_to_canonical(cell) for cell in row.content])
    meta: dict[str, Any] = {"content_origin": "user_edited"}
    return [
        {
            "block_type": "table",
            "headers": headers,
            "rows": rows,
            "provenance_kind": "user_input",
            "evidence_refs": ev_refs,
            "citation_ids": cite_ids,
            "metadata": meta,
        }
    ]


def _normalize_cell_content(
    cell_content: Any,
) -> list[dict[str, Any]]:
    """Normalize a canonical table cell's content to a list of content dicts.

    Backward compatible: accepts flat string lists (existing canonical data)
    and wraps them as paragraph dicts.
    """
    if isinstance(cell_content, str):
        return [{"type": "paragraph", "runs": _text_to_tiptap_runs(cell_content)}]
    if isinstance(cell_content, list):
        normalized: list[dict[str, Any]] = []
        for entry in cell_content:
            if isinstance(entry, str):
                normalized.append(
                    {"type": "paragraph", "runs": _text_to_tiptap_runs(entry)}
                )
            elif isinstance(entry, dict):
                normalized.append(entry)
        return normalized
    return [{"type": "paragraph", "runs": []}]


def _text_to_tiptap_runs(text: str) -> list[dict[str, Any]]:
    """Convert plain text to a single run dict."""
    if not text:
        return []
    return [{"text": text, "marks": []}]


def _items_to_tiptap_list_node(
    raw_items: list[Any],
    *,
    ordered: bool,
    start: int = 1,
    item_runs: list[Any] | None = None,
) -> dict[str, Any] | None:
    """Recursively build a valid Tiptap bulletList/orderedList node from canonical items."""
    list_items: list[dict[str, Any]] = []
    for idx, raw_item in enumerate(raw_items):
        item = _normalize_list_item(raw_item)
        if item_runs and idx < len(item_runs) and isinstance(item_runs[idx], list):
            inline = _runs_to_tiptap_inline(item_runs[idx])
        elif item.get("runs"):
            inline = _runs_to_tiptap_inline(item["runs"])
        else:
            inline = _text_to_tiptap_inline(item.get("text") or "")
        p_node: dict[str, Any] = {"type": "paragraph"}
        if inline:
            p_node["content"] = inline
        item_content: list[dict[str, Any]] = [p_node]

        nested_items = item.get("items")
        if nested_items:
            nested_ordered = item.get("list_type") == "numbered_list"
            nested_start = int(item.get("start") or 1)
            nested_list_node = _items_to_tiptap_list_node(
                nested_items,
                ordered=nested_ordered,
                start=nested_start,
            )
            if nested_list_node is not None:
                item_content.append(nested_list_node)

        list_items.append({"type": "listItem", "content": item_content})

    if not list_items:
        return None
    list_node: dict[str, Any] = {
        "type": "orderedList" if ordered else "bulletList",
        "content": list_items,
    }
    if ordered and start > 1:
        list_node["attrs"] = {"start": start}
    return list_node


def blocks_to_tiptap_doc(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """Reconstruct valid Tiptap JSON from CanonicalDocument 1.0 blocks (plain or rich)."""
    content: list[dict[str, Any]] = []
    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("block_type") or "paragraph")
        meta = blk.get("metadata") or {}

        if btype == "paragraph":
            runs = meta.get("runs")
            if isinstance(runs, list):
                inline = _runs_to_tiptap_inline(runs)
            else:
                inline = _text_to_tiptap_inline(str(blk.get("text") or ""))
            node: dict[str, Any] = {"type": "paragraph"}
            if inline:
                node["content"] = inline
            content.append(node)
        elif btype == "heading":
            level = int(blk.get("level") or 2)
            level = max(1, min(6, level))
            runs = meta.get("runs")
            inline = (
                _runs_to_tiptap_inline(runs)
                if isinstance(runs, list)
                else _text_to_tiptap_inline(str(blk.get("text") or ""))
            )
            node = {"type": "heading", "attrs": {"level": level}}
            if inline:
                node["content"] = inline
            content.append(node)
        elif btype in {"bullet_list", "numbered_list", "list"}:
            ordered = btype == "numbered_list" or (btype == "list" and bool(blk.get("ordered")))
            raw_items = blk.get("items") or []
            item_runs = meta.get("item_runs") if isinstance(meta.get("item_runs"), list) else None
            start = int(meta.get("start") or blk.get("start") or 1)
            list_node = _items_to_tiptap_list_node(
                raw_items,
                ordered=ordered,
                start=start,
                item_runs=item_runs,
            )
            if list_node is not None:
                content.append(list_node)
        elif btype in {"code_block", "code"}:
            code = str(blk.get("code") or "")
            lang = blk.get("language")
            cb_node: dict[str, Any] = {"type": "codeBlock"}
            if lang:
                cb_node["attrs"] = {"language": str(lang)}
            if code:
                cb_node["content"] = [{"type": "text", "text": code}]
            content.append(cb_node)
        elif btype == "quote":
            p_runs = meta.get("paragraph_runs")
            q_paras: list[dict[str, Any]] = []
            if isinstance(p_runs, list) and p_runs:
                for pr in p_runs:
                    inline = _runs_to_tiptap_inline(pr) if isinstance(pr, list) else []
                    pn: dict[str, Any] = {"type": "paragraph"}
                    if inline:
                        pn["content"] = inline
                    q_paras.append(pn)
            else:
                text = str(blk.get("text") or "")
                for chunk in text.split("\n\n"):
                    inline = _text_to_tiptap_inline(chunk)
                    pn = {"type": "paragraph"}
                    if inline:
                        pn["content"] = inline
                    q_paras.append(pn)
            content.append({"type": "blockquote", "content": q_paras or [{"type": "paragraph"}]})
        elif btype == "callout":
            label = str(blk.get("style") or "note").upper()
            text = str(blk.get("text") or "")
            inline = [{"type": "text", "text": f"{label}: ", "marks": [{"type": "bold"}]}]
            inline.extend(_text_to_tiptap_inline(text))
            content.append({"type": "paragraph", "content": inline})
        elif btype == "table":
            content.append(_canonical_table_to_tiptap(blk))

    if not content:
        content.append({"type": "paragraph"})
    return {"type": "doc", "content": content}


def _canonical_cell_content_to_tiptap(
    cell_content: Any,
) -> list[dict[str, Any]]:
    """Convert canonical table cell content to Tiptap JSON content nodes.

    Backward compatible: accepts flat string lists (existing canonical data)
    and wraps them as paragraphs.
    """
    normalized = _normalize_cell_content(cell_content)
    tiptap_content: list[dict[str, Any]] = []
    for entry in normalized:
        entry_type = str(entry.get("type", "paragraph"))
        if entry_type == "paragraph":
            runs = entry.get("runs")
            inline = _runs_to_tiptap_inline(runs) if isinstance(runs, list) else []
            p_node: dict[str, Any] = {"type": "paragraph"}
            if inline:
                p_node["content"] = inline
            tiptap_content.append(p_node)
        elif entry_type in {"bullet_list", "numbered_list"}:
            ordered = entry_type == "numbered_list"
            raw_items = entry.get("items") or []
            start = entry.get("start")
            try:
                start_int = int(start) if start else 1
            except (TypeError, ValueError):
                start_int = 1
            list_node = _items_to_tiptap_list_node(
                raw_items,
                ordered=ordered,
                start=start_int,
            )
            if list_node is not None:
                tiptap_content.append(list_node)
    return tiptap_content


def _canonical_table_to_tiptap(blk: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct a Tiptap table node from a CanonicalDocument table block."""
    headers_raw = blk.get("headers") or blk.get("columns") or []
    rows_raw = blk.get("rows") or []
    table_content: list[dict[str, Any]] = []
    if headers_raw:
        header_cells = []
        for header_cell in headers_raw:
            cell_content = _canonical_cell_content_to_tiptap(header_cell)
            header_cells.append(
                {
                    "type": "tableCell",
                    "attrs": {"header": True},
                    "content": cell_content,
                }
            )
        table_content.append({"type": "tableHeader", "content": header_cells})
    for row in rows_raw:
        if isinstance(row, list):
            cells = []
            for cell in row:
                cell_content = _canonical_cell_content_to_tiptap(cell)
                cells.append(
                    {
                        "type": "tableCell",
                        "content": cell_content,
                    }
                )
            table_content.append({"type": "tableRow", "content": cells})
    return {"type": "table", "content": table_content}
