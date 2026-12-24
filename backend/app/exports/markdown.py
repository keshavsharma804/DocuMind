"""CanonicalDocument 1.0 -> Markdown exporter with rich-text inline formatting."""

from __future__ import annotations

from typing import Any


def _collect_citations(doc_payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = doc_payload.get("citations") or []
    if isinstance(raw, list):
        return [c for c in raw if isinstance(c, dict)]
    if isinstance(raw, dict):
        return [v for v in raw.values() if isinstance(v, dict)]
    return []


def _render_runs_md(runs: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for run in runs:
        text = str(run.get("text", ""))
        if not text:
            continue
        marks = {
            str(m.get("type")) if isinstance(m, dict) else str(m)
            for m in (run.get("marks") or [])
        }
        href = ""
        for m in (run.get("marks") or []):
            if isinstance(m, dict) and str(m.get("type")) == "link" and m.get("href"):
                href = str(m["href"])
                break
        chunk = text
        if "code" in marks:
            fence = "``" if "`" in chunk else "`"
            chunk = f"{fence}{chunk}{fence}"
        if "strike" in marks:
            chunk = f"~~{chunk}~~"
        if "bold" in marks and "italic" in marks:
            chunk = f"***{chunk}***"
        elif "bold" in marks:
            chunk = f"**{chunk}**"
        elif "italic" in marks:
            chunk = f"*{chunk}*"
        if href:
            # Only wrap non-code chunks as links; code spans are inline code already.
            if "code" not in marks:
                chunk = f"[{chunk}]({href})"
        parts.append(chunk)
    return "".join(parts)


def _render_list_items_md(
    items: Any,
    ordered: bool,
    start: int,
    indent: int = 0,
) -> list[str]:
    """Render list items (flat strings or nested dicts) as Markdown lines."""
    prefix = "    " * indent
    lines: list[str] = []
    for idx, item in enumerate(items, start=start):
        ni = _normalize_list_item(item)
        marker = f"{idx}." if ordered else "-"
        rendered_item = _render_runs_md(ni.get("runs") or []).strip() or ni.get("text", "")
        lines.append(f"{prefix}{marker} {rendered_item}")
        nested_items = ni.get("items")
        if nested_items:
            nested_ordered = ni.get("list_type") == "numbered_list"
            nested_start = ni.get("start") or 1
            nested_lines = _render_list_items_md(
                nested_items, nested_ordered, nested_start, indent=indent + 1
            )
            lines.extend(nested_lines)
    return lines


def _normalize_list_item(
    item: Any,
) -> dict[str, Any]:
    """Normalize a canonical list item to a dict with text, runs, and optional nested items."""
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


def _render_cell_content_md(cell_content: Any, indent: int = 0) -> list[str]:
    """Render canonical table cell content (paragraphs + lists) as Markdown lines."""
    normalized = _normalize_cell_content(cell_content)
    lines: list[str] = []
    prefix = "    " * indent
    for entry in normalized:
        entry_type = str(entry.get("type", "paragraph"))
        if entry_type == "paragraph":
            runs = entry.get("runs")
            text = _render_runs_md(runs).strip() if isinstance(runs, list) else ""
            if text:
                lines.append(f"{prefix}{text}")
        elif entry_type in {"bullet_list", "numbered_list"}:
            ordered = entry_type == "numbered_list"
            start = entry.get("start", 1)
            try:
                start_int = int(start)
            except (TypeError, ValueError):
                start_int = 1
            items = entry.get("items") or []
            nested_lines = _render_list_items_md(items, ordered, start_int, indent=indent + 1)
            lines.extend(nested_lines)
    return lines


def _normalize_cell_content(
    cell_content: Any,
) -> list[dict[str, Any]]:
    """Normalize a canonical table cell's content to a list of content dicts."""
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


def _render_block_md(block: dict[str, Any]) -> list[str]:
    btype = str(block.get("block_type") or "paragraph")
    meta = block.get("metadata") or {}
    lines: list[str] = []

    if btype == "paragraph":
        runs = meta.get("runs")
        text = (
            _render_runs_md(runs).strip()
            if isinstance(runs, list)
            else str(block.get("text") or "").strip()
        )
        if text:
            cites = [str(c) for c in (block.get("citation_ids") or [])]
            suffix = f" [{' '.join(cites)}]" if cites else ""
            lines.append(f"{text}{suffix}")
    elif btype == "heading":
        level = max(1, min(6, int(block.get("level") or 3)))
        runs = meta.get("runs")
        text = (
            _render_runs_md(runs).strip()
            if isinstance(runs, list)
            else str(block.get("text") or "").strip()
        )
        if text:
            lines.append(f"{'#' * level} {text}")
    elif btype in {"list", "bullet_list", "numbered_list"}:
        ordered = btype == "numbered_list" or (
            btype == "list" and bool(block.get("ordered", False))
        )
        start = max(1, int(meta.get("start") or 1))
        items = block.get("items") or []
        lines.extend(_render_list_items_md(items, ordered, start, indent=0))
    elif btype in {"code", "code_block"}:
        lang = str(block.get("language") or "")
        code = str(block.get("code") or "")
        lines.append(f"```{lang}")
        lines.append(code.rstrip("\n"))
        lines.append("```")
    elif btype == "quote":
        p_runs = meta.get("paragraph_runs")
        if isinstance(p_runs, list) and p_runs:
            for pr in p_runs:
                if isinstance(pr, list):
                    for qline in _render_runs_md(pr).splitlines() or [""]:
                        lines.append(f"> {qline}")
        else:
            for qline in str(block.get("text") or "").splitlines():
                lines.append(f"> {qline}")
    elif btype == "table":
        headers_raw = block.get("headers") or block.get("columns") or []
        rows_raw = block.get("rows") or []
        # Normalize headers: each header cell is now a list of content dicts
        headers = [
            _render_cell_content_md(hc, indent=0)
            for hc in headers_raw
        ]
        # Flatten header cell content into single strings for the header row
        header_strings = []
        for hc_lines in headers:
            header_strings.append(" ".join(hc_lines) if hc_lines else "")
        if header_strings:
            lines.append(
                "| " + " | ".join(h.replace("|", "\\|") for h in header_strings) + " |"
            )
            lines.append("| " + " | ".join("---" for _ in header_strings) + " |")
        for row in rows_raw:
            if isinstance(row, list):
                cell_strings = []
                for cell in row:
                    cell_lines = _render_cell_content_md(cell, indent=0)
                    cell_strings.append(
                        " ".join(cell_lines).replace("|", "\\|").replace("\n", " ")
                        if cell_lines
                        else ""
                    )
                lines.append("| " + " | ".join(cell_strings) + " |")
    elif btype == "callout":
        style = str(block.get("style") or "note").upper()
        text = str(block.get("text") or "").strip()
        if text:
            lines.append(f"> **{style}:** {text}")
    elif btype in {"diagram", "diagram_placeholder"}:
        title = str(block.get("title") or "Diagram")
        expr = str(block.get("expression") or block.get("description") or block.get("text") or "")
        lines.append(f"*{title}*")
        if expr:
            lines.append("```")
            lines.append(expr.rstrip("\n"))
            lines.append("```")
    else:
        text = str(block.get("text") or "").strip()
        if text:
            lines.append(text)

    return lines


def render_document_markdown(
    *,
    doc_payload: dict[str, Any],
    title: str,
    document_type: str,
    version: int,
) -> bytes:
    """Render an immutable CanonicalDocument 1.0 payload as UTF-8 Markdown."""
    out: list[str] = [
        f"# {title}",
        "",
        f"- **Document type:** {document_type}",
        f"- **Version:** v{version}",
        "",
    ]

    summary = str(doc_payload.get("summary") or doc_payload.get("executive_summary") or "").strip()
    if summary:
        out.extend(["## Executive Summary", "", summary, ""])

    sections = [s for s in (doc_payload.get("sections") or []) if isinstance(s, dict)]
    for sec in sections:
        sec_title = str(sec.get("title") or "Untitled Section")
        origin = str((sec.get("metadata") or {}).get("content_origin") or "")
        out.extend([f"## {sec_title}", ""])
        if origin == "user_edited":
            out.extend(["*Edited by user*", ""])
        blocks = [b for b in (sec.get("blocks") or []) if isinstance(b, dict)]
        if not blocks:
            out.extend(["*(No content)*", ""])
            continue
        for blk in blocks:
            rendered = _render_block_md(blk)
            if rendered:
                out.extend(rendered)
                out.append("")

        subsections = [sub for sub in (sec.get("subsections") or []) if isinstance(sub, dict)]
        for sub in subsections:
            sub_title = str(sub.get("title") or "Subsection")
            out.extend([f"### {sub_title}", ""])
            for blk in sub.get("blocks") or []:
                if isinstance(blk, dict):
                    rendered = _render_block_md(blk)
                    if rendered:
                        out.extend(rendered)
                        out.append("")

    citations = _collect_citations(doc_payload)
    if citations:
        out.extend(["## Citations & References", ""])
        for cite in citations:
            cid = str(cite.get("citation_id") or "")
            locator = str(cite.get("locator") or "")
            excerpt = str(cite.get("excerpt") or "").replace("\n", " ").strip()
            detail = " — ".join(p for p in (locator, excerpt[:200]) if p)
            out.append(f"- `{cid}`: {detail}" if detail else f"- `{cid}`")
        out.append("")

    return "\n".join(out).encode("utf-8")
