import io
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import cell_text, markdown_table, table_parts


def extract_pptx(context: ExtractionContext) -> ExtractionResult:
    try:
        presentation = Presentation(io.BytesIO(context.data or b""))
    except Exception as exc:
        raise ExtractionError(
            "malformed_content", "The PPTX presentation could not be parsed."
        ) from exc
    blocks: list[RawBlock] = []
    slides = list(presentation.slides)
    for slide_number, slide in enumerate(slides, start=1):
        title_shape = slide.shapes.title
        title_text = ""
        title_shape_id: int | None = None
        if title_shape is not None:
            title_shape_id = title_shape.shape_id
            title_text = (title_shape.text_frame.text if title_shape.has_text_frame else "").strip()
            if title_text:
                blocks.append(
                    RawBlock(
                        block_type="heading",
                        content=title_text,
                        heading_path=[title_text],
                        metadata={
                            "level": 1,
                            "slide_number": slide_number,
                            "shape": "title",
                        },
                        provenance={
                            "format": "pptx",
                            "slide": slide_number,
                            "shape_index": 0,
                        },
                    )
                )
        for shape_index, shape in enumerate(slide.shapes, start=1):
            if title_shape_id is not None and shape.shape_id == title_shape_id:
                continue
            if getattr(shape, "has_table", False):
                rows: list[list[str]] = []
                for row in shape.table.rows:
                    rows.append([cell_text(cell.text).strip() for cell in row.cells])
                if any(any(cell for cell in row) for row in rows):
                    headers, body = table_parts(rows)
                    blocks.append(
                        RawBlock(
                            block_type="table",
                            content=markdown_table(headers, body),
                            heading_path=[title_text] if title_text else [],
                            metadata={
                                "headers": headers,
                                "rows": body,
                                "row_count": len(body),
                                "column_count": len(headers),
                                "slide_number": slide_number,
                            },
                            provenance={
                                "format": "pptx",
                                "slide": slide_number,
                                "shape_index": shape_index,
                                "shape_name": shape.name,
                            },
                        )
                    )
                continue
            if getattr(shape, "has_text_frame", False):
                for paragraph in shape.text_frame.paragraphs:
                    text = "".join(run.text for run in paragraph.runs).strip()
                    if not text:
                        text = paragraph.text.strip()
                    if not text:
                        continue
                    level = int(getattr(paragraph, "level", 0) or 0)
                    placeholder_type = (
                        shape.placeholder_format.type
                        if getattr(shape, "is_placeholder", False)
                        else None
                    )
                    is_bullet = level > 0 or placeholder_type in {
                        PP_PLACEHOLDER.BODY,
                        PP_PLACEHOLDER.OBJECT,
                        PP_PLACEHOLDER.VERTICAL_BODY,
                        PP_PLACEHOLDER.VERTICAL_OBJECT,
                    }
                    blocks.append(
                        RawBlock(
                            block_type="list" if is_bullet else "paragraph",
                            content=f"- {text}" if is_bullet else text,
                            heading_path=[title_text] if title_text else [],
                            metadata={
                                "level": level,
                                "is_bullet": is_bullet,
                                "slide_number": slide_number,
                                "shape_name": shape.name,
                            },
                            provenance={
                                "format": "pptx",
                                "slide": slide_number,
                                "shape_index": shape_index,
                                "shape_name": shape.name,
                            },
                        )
                    )
        if slide.has_notes_slide:
            notes_frame = slide.notes_slide.notes_text_frame
            notes_text = notes_frame.text.strip() if notes_frame is not None else ""
            if notes_text:
                blocks.append(
                    RawBlock(
                        block_type="note",
                        content=notes_text,
                        heading_path=[title_text] if title_text else [],
                        metadata={"slide_number": slide_number},
                        provenance={
                            "format": "pptx",
                            "slide": slide_number,
                            "notes": True,
                        },
                    )
                )
    if not blocks:
        raise ExtractionError(
            "malformed_content", "The PPTX presentation contains no readable content."
        )
    metadata: dict[str, Any] = {"format": "pptx", "slide_count": len(slides)}
    title = presentation.core_properties.title
    if title:
        metadata["title"] = str(title)
    return ExtractionResult(blocks=blocks, metadata=metadata)
