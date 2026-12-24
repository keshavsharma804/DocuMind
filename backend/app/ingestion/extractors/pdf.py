import statistics
from typing import Any

import pymupdf

from app.ingestion import ocr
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


def _bbox_list(bbox: Any) -> list[float]:
    try:
        values = [round(float(value), 2) for value in bbox]
        return values[:4]
    except (TypeError, ValueError):
        return []


def _overlap_ratio(block_bbox: list[float], table_bbox: list[float]) -> float:
    if len(block_bbox) != 4 or len(table_bbox) != 4:
        return 0.0
    x0 = max(block_bbox[0], table_bbox[0])
    y0 = max(block_bbox[1], table_bbox[1])
    x1 = min(block_bbox[2], table_bbox[2])
    y1 = min(block_bbox[3], table_bbox[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    intersection = (x1 - x0) * (y1 - y0)
    area = max(1.0, (block_bbox[2] - block_bbox[0]) * (block_bbox[3] - block_bbox[1]))
    return intersection / area


def _page_tables(page: pymupdf.Page) -> list[tuple[list[float], list[list[str]]]]:
    tables: list[tuple[list[float], list[list[str]]]] = []
    if not hasattr(page, "find_tables"):
        return tables
    try:
        found = page.find_tables()
    except Exception:
        return tables
    for table in getattr(found, "tables", []):
        try:
            raw_rows = table.extract()
        except Exception:
            continue
        rows: list[list[str]] = []
        for row in raw_rows or []:
            cleaned = [cell_text(cell).strip() for cell in (row or [])]
            if any(cleaned):
                rows.append(cleaned)
        if rows:
            tables.append((_bbox_list(table.bbox), rows))
    return tables


def extract_pdf(context: ExtractionContext) -> ExtractionResult:
    try:
        document = pymupdf.open(stream=context.data or b"", filetype="pdf")
    except Exception as exc:
        raise ExtractionError("malformed_content", "The PDF document could not be parsed.") from exc

    blocks: list[RawBlock] = []
    warnings: list[str] = []
    ocr_unavailable = False
    ocr_without_text = False
    heading_stack: list[tuple[int, str]] = []
    all_sizes: list[float] = []
    page_texts: list[tuple[int, Any]] = []
    try:
        if document.needs_pass:
            raise ExtractionError("invalid_file", "The PDF is encrypted or password protected.")
        page_count = document.page_count
        if page_count == 0:
            raise ExtractionError("malformed_content", "The PDF contains no pages.")
        for page_index in range(page_count):
            page = document.load_page(page_index)
            text_dict = page.get_text("dict", sort=True)
            page_texts.append((page_index + 1, text_dict))
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = span.get("text", "")
                        if text.strip():
                            all_sizes.extend([float(span.get("size", 10))] * max(1, len(text)))
        body_size = statistics.median(all_sizes) if all_sizes else 10.0

        for page_number, text_dict in page_texts:
            page = document.load_page(page_number - 1)
            tables = _page_tables(page)
            table_bboxes = [bbox for bbox, _ in tables]
            page_items: list[tuple[float, float, RawBlock]] = []
            paragraph_index = 0

            for table_index, (bbox, rows) in enumerate(tables, start=1):
                headers, body = table_parts(rows)
                provenance: dict[str, Any] = {
                    "format": "pdf",
                    "page": page_number,
                    "table_index": table_index,
                }
                if bbox:
                    provenance["bbox"] = bbox
                sort_y = bbox[1] if len(bbox) == 4 else 0.0
                sort_x = bbox[0] if len(bbox) == 4 else 0.0
                page_items.append(
                    (
                        sort_y,
                        sort_x,
                        RawBlock(
                            block_type="table",
                            content=markdown_table(headers, body),
                            heading_path=[item for _, item in heading_stack],
                            metadata={
                                "page": page_number,
                                "headers": headers,
                                "rows": body,
                                "row_count": len(body),
                                "column_count": len(headers),
                            },
                            provenance=provenance,
                        ),
                    )
                )

            page_text_found = False
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                block_bbox = _bbox_list(block.get("bbox", []))
                if any(
                    _overlap_ratio(block_bbox, table_bbox) > 0.45 for table_bbox in table_bboxes
                ):
                    continue
                lines: list[str] = []
                sizes: list[float] = []
                is_bold = False
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_text = "".join(span.get("text", "") for span in spans).strip()
                    if line_text:
                        lines.append(line_text)
                    for span in spans:
                        if span.get("text", "").strip():
                            sizes.append(float(span.get("size", body_size)))
                            if int(span.get("flags", 0)) & 16:
                                is_bold = True
                content = "\n".join(lines).strip()
                if not content:
                    continue
                page_text_found = True
                max_size = max(sizes) if sizes else body_size
                is_heading = (
                    len(lines) <= 2
                    and len(content) <= 160
                    and not content.endswith(".")
                    and (max_size >= body_size * 1.18 or (is_bold and max_size >= body_size * 1.08))
                )
                paragraph_index += 1
                provenance = {
                    "format": "pdf",
                    "page": page_number,
                    "paragraph_index": paragraph_index,
                }
                if block_bbox:
                    provenance["bbox"] = block_bbox
                if is_heading:
                    level = 1 if max_size >= body_size * 1.65 else 2
                    path = update_heading_stack(heading_stack, level, content.replace("\n", " "))
                    raw = RawBlock(
                        block_type="heading",
                        content=content.replace("\n", " "),
                        heading_path=path,
                        metadata={
                            "level": level,
                            "page": page_number,
                            "font_size": round(max_size, 1),
                        },
                        provenance=provenance,
                    )
                else:
                    raw = RawBlock(
                        block_type="paragraph",
                        content=content,
                        heading_path=[item for _, item in heading_stack],
                        metadata={"page": page_number, "font_size": round(max_size, 1)},
                        provenance=provenance,
                    )
                sort_y = block_bbox[1] if len(block_bbox) == 4 else 0.0
                sort_x = block_bbox[0] if len(block_bbox) == 4 else 0.0
                page_items.append((sort_y, sort_x, raw))

            if not page_text_found and not tables:
                provider = ocr.get_ocr_provider()
                if provider is None:
                    ocr_unavailable = True
                    warnings.append(
                        f"Page {page_number} has no extractable text (possible scanned page); "
                        "OCR is unavailable."
                    )
                else:
                    try:
                        pixmap = page.get_pixmap(dpi=150)
                        image_bytes = pixmap.tobytes("png")
                        ocr_text = provider.extract_text(image_bytes).strip()
                    except Exception as exc:
                        warnings.append(
                            f"OCR failed on page {page_number} ({type(exc).__name__}); "
                            "the page was skipped."
                        )
                        ocr_text = ""
                    if ocr_text:
                        for paragraph in ocr_text.split("\n\n"):
                            text = paragraph.strip()
                            if not text:
                                continue
                            paragraph_index += 1
                            blocks.append(
                                RawBlock(
                                    block_type="paragraph",
                                    content=text,
                                    heading_path=[item for _, item in heading_stack],
                                    metadata={
                                        "page": page_number,
                                        "ocr": True,
                                        "ocr_provider": getattr(provider, "name", "unknown"),
                                    },
                                    provenance={
                                        "format": "pdf",
                                        "page": page_number,
                                        "ocr": True,
                                        "paragraph_index": paragraph_index,
                                    },
                                )
                            )
                    else:
                        ocr_without_text = True
                        warnings.append(f"OCR returned no text for page {page_number}.")

            page_items.sort(key=lambda item: (round(item[0], 1), round(item[1], 1)))
            blocks.extend(item[2] for item in page_items)

        metadata: dict[str, Any] = {"format": "pdf", "page_count": page_count}
        info = document.metadata or {}
        for source_key, target_key in (("title", "title"), ("author", "author")):
            value = info.get(source_key)
            if value:
                metadata[target_key] = str(value)
    finally:
        document.close()

    result = ExtractionResult(blocks=blocks, metadata=metadata, warnings=warnings)
    if not blocks:
        if ocr_unavailable:
            result.add_error(
                "ocr_unavailable",
                "No extractable text was found in the PDF. OCR is unavailable for scanned pages.",
            )
        elif ocr_without_text:
            result.add_error(
                "malformed_content",
                "No extractable text was found in the PDF and OCR returned no text.",
            )
        else:
            result.add_error("malformed_content", "The PDF contains no readable text.")
        return result
    return result.finalize_status()
