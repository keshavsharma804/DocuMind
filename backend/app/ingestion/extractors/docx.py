import io
import re
from typing import Any

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import (
    cell_text,
    markdown_table,
    table_parts,
    update_heading_stack,
)

_HEADING_RE = re.compile(r"^(?:Heading|Title)\s*(\d*)", re.IGNORECASE)


def _heading_level(style_name: str) -> int | None:
    match = _HEADING_RE.match(style_name.strip())
    if not match:
        return None
    if style_name.strip().lower() == "title":
        return 1
    return max(1, int(match.group(1) or "1"))


def _is_list_paragraph(paragraph: Paragraph, style_name: str) -> bool:
    lower = style_name.lower()
    if lower.startswith(("list bullet", "list number", "list continue")):
        return True
    if lower in {"list bullet", "list number", "list paragraph"}:
        return True
    p_pr = paragraph._p.pPr
    return bool(p_pr is not None and p_pr.numPr is not None)


def extract_docx(context: ExtractionContext) -> ExtractionResult:
    try:
        document = Document(io.BytesIO(context.data or b""))
    except Exception as exc:
        raise ExtractionError(
            "malformed_content", "The DOCX document could not be parsed."
        ) from exc
    blocks: list[RawBlock] = []
    heading_stack: list[tuple[int, str]] = []
    paragraph_index = 0
    table_index = 0
    list_items: list[str] = []
    list_order: str = "bullet"
    list_start: int | None = None
    list_end: int | None = None

    def current_path() -> list[str]:
        return [item for _, item in heading_stack]

    def flush_list() -> None:
        nonlocal list_items, list_start, list_end, list_order
        if list_items:
            marker = "1." if list_order == "number" else "-"
            content = "\n".join(
                f"{marker} {item}" if list_order == "number" else f"- {item}" for item in list_items
            )
            blocks.append(
                RawBlock(
                    block_type="list",
                    content=content,
                    heading_path=current_path(),
                    metadata={"ordered": list_order == "number", "item_count": len(list_items)},
                    provenance={
                        "format": "docx",
                        "paragraph_start": list_start,
                        "paragraph_end": list_end,
                    },
                )
            )
        list_items = []
        list_start = None
        list_end = None
        list_order = "bullet"

    for element in document.element.body.iterchildren():
        if element.tag == qn("w:p"):
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            paragraph_index += 1
            style_name = paragraph.style.name if paragraph.style is not None else ""
            level = _heading_level(style_name)
            if level is not None:
                flush_list()
                path = update_heading_stack(heading_stack, level, text)
                blocks.append(
                    RawBlock(
                        block_type="heading",
                        content=text,
                        heading_path=path,
                        metadata={"level": level, "style": style_name},
                        provenance={
                            "format": "docx",
                            "paragraph_index": paragraph_index,
                            "style": style_name,
                        },
                    )
                )
                continue
            if _is_list_paragraph(paragraph, style_name):
                ordered = "number" in style_name.lower()
                if list_items and ordered != (list_order == "number"):
                    flush_list()
                list_order = "number" if ordered else "bullet"
                if list_start is None:
                    list_start = paragraph_index
                list_end = paragraph_index
                list_items.append(text)
                continue
            flush_list()
            blocks.append(
                RawBlock(
                    block_type="paragraph",
                    content=text,
                    heading_path=current_path(),
                    metadata={"style": style_name} if style_name else {},
                    provenance={
                        "format": "docx",
                        "paragraph_index": paragraph_index,
                        "style": style_name,
                    },
                )
            )
        elif element.tag == qn("w:tbl"):
            flush_list()
            table_index += 1
            table = Table(element, document)
            rows: list[list[str]] = []
            for row in table.rows:
                rows.append([cell_text(cell.text).strip() for cell in row.cells])
            if not any(any(cell for cell in row) for row in rows):
                continue
            headers, body = table_parts(rows)
            blocks.append(
                RawBlock(
                    block_type="table",
                    content=markdown_table(headers, body),
                    heading_path=current_path(),
                    metadata={
                        "headers": headers,
                        "rows": body,
                        "row_count": len(body),
                        "column_count": len(headers),
                    },
                    provenance={
                        "format": "docx",
                        "table_index": table_index,
                        "row_count": len(rows),
                    },
                )
            )
    flush_list()
    if not blocks:
        raise ExtractionError(
            "malformed_content", "The DOCX document contains no readable content."
        )
    metadata: dict[str, Any] = {
        "format": "docx",
        "paragraph_count": paragraph_index,
        "table_count": table_index,
    }
    props = document.core_properties
    if props.title:
        metadata["title"] = str(props.title)
    if props.author:
        metadata["author"] = str(props.author)
    return ExtractionResult(blocks=blocks, metadata=metadata)
