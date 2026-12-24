"""CanonicalDocument 1.0 -> DOCX exporter with rich-text inline formatting."""

from __future__ import annotations

import io
from typing import Any

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


def _collect_citations(doc_payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = doc_payload.get("citations") or []
    if isinstance(raw, list):
        return [c for c in raw if isinstance(c, dict)]
    if isinstance(raw, dict):
        return [v for v in raw.values() if isinstance(v, dict)]
    return []


def _add_hyperlink(paragraph: Any, text: str, url: str) -> None:
    """Add a hyperlink to a paragraph using python-docx XML."""
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    run_props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "2F6248")
    run_props.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    run_props.append(underline)
    run.append(run_props)
    run_text = OxmlElement("w:t")
    run_text.text = text
    run.append(run_text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _append_runs_docx(para: Any, runs: list[dict[str, Any]]) -> None:
    for run_spec in runs:
        text = str(run_spec.get("text", ""))
        if not text:
            continue
        marks = {
            str(m.get("type")) if isinstance(m, dict) else str(m)
            for m in (run_spec.get("marks") or [])
        }
        href = ""
        for m in (run_spec.get("marks") or []):
            if isinstance(m, dict) and str(m.get("type")) == "link" and m.get("href"):
                href = str(m["href"])
                break
        if href:
            _add_hyperlink(para, text, href)
            continue
        run = para.add_run(text)
        if "bold" in marks:
            run.bold = True
        if "italic" in marks:
            run.italic = True
        if "code" in marks:
            run.font.name = "Courier New"
            run.font.size = Pt(9.5)
        if "strike" in marks:
            run.font.strike = True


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


def _normalize_cell_content(
    cell_content: Any,
) -> list[dict[str, Any]]:
    """Normalize a canonical table cell's content to a list of content dicts."""
    if isinstance(cell_content, str):
        return [{"type": "paragraph", "runs": [{"text": cell_content, "marks": []}]}]
    if isinstance(cell_content, list):
        normalized: list[dict[str, Any]] = []
        for entry in cell_content:
            if isinstance(entry, str):
                normalized.append(
                    {"type": "paragraph", "runs": [{"text": entry, "marks": []}]}
                )
            elif isinstance(entry, dict):
                normalized.append(entry)
        return normalized
    return [{"type": "paragraph", "runs": []}]


def _render_list_items_docx(
    container: Any,
    items: Any,
    ordered: bool,
    start: int,
    indent_level: int = 0,
    *,
    use_first_para: bool = False,
) -> bool:
    """Render list items (flat strings or nested dicts) as DOCX paragraphs inside container.

    Returns True if at least one paragraph was consumed/added.
    """
    style_name = "List Number" if ordered else "List Bullet"
    first_used = False
    for idx, item in enumerate(items, start=start):
        ni = _normalize_list_item(item)
        if (
            use_first_para
            and not first_used
            and hasattr(container, "paragraphs")
            and container.paragraphs
        ):
            para = container.paragraphs[0]
            try:
                para.style = style_name
            except Exception:
                pass
            first_used = True
        else:
            para = container.add_paragraph(style=style_name)
        if indent_level > 0:
            para.paragraph_format.left_indent = Pt(18 * (indent_level + 1))
        runs = ni.get("runs") or []
        if runs:
            _append_runs_docx(para, runs)
        elif ni.get("text"):
            para.add_run(ni["text"])
        nested_items = ni.get("items")
        if nested_items:
            nested_ordered = ni.get("list_type") == "numbered_list"
            nested_start = ni.get("start") or 1
            _render_list_items_docx(
                container,
                nested_items,
                nested_ordered,
                nested_start,
                indent_level=indent_level + 1,
            )
    return bool(items)


def _render_cell_content_docx(
    doc: Document,
    cell_content: Any,
) -> None:
    """Render canonical table cell content (paragraphs + lists) into a DOCX cell."""
    normalized = _normalize_cell_content(cell_content)
    first = True
    for entry in normalized:
        entry_type = str(entry.get("type", "paragraph"))
        if entry_type == "paragraph":
            runs = entry.get("runs")
            if first:
                para = doc.paragraphs[-1] if doc.paragraphs else doc.add_paragraph()
                first = False
            else:
                para = doc.add_paragraph()
            if isinstance(runs, list):
                _append_runs_docx(para, runs)
        elif entry_type in {"bullet_list", "numbered_list"}:
            ordered = entry_type == "numbered_list"
            start = entry.get("start", 1)
            try:
                start_int = int(start)
            except (TypeError, ValueError):
                start_int = 1
            items = entry.get("items") or []
            _render_list_items_docx(doc, items, ordered, start_int, indent_level=0)


def _add_block_docx(doc: Document, block: dict[str, Any]) -> None:
    btype = str(block.get("block_type") or "paragraph")
    meta = block.get("metadata") or {}

    if btype == "paragraph":
        runs = meta.get("runs")
        cites = [str(c) for c in (block.get("citation_ids") or [])]
        if isinstance(runs, list):
            if not any(str(r.get("text", "")).strip() for r in runs) and not cites:
                return
            para = doc.add_paragraph()
            _append_runs_docx(para, runs)
            if cites:
                para.add_run(f" [{' '.join(cites)}]")
        else:
            text = str(block.get("text") or "").strip()
            if text:
                if cites:
                    text = f"{text} [{' '.join(cites)}]"
                doc.add_paragraph(text)
    elif btype == "heading":
        level = max(1, min(6, int(block.get("level") or 2)))
        runs = meta.get("runs")
        if isinstance(runs, list):
            para = doc.add_heading("", level=level)
            _append_runs_docx(para, runs)
        else:
            doc.add_heading(str(block.get("text") or ""), level=level)
    elif btype in {"list", "bullet_list", "numbered_list"}:
        ordered = btype == "numbered_list" or (
            btype == "list" and bool(block.get("ordered", False))
        )
        items = block.get("items") or []
        _render_list_items_docx(
            doc,
            items,
            ordered,
            max(1, int(block.get("start") or 1)),
            indent_level=0,
        )
    elif btype in {"code", "code_block"}:
        code = str(block.get("code") or "")
        para = doc.add_paragraph()
        run = para.add_run(code.rstrip("\n"))
        run.font.name = "Courier New"
        run.font.size = Pt(9)
    elif btype == "quote":
        p_runs = meta.get("paragraph_runs")
        if isinstance(p_runs, list) and p_runs:
            for pr in p_runs:
                if isinstance(pr, list):
                    para = doc.add_paragraph()
                    para.paragraph_format.left_indent = Pt(18)
                    _append_runs_docx(para, pr)
        else:
            text = str(block.get("text") or "").strip()
            if text:
                para = doc.add_paragraph(text)
                para.paragraph_format.left_indent = Pt(18)
    elif btype == "table":
        headers_raw = block.get("headers") or block.get("columns") or []
        rows_raw = [r for r in (block.get("rows") or []) if isinstance(r, list)]
        col_count = max(
            len(headers_raw),
            max((len(r) for r in rows_raw), default=0),
        )
        if col_count == 0:
            return
        table = doc.add_table(rows=0, cols=col_count)
        table.style = "Table Grid"

        def _fill_cell(cell: Any, cell_content: Any) -> None:
            """Fill a DOCX table cell with canonical content (paragraphs + lists)."""
            normalized = _normalize_cell_content(cell_content)
            first = True
            for entry in normalized:
                entry_type = str(entry.get("type", "paragraph"))
                if entry_type == "paragraph":
                    runs = entry.get("runs")
                    if first:
                        para = cell.paragraphs[0]
                        first = False
                    else:
                        para = cell.add_paragraph()
                    if isinstance(runs, list):
                        _append_runs_docx(para, runs)
                elif entry_type in {"bullet_list", "numbered_list"}:
                    ordered = entry_type == "numbered_list"
                    start = entry.get("start", 1)
                    try:
                        start_int = int(start)
                    except (TypeError, ValueError):
                        start_int = 1
                    items = entry.get("items") or []
                    used = _render_list_items_docx(
                        cell,
                        items,
                        ordered,
                        start_int,
                        indent_level=0,
                        use_first_para=first,
                    )
                    if used:
                        first = False

        if headers_raw:
            hdr_cells = table.add_row().cells
            for idx, hc in enumerate(headers_raw[:col_count]):
                _fill_cell(hdr_cells[idx], hc)
                for p in hdr_cells[idx].paragraphs:
                    for run in p.runs:
                        run.bold = True
        for row in rows_raw:
            cells = table.add_row().cells
            for idx, cell in enumerate(cells[:col_count]):
                cell_content = row[idx] if idx < len(row) else []
                _fill_cell(cell, cell_content)
    elif btype == "callout":
        style = str(block.get("style") or "note").upper()
        text = str(block.get("text") or "").strip()
        if text:
            para = doc.add_paragraph()
            prefix = para.add_run(f"{style}: ")
            prefix.bold = True
            prefix.font.color.rgb = RGBColor(0x2F, 0x62, 0x48)
            para.add_run(text)
    elif btype in {"diagram", "diagram_placeholder"}:
        title = str(block.get("title") or "Diagram")
        desc = str(block.get("expression") or block.get("description") or block.get("text") or "")
        raw_spec = block.get("diagram_spec")
        p = doc.add_paragraph()
        r = p.add_run(title)
        r.bold = True
        if isinstance(raw_spec, dict):
            try:
                from app.diagrams.renderer import render_diagram_png
                from app.diagrams.schemas import DiagramSpec

                spec = DiagramSpec.model_validate(raw_spec)
                png_bytes, width_px, _height_px = render_diagram_png(spec)
                width_in = min(6.2, max(3.5, width_px / 180.0))
                doc.add_picture(io.BytesIO(png_bytes), width=Inches(width_in))
            except Exception as exc:
                warn = doc.add_paragraph()
                wr = warn.add_run(f"[Diagram could not be rendered: {exc}]")
                wr.italic = True
                wr.font.size = Pt(8.5)
                wr.font.color.rgb = RGBColor(0x9A, 0x34, 0x12)
        if desc:
            cp = doc.add_paragraph()
            cr = cp.add_run(desc.rstrip("\n"))
            cr.italic = True
            cr.font.size = Pt(9)
    else:
        text = str(block.get("text") or "").strip()
        if text:
            doc.add_paragraph(text)


def render_document_docx(
    *,
    doc_payload: dict[str, Any],
    title: str,
    document_type: str,
    version: int,
) -> bytes:
    """Render an immutable CanonicalDocument 1.0 payload as a valid .docx byte stream."""
    doc = Document()
    doc.core_properties.title = title
    doc.core_properties.subject = f"{document_type} (v{version})"
    doc.core_properties.comments = "Exported from DocuMind CanonicalDocument 1.0"

    doc.add_heading(title, level=0)
    meta_para = doc.add_paragraph()
    meta_para.add_run("Document type: ").bold = True
    meta_para.add_run(f"{document_type}    ")
    meta_para.add_run("Version: ").bold = True
    meta_para.add_run(f"v{version}")

    summary = str(doc_payload.get("summary") or doc_payload.get("executive_summary") or "").strip()
    if summary:
        doc.add_heading("Executive Summary", level=1)
        doc.add_paragraph(summary)

    for sec in doc_payload.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_title = str(sec.get("title") or "Untitled Section")
        doc.add_heading(sec_title, level=1)
        origin = str((sec.get("metadata") or {}).get("content_origin") or "")
        if origin == "user_edited":
            note = doc.add_paragraph()
            run = note.add_run("Edited by user")
            run.italic = True
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x2F, 0x62, 0x48)

        blocks = [b for b in (sec.get("blocks") or []) if isinstance(b, dict)]
        if not blocks:
            p = doc.add_paragraph()
            p.add_run("(No content)").italic = True
        for blk in blocks:
            _add_block_docx(doc, blk)

        for sub in sec.get("subsections") or []:
            if not isinstance(sub, dict):
                continue
            doc.add_heading(str(sub.get("title") or "Subsection"), level=2)
            for blk in sub.get("blocks") or []:
                if isinstance(blk, dict):
                    _add_block_docx(doc, blk)

    citations = _collect_citations(doc_payload)
    if citations:
        doc.add_heading("Citations & References", level=1)
        for cite in citations:
            cid = str(cite.get("citation_id") or "")
            locator = str(cite.get("locator") or "")
            excerpt = str(cite.get("excerpt") or "").replace("\n", " ").strip()
            detail = " — ".join(p for p in (locator, excerpt[:200]) if p)
            line = f"{cid}: {detail}" if detail else cid
            doc.add_paragraph(line, style="List Bullet")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
