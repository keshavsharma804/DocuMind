import csv
import io
from datetime import date, datetime
from typing import Any

from app.ingestion.extractors.base import ExtractionError


def decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise ExtractionError(
                "invalid_file", "The file contains invalid text encoding."
            ) from exc
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            if b"\x00" in data[:8192]:
                raise ExtractionError("invalid_file", "The file is not valid plain text.") from None
            try:
                text = data.decode("cp1252")
            except UnicodeDecodeError:
                text = data.decode("latin-1")
    if "\x00" in text:
        raise ExtractionError("invalid_file", "The file is not valid plain text.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _escape_md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", "<br>").strip()


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    width = max([len(headers), *(len(row) for row in rows)], default=len(headers))
    if width == 0:
        return ""
    norm_headers = [headers[i] if i < len(headers) else "" for i in range(width)]
    norm_rows = [[row[i] if i < len(row) else "" for i in range(width)] for row in rows]
    lines = [
        "| " + " | ".join(_escape_md_cell(item) for item in norm_headers) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for row in norm_rows:
        lines.append("| " + " | ".join(_escape_md_cell(item) for item in row) + " |")
    return "\n".join(lines)


def value_rows(rows: list[list[Any]]) -> list[list[str]]:
    return [[cell_text(cell) for cell in row] for row in rows]


def table_parts(rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    if not rows:
        return [], []
    headers = rows[0]
    body = rows[1:]
    return headers, body


def update_heading_stack(stack: list[tuple[int, str]], level: int, text: str) -> list[str]:
    while stack and stack[-1][0] >= level:
        stack.pop()
    stack.append((level, text))
    return [item for _, item in stack]


def parse_csv_rows(text: str) -> list[list[str]]:
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        reader = csv.reader(io.StringIO(text), dialect=dialect)
    except csv.Error:
        reader = csv.reader(io.StringIO(text))
    try:
        return [[cell for cell in row] for row in reader]
    except csv.Error as exc:
        raise ExtractionError("malformed_content", "The CSV file could not be parsed.") from exc
