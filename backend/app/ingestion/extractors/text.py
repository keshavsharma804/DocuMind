import re

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import (
    decode_text,
    markdown_table,
    update_heading_stack,
)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)\s*$")
_LIST_RE = re.compile(r"^\s*([-*+]|\d+[.)])\s+(.+)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", stripped)]


def extract_txt(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    lines = text.split("\n")
    blocks: list[RawBlock] = []
    start: int | None = None
    buffer: list[str] = []
    for index, line in enumerate(lines, start=1):
        if line.strip():
            if start is None:
                start = index
            buffer.append(line.rstrip())
        elif buffer:
            blocks.append(
                RawBlock(
                    block_type="paragraph",
                    content="\n".join(buffer),
                    provenance={"line_start": start, "line_end": index - 1},
                )
            )
            buffer = []
            start = None
    if buffer and start is not None:
        blocks.append(
            RawBlock(
                block_type="paragraph",
                content="\n".join(buffer),
                provenance={"line_start": start, "line_end": len(lines)},
            )
        )
    if not blocks:
        raise ExtractionError("malformed_content", "The text file contains no readable content.")
    return ExtractionResult(
        blocks=blocks,
        metadata={"line_count": len(lines), "char_count": len(text)},
    )


def extract_markdown(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    lines = text.split("\n")
    blocks: list[RawBlock] = []
    heading_stack: list[tuple[int, str]] = []
    index = 0
    paragraph_buffer: list[str] = []
    paragraph_start: int | None = None

    def current_path() -> list[str]:
        return [item for _, item in heading_stack]

    def flush_paragraph(end_line: int) -> None:
        nonlocal paragraph_buffer, paragraph_start
        if paragraph_buffer:
            content = " ".join(part.strip() for part in paragraph_buffer).strip()
            if content:
                blocks.append(
                    RawBlock(
                        block_type="paragraph",
                        content=content,
                        heading_path=current_path(),
                        provenance={
                            "line_start": paragraph_start,
                            "line_end": end_line,
                            "format": "markdown",
                        },
                    )
                )
        paragraph_buffer = []
        paragraph_start = None

    while index < len(lines):
        line = lines[index]
        line_no = index + 1

        fence = _FENCE_RE.match(line)
        if fence:
            flush_paragraph(line_no - 1)
            marker = fence.group(1)[0]
            language = fence.group(2) or None
            fence_len = len(fence.group(1))
            start_line = line_no
            code_lines: list[str] = []
            index += 1
            while index < len(lines):
                candidate = lines[index]
                if (
                    candidate.strip().startswith(marker * fence_len)
                    and candidate.strip().strip(marker) == ""
                ):
                    break
                code_lines.append(candidate)
                index += 1
            blocks.append(
                RawBlock(
                    block_type="code",
                    content="\n".join(code_lines),
                    heading_path=current_path(),
                    metadata={"language": language, "fenced": True},
                    provenance={
                        "line_start": start_line,
                        "line_end": index + 1,
                        "format": "markdown",
                    },
                )
            )
            index += 1
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            flush_paragraph(line_no - 1)
            level = len(heading.group(1))
            title = heading.group(2).strip()
            path = update_heading_stack(heading_stack, level, title)
            blocks.append(
                RawBlock(
                    block_type="heading",
                    content=title,
                    heading_path=path,
                    metadata={"level": level},
                    provenance={
                        "line_start": line_no,
                        "line_end": line_no,
                        "format": "markdown",
                    },
                )
            )
            index += 1
            continue

        if "|" in line and index + 1 < len(lines) and _TABLE_SEP_RE.match(lines[index + 1]):
            flush_paragraph(line_no - 1)
            headers = _split_table_row(line)
            start_line = line_no
            index += 2
            rows: list[list[str]] = []
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                rows.append(_split_table_row(lines[index]))
                index += 1
            blocks.append(
                RawBlock(
                    block_type="table",
                    content=markdown_table(headers, rows),
                    heading_path=current_path(),
                    metadata={"headers": headers, "rows": rows, "row_count": len(rows)},
                    provenance={
                        "line_start": start_line,
                        "line_end": index,
                        "format": "markdown",
                    },
                )
            )
            continue

        if _LIST_RE.match(line):
            flush_paragraph(line_no - 1)
            start_line = line_no
            items: list[str] = []
            ordered = bool(re.match(r"^\s*\d+[.)]\s+", line))
            while index < len(lines):
                match = _LIST_RE.match(lines[index])
                if not match:
                    break
                items.append(match.group(2).strip())
                index += 1
            blocks.append(
                RawBlock(
                    block_type="list",
                    content="\n".join(f"{'1.' if ordered else '-'} {item}" for item in items),
                    heading_path=current_path(),
                    metadata={"ordered": ordered, "item_count": len(items)},
                    provenance={
                        "line_start": start_line,
                        "line_end": index,
                        "format": "markdown",
                    },
                )
            )
            continue

        quote = _QUOTE_RE.match(line)
        if quote:
            flush_paragraph(line_no - 1)
            start_line = line_no
            quote_lines: list[str] = []
            while index < len(lines):
                candidate = _QUOTE_RE.match(lines[index])
                if not candidate:
                    break
                quote_lines.append(candidate.group(1).strip())
                index += 1
            blocks.append(
                RawBlock(
                    block_type="quote",
                    content="\n".join(line for line in quote_lines if line),
                    heading_path=current_path(),
                    provenance={
                        "line_start": start_line,
                        "line_end": index,
                        "format": "markdown",
                    },
                )
            )
            continue

        if _HR_RE.match(line):
            flush_paragraph(line_no - 1)
            index += 1
            continue

        if not line.strip():
            flush_paragraph(line_no - 1)
            index += 1
            continue

        if paragraph_start is None:
            paragraph_start = line_no
        paragraph_buffer.append(line)
        index += 1

    flush_paragraph(len(lines))
    if not blocks:
        raise ExtractionError(
            "malformed_content", "The Markdown file contains no readable content."
        )
    return ExtractionResult(
        blocks=blocks,
        metadata={"line_count": len(lines), "char_count": len(text), "format": "markdown"},
    )
