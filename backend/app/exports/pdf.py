"""CanonicalDocument 1.0 -> PDF exporter using ReportLab with Unicode & inline formatting."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage
from reportlab.platypus import (
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_FONT_REGISTERED = False
_BODY_FONT = "Helvetica"
_BOLD_FONT = "Helvetica-Bold"
_ITALIC_FONT = "Helvetica-Oblique"
_BOLD_ITALIC_FONT = "Helvetica-BoldOblique"
_MONO_FONT = "Courier"


def _ensure_unicode_fonts() -> None:
    """Register DejaVuSans (or system Unicode TTF) once when available for Unicode text."""
    global _FONT_REGISTERED, _BODY_FONT, _BOLD_FONT, _ITALIC_FONT, _BOLD_ITALIC_FONT, _MONO_FONT
    if _FONT_REGISTERED:
        return
    _FONT_REGISTERED = True

    candidates = [
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        ),
        (
            Path(r"C:\Windows\Fonts\arial.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
            Path(r"C:\Windows\Fonts\ariali.ttf"),
            Path(r"C:\Windows\Fonts\arialbi.ttf"),
            Path(r"C:\Windows\Fonts\cour.ttf"),
        ),
    ]
    for regular, bold, italic, bold_italic, mono in candidates:
        if regular.is_file() and bold.is_file():
            try:
                pdfmetrics.registerFont(TTFont("DocuMindSans", str(regular)))
                pdfmetrics.registerFont(TTFont("DocuMindSans-Bold", str(bold)))
                _BODY_FONT = "DocuMindSans"
                _BOLD_FONT = "DocuMindSans-Bold"
                if italic.is_file():
                    pdfmetrics.registerFont(TTFont("DocuMindSans-Italic", str(italic)))
                    _ITALIC_FONT = "DocuMindSans-Italic"
                else:
                    _ITALIC_FONT = _BODY_FONT
                if bold_italic.is_file():
                    pdfmetrics.registerFont(TTFont("DocuMindSans-BoldItalic", str(bold_italic)))
                    _BOLD_ITALIC_FONT = "DocuMindSans-BoldItalic"
                else:
                    _BOLD_ITALIC_FONT = _BOLD_FONT
                pdfmetrics.registerFontFamily(
                    "DocuMindSans",
                    normal=_BODY_FONT,
                    bold=_BOLD_FONT,
                    italic=_ITALIC_FONT,
                    boldItalic=_BOLD_ITALIC_FONT,
                )
                if mono.is_file():
                    pdfmetrics.registerFont(TTFont("DocuMindMono", str(mono)))
                    _MONO_FONT = "DocuMindMono"
                return
            except Exception:
                continue


def _collect_citations(doc_payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = doc_payload.get("citations") or []
    if isinstance(raw, list):
        return [c for c in raw if isinstance(c, dict)]
    if isinstance(raw, dict):
        return [v for v in raw.values() if isinstance(v, dict)]
    return []


def _esc(text: str) -> str:
    return escape(text).replace("\n", "<br/>")


def _runs_to_rml(runs: list[dict[str, Any]]) -> str:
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
        chunk = _esc(text)
        if "code" in marks:
            chunk = f'<font name="{_MONO_FONT}" size="8.5">{chunk}</font>'
        if "strike" in marks:
            chunk = f"<strike>{chunk}</strike>"
        if "bold" in marks:
            chunk = f"<b>{chunk}</b>"
        if "italic" in marks:
            chunk = f"<i>{chunk}</i>"
        if href:
            if "code" not in marks:
                chunk = f'<a href="{_esc(href)}">{chunk}</a>'
        parts.append(chunk)
    return "".join(parts)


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


def _build_list_flowable_pdf(
    items: Any,
    ordered: bool,
    start: int,
    s_body: Any,
) -> ListFlowable | None:
    """Recursively build a ReportLab ListFlowable respecting list_type and start."""
    pdf_items: list[ListItem] = []
    for it in items:
        ni = _normalize_list_item(it)
        markup = _runs_to_rml(ni.get("runs") or []) or _esc(ni.get("text", ""))
        pdf_items.append(ListItem(Paragraph(markup, s_body)))
        nested_items = ni.get("items")
        if nested_items:
            nested_ordered = ni.get("list_type") == "numbered_list"
            nested_start = ni.get("start") or 1
            nested_flow = _build_list_flowable_pdf(
                nested_items, nested_ordered, nested_start, s_body
            )
            if nested_flow is not None:
                pdf_items.append(ListItem(nested_flow))
    if not pdf_items:
        return None
    return ListFlowable(
        pdf_items,
        bulletType="1" if ordered else "bullet",
        start=start if ordered else None,
        leftIndent=18,
    )


def _render_cell_content_pdf(
    cell_content: Any,
    s_body: Any,
    s_cell: Any,
) -> list[Any]:
    """Render canonical table cell content (paragraphs + lists) as PDF flowables."""
    normalized = _normalize_cell_content(cell_content)
    flowables: list[Any] = []
    for entry in normalized:
        entry_type = str(entry.get("type", "paragraph"))
        if entry_type == "paragraph":
            runs = entry.get("runs")
            markup = _runs_to_rml(runs) if isinstance(runs, list) else ""
            if markup.strip():
                flowables.append(Paragraph(markup, s_cell))
        elif entry_type in {"bullet_list", "numbered_list"}:
            ordered = entry_type == "numbered_list"
            start = entry.get("start", 1)
            try:
                start_int = int(start)
            except (TypeError, ValueError):
                start_int = 1
            items = entry.get("items") or []
            pdf_items: list[ListItem] = []
            for idx, it in enumerate(items, start=start_int):
                ni = _normalize_list_item(it)
                markup = _runs_to_rml(ni.get("runs") or [])
                pdf_items.append(ListItem(Paragraph(markup, s_body)))
            if pdf_items:
                flowables.append(
                    ListFlowable(
                        pdf_items,
                        bulletType="1" if ordered else "bullet",
                        leftIndent=18,
                    )
                )
                flowables.append(Spacer(1, 2))
    return flowables


def render_document_pdf(
    *,
    doc_payload: dict[str, Any],
    title: str,
    document_type: str,
    version: int,
) -> bytes:
    """Render an immutable CanonicalDocument 1.0 payload as a valid PDF byte stream."""
    _ensure_unicode_fonts()

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=title,
        author="DocuMind",
        subject=f"{document_type} (v{version})",
    )

    base = getSampleStyleSheet()
    s_title = ParagraphStyle(
        "DMTitle",
        parent=base["Title"],
        fontName=_BOLD_FONT,
        fontSize=20,
        leading=25,
        textColor=colors.HexColor("#1F211D"),
        spaceAfter=8,
    )
    s_meta = ParagraphStyle(
        "DMMeta",
        parent=base["Normal"],
        fontName=_BODY_FONT,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#555952"),
        spaceAfter=14,
    )
    s_h1 = ParagraphStyle(
        "DMH1",
        parent=base["Heading1"],
        fontName=_BOLD_FONT,
        fontSize=14,
        leading=18,
        textColor=colors.HexColor("#1F211D"),
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True,
    )
    s_h2 = ParagraphStyle(
        "DMH2",
        parent=base["Heading2"],
        fontName=_BOLD_FONT,
        fontSize=11.5,
        leading=15,
        textColor=colors.HexColor("#2F6248"),
        spaceBefore=8,
        spaceAfter=4,
        keepWithNext=True,
    )
    s_body = ParagraphStyle(
        "DMBody",
        parent=base["Normal"],
        fontName=_BODY_FONT,
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#1F211D"),
        spaceAfter=6,
    )
    s_quote = ParagraphStyle(
        "DMQuote",
        parent=s_body,
        leftIndent=16,
        textColor=colors.HexColor("#4A4E47"),
    )
    s_origin = ParagraphStyle(
        "DMOrigin",
        parent=s_body,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#2F6248"),
        spaceAfter=4,
    )
    s_code = ParagraphStyle(
        "DMCode",
        parent=base["Code"],
        fontName=_MONO_FONT,
        fontSize=8,
        leading=11,
        backColor=colors.HexColor("#F2F2EE"),
        leftIndent=6,
        rightIndent=6,
        spaceBefore=4,
        spaceAfter=6,
    )
    s_cell = ParagraphStyle(
        "DMCell",
        parent=s_body,
        fontSize=8.5,
        leading=11,
        spaceAfter=0,
    )

    story: list[Any] = [
        Paragraph(_esc(title), s_title),
        Paragraph(
            f"<b>Document type:</b> {_esc(document_type)} &nbsp;&nbsp; <b>Version:</b> v{version}",
            s_meta,
        ),
    ]

    summary = str(doc_payload.get("summary") or doc_payload.get("executive_summary") or "").strip()
    if summary:
        story.append(Paragraph("Executive Summary", s_h1))
        story.append(Paragraph(_esc(summary), s_body))

    def _add_block(blk: dict[str, Any]) -> None:
        btype = str(blk.get("block_type") or "paragraph")
        meta = blk.get("metadata") or {}
        if btype == "paragraph":
            runs = meta.get("runs")
            cites = [str(c) for c in (blk.get("citation_ids") or [])]
            if isinstance(runs, list):
                markup = _runs_to_rml(runs)
                if markup.strip() or cites:
                    if cites:
                        markup = f"{markup} [{_esc(' '.join(cites))}]"
                    story.append(Paragraph(markup, s_body))
            else:
                text = str(blk.get("text") or "").strip()
                if text:
                    if cites:
                        text = f"{text} [{' '.join(cites)}]"
                    story.append(Paragraph(_esc(text), s_body))
        elif btype == "heading":
            runs = meta.get("runs")
            markup = (
                _runs_to_rml(runs) if isinstance(runs, list) else _esc(str(blk.get("text") or ""))
            )
            if markup.strip():
                story.append(Paragraph(markup, s_h2))
        elif btype in {"list", "bullet_list", "numbered_list"}:
            ordered = btype == "numbered_list" or (
                btype == "list" and bool(blk.get("ordered", False))
            )
            start = max(1, int(meta.get("start") or blk.get("start") or 1))
            items = blk.get("items") or []
            flow = _build_list_flowable_pdf(items, ordered, start, s_body)
            if flow is not None:
                story.append(flow)
                story.append(Spacer(1, 4))
        elif btype in {"code", "code_block"}:
            code = str(blk.get("code") or "").rstrip("\n")
            if code:
                story.append(Preformatted(code, s_code))
        elif btype == "quote":
            p_runs = meta.get("paragraph_runs")
            if isinstance(p_runs, list) and p_runs:
                for pr in p_runs:
                    if isinstance(pr, list):
                        story.append(Paragraph(_runs_to_rml(pr), s_quote))
            else:
                text = str(blk.get("text") or "").strip()
                if text:
                    story.append(Paragraph(_esc(text), s_quote))
        elif btype == "table":
            headers_raw = blk.get("headers") or blk.get("columns") or []
            rows_raw = [r for r in (blk.get("rows") or []) if isinstance(r, list)]

            def _cell_markup(cell_content: Any) -> str:
                """Render canonical table cell content as RML markup for a PDF cell."""
                normalized = _normalize_cell_content(cell_content)
                parts: list[str] = []
                for entry in normalized:
                    entry_type = str(entry.get("type", "paragraph"))
                    if entry_type == "paragraph":
                        runs = entry.get("runs")
                        markup = _runs_to_rml(runs) if isinstance(runs, list) else ""
                        if markup.strip():
                            parts.append(markup)
                    elif entry_type in {"bullet_list", "numbered_list"}:
                        ordered = entry_type == "numbered_list"
                        start = entry.get("start", 1)
                        try:
                            start_int = int(start)
                        except (TypeError, ValueError):
                            start_int = 1

                        def _append_cell_list(
                            c_items: Any, c_ordered: bool, c_start: int, depth: int = 0
                        ) -> None:
                            pad = "&nbsp;&nbsp;&nbsp;&nbsp;" * depth
                            for idx, it in enumerate(c_items, start=c_start):
                                ni = _normalize_list_item(it)
                                item_markup = _runs_to_rml(ni.get("runs") or []) or _esc(
                                    ni.get("text", "")
                                )
                                marker = f"{idx}." if c_ordered else "&bull;"
                                parts.append(f"{pad}{marker} {item_markup}")
                                nested = ni.get("items")
                                if nested:
                                    _append_cell_list(
                                        nested,
                                        ni.get("list_type") == "numbered_list",
                                        ni.get("start") or 1,
                                        depth + 1,
                                    )

                        _append_cell_list(entry.get("items") or [], ordered, start_int)
                return "<br/>".join(p for p in parts if p.strip())

            data: list[list[Any]] = []
            if headers_raw:
                data.append(
                    [
                        Paragraph(f"<b>{_cell_markup(hc)}</b>", s_cell)
                        for hc in headers_raw
                    ]
                )
            for row in rows_raw:
                data.append(
                    [Paragraph(_cell_markup(cell), s_cell) for cell in row]
                )
            if data:
                col_count = max(len(r) for r in data)
                avail_w = LETTER[0] - 1.5 * inch
                col_w = avail_w / max(1, col_count)
                tbl = Table(
                    data,
                    colWidths=[col_w] * col_count,
                    repeatRows=1 if headers_raw else 0,
                )
                tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ECECE6")),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C8CAC2")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(tbl)
                story.append(Spacer(1, 6))
        elif btype == "callout":
            style = str(blk.get("style") or "note").upper()
            text = str(blk.get("text") or "").strip()
            if text:
                story.append(Paragraph(f"<b>{_esc(style)}:</b> {_esc(text)}", s_body))
        elif btype in {"diagram", "diagram_placeholder"}:
            dtitle = str(blk.get("title") or "Diagram")
            desc = str(
                blk.get("expression") or blk.get("description") or blk.get("text") or ""
            ).rstrip("\n")
            raw_spec = blk.get("diagram_spec")
            group: list[Any] = [Paragraph(f"<b>{_esc(dtitle)}</b>", s_body)]
            if isinstance(raw_spec, dict):
                try:
                    from app.diagrams.renderer import render_diagram_png
                    from app.diagrams.schemas import DiagramSpec

                    spec = DiagramSpec.model_validate(raw_spec)
                    png_bytes, width_px, height_px = render_diagram_png(spec)
                    avail_w = LETTER[0] - 1.5 * inch
                    draw_w = min(avail_w, max(260.0, width_px * 0.48))
                    draw_h = draw_w * (height_px / max(1, width_px))
                    max_h = 460.0
                    if draw_h > max_h:
                        scale = max_h / draw_h
                        draw_h = max_h
                        draw_w *= scale
                    group.append(RLImage(io.BytesIO(png_bytes), width=draw_w, height=draw_h))
                except Exception as exc:
                    group.append(
                        Paragraph(
                            f"<i>[Diagram could not be rendered: {_esc(str(exc))}]</i>",
                            s_origin,
                        )
                    )
            if desc:
                group.append(Paragraph(f"<i>{_esc(desc)}</i>", s_origin))
            group.append(Spacer(1, 6))
            story.append(KeepTogether(group))
        else:
            text = str(blk.get("text") or "").strip()
            if text:
                story.append(Paragraph(_esc(text), s_body))

    for sec in doc_payload.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_title = str(sec.get("title") or "Untitled Section")
        story.append(Paragraph(_esc(sec_title), s_h1))
        origin = str((sec.get("metadata") or {}).get("content_origin") or "")
        if origin == "user_edited":
            story.append(Paragraph("Edited by user", s_origin))
        blocks = [b for b in (sec.get("blocks") or []) if isinstance(b, dict)]
        if not blocks:
            story.append(Paragraph("<i>(No content)</i>", s_body))
        for blk in blocks:
            _add_block(blk)
        for sub in sec.get("subsections") or []:
            if isinstance(sub, dict):
                story.append(Paragraph(_esc(str(sub.get("title") or "Subsection")), s_h2))
                for blk in sub.get("blocks") or []:
                    if isinstance(blk, dict):
                        _add_block(blk)

    citations = _collect_citations(doc_payload)
    if citations:
        story.append(Paragraph("Citations &amp; References", s_h1))
        items = []
        for cite in citations:
            cid = str(cite.get("citation_id") or "")
            locator = str(cite.get("locator") or "")
            excerpt = str(cite.get("excerpt") or "").replace("\n", " ").strip()
            detail = " — ".join(p for p in (locator, excerpt[:200]) if p)
            line = f"{cid}: {detail}" if detail else cid
            items.append(ListItem(Paragraph(_esc(line), s_body)))
        story.append(ListFlowable(items, bulletType="bullet", leftIndent=18))

    pdf.build(story)
    return buf.getvalue()
