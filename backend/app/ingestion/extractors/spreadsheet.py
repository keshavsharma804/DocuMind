import io
from typing import Any

from openpyxl import load_workbook

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import (
    cell_text,
    decode_text,
    markdown_table,
    parse_csv_rows,
)

_CHUNK_ROWS = 200


def _clean_row(raw: list[Any]) -> list[str]:
    row = [cell_text(cell).strip() for cell in raw]
    while row and not row[-1]:
        row.pop()
    return row


def _collect_rows(raw_rows: Any, max_rows: int) -> tuple[list[list[str]], bool]:
    rows: list[list[str]] = []
    started = False
    truncated = False
    for raw in raw_rows:
        row = _clean_row(list(raw))
        if not started and not any(row):
            continue
        started = True
        if len(rows) >= max_rows:
            if any(row):
                truncated = True
                break
            continue
        rows.append(row)
    while rows and not any(rows[-1]):
        rows.pop()
    if not rows:
        truncated = False
    return rows, truncated


def _table_blocks(
    rows: list[list[str]],
    *,
    fmt: str,
    sheet: str | None = None,
    heading_path: list[str] | None = None,
    base_provenance: dict[str, Any] | None = None,
) -> list[RawBlock]:
    if not rows:
        return []
    headers = rows[0]
    body = rows[1:]
    blocks: list[RawBlock] = []
    if not body:
        provenance = {
            **(base_provenance or {}),
            "format": fmt,
            "row_start": 1,
            "row_end": 1,
        }
        if sheet is not None:
            provenance["sheet"] = sheet
        blocks.append(
            RawBlock(
                block_type="table",
                content=markdown_table(headers, []),
                heading_path=list(heading_path or []),
                metadata={
                    "format": fmt,
                    "headers": headers,
                    "rows": [],
                    "row_count": 0,
                    "row_start": 1,
                    "row_end": 1,
                    **({"sheet": sheet} if sheet is not None else {}),
                },
                provenance=provenance,
            )
        )
        return blocks
    for start in range(0, len(body), _CHUNK_ROWS):
        chunk = body[start : start + _CHUNK_ROWS]
        row_start = start + 2
        row_end = row_start + len(chunk) - 1
        provenance = {
            **(base_provenance or {}),
            "format": fmt,
            "row_start": row_start,
            "row_end": row_end,
        }
        if sheet is not None:
            provenance["sheet"] = sheet
        metadata: dict[str, Any] = {
            "format": fmt,
            "headers": headers,
            "rows": chunk,
            "row_count": len(chunk),
            "row_start": row_start,
            "row_end": row_end,
        }
        if sheet is not None:
            metadata["sheet"] = sheet
        blocks.append(
            RawBlock(
                block_type="table",
                content=markdown_table(headers, chunk),
                heading_path=list(heading_path or []),
                metadata=metadata,
                provenance=provenance,
            )
        )
    return blocks


def extract_csv(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    parsed = parse_csv_rows(text)
    limit = context.limits.max_spreadsheet_rows
    rows, truncated = _collect_rows(parsed, limit)
    if not rows:
        raise ExtractionError("malformed_content", "The CSV file contains no readable rows.")
    blocks = _table_blocks(rows, fmt="csv")
    warnings: list[str] = []
    if truncated:
        warnings.append(f"CSV row limit reached ({limit}); remaining rows were truncated.")
    return ExtractionResult(
        blocks=blocks,
        metadata={
            "format": "csv",
            "row_count": len(rows),
            "column_count": len(rows[0]) if rows else 0,
            "truncated": truncated,
        },
        warnings=warnings,
    ).finalize_status()


def extract_xlsx(context: ExtractionContext) -> ExtractionResult:
    try:
        workbook = load_workbook(io.BytesIO(context.data or b""), read_only=True, data_only=True)
    except Exception as exc:
        raise ExtractionError(
            "malformed_content", "The XLSX workbook could not be parsed."
        ) from exc
    blocks: list[RawBlock] = []
    warnings: list[str] = []
    sheet_summaries: list[dict[str, Any]] = []
    limit = context.limits.max_spreadsheet_rows
    try:
        for sheet_name in list(workbook.sheetnames):
            sheet = workbook[sheet_name]
            rows, truncated = _collect_rows(sheet.iter_rows(values_only=True), limit)
            sheet_summaries.append(
                {
                    "sheet": sheet_name,
                    "row_count": len(rows),
                    "column_count": len(rows[0]) if rows else 0,
                    "truncated": truncated,
                }
            )
            if truncated:
                warnings.append(
                    f"Sheet '{sheet_name}' exceeded the row limit ({limit}); rows were truncated."
                )
            if not rows:
                continue
            blocks.append(
                RawBlock(
                    block_type="heading",
                    content=sheet_name,
                    heading_path=[sheet_name],
                    metadata={"level": 2, "sheet": sheet_name},
                    provenance={"format": "xlsx", "sheet": sheet_name, "row_start": 1},
                )
            )
            blocks.extend(
                _table_blocks(
                    rows,
                    fmt="xlsx",
                    sheet=sheet_name,
                    heading_path=[sheet_name],
                )
            )
    finally:
        workbook.close()
    if not blocks:
        raise ExtractionError("malformed_content", "The XLSX workbook contains no readable cells.")
    return ExtractionResult(
        blocks=blocks,
        metadata={"format": "xlsx", "sheets": sheet_summaries},
        warnings=warnings,
    ).finalize_status()
