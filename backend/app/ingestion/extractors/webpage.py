import re
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import markdown_table, table_parts, update_heading_stack
from app.ingestion.security import fetch_public_url

_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "template",
    "iframe",
    "nav",
    "footer",
    "aside",
    "form",
    "button",
    "canvas",
}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_CONTAINER_TAGS = {"html", "body", "main", "article", "section", "div", "header", "figure"}


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _html_table_rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        row = [_clean_text(cell.get_text(" ", strip=True)) for cell in cells]
        if any(row):
            rows.append(row)
    return rows


def extract_webpage(context: ExtractionContext) -> ExtractionResult:
    url = context.url or ""
    fetched = fetch_public_url(
        url,
        max_bytes=context.limits.max_url_bytes,
        max_redirects=context.limits.max_url_redirects,
        timeout=context.limits.url_timeout_seconds,
        allowed_content_types=("text/html", "application/xhtml+xml"),
    )
    soup = BeautifulSoup(fetched.data, "html.parser")
    title = _clean_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    description = ""
    meta_description = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    if isinstance(meta_description, Tag):
        description = _clean_text(str(meta_description.get("content") or ""))
    root = soup.find("main") or soup.find("article") or soup.body or soup
    blocks: list[RawBlock] = []
    heading_stack: list[tuple[int, str]] = []

    def current_path() -> list[str]:
        return [item for _, item in heading_stack]

    def current_section() -> str | None:
        return heading_stack[-1][1] if heading_stack else None

    def emit(
        block_type: str,
        content: str,
        *,
        tag: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        text = (
            _clean_text(content) if block_type not in {"code", "list", "table"} else content.strip()
        )
        if not text:
            return
        blocks.append(
            RawBlock(
                block_type=block_type,
                content=text,
                heading_path=current_path(),
                metadata=metadata or {},
                provenance={
                    "format": "webpage",
                    "url": fetched.url,
                    "section": current_section(),
                    "tag": tag,
                },
            )
        )

    def walk(node: Tag | BeautifulSoup) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                continue
            if not isinstance(child, Tag):
                continue
            name = (child.name or "").lower()
            if name in _SKIP_TAGS:
                continue
            if name in _HEADING_TAGS:
                text = _clean_text(child.get_text(" ", strip=True))
                if not text:
                    continue
                level = int(name[1])
                path = update_heading_stack(heading_stack, level, text)
                blocks.append(
                    RawBlock(
                        block_type="heading",
                        content=text,
                        heading_path=path,
                        metadata={"level": level},
                        provenance={
                            "format": "webpage",
                            "url": fetched.url,
                            "section": text,
                            "tag": name,
                        },
                    )
                )
                continue
            if name == "p":
                text = _clean_text(child.get_text(" ", strip=True))
                if text:
                    emit("paragraph", text, tag=name)
                continue
            if name in {"ul", "ol"}:
                items: list[str] = []
                for li in child.find_all("li", recursive=False):
                    item = _clean_text(li.get_text(" ", strip=True))
                    if item:
                        items.append(f"- {item}" if name == "ul" else f"1. {item}")
                if items:
                    emit(
                        "list",
                        "\n".join(items),
                        tag=name,
                        metadata={"ordered": name == "ol", "item_count": len(items)},
                    )
                continue
            if name == "table":
                rows = _html_table_rows(child)
                if rows:
                    headers, body = table_parts(rows)
                    emit(
                        "table",
                        markdown_table(headers, body),
                        tag=name,
                        metadata={
                            "headers": headers,
                            "rows": body,
                            "row_count": len(body),
                            "column_count": len(headers),
                        },
                    )
                continue
            if name == "pre":
                code = child.find("code")
                language = None
                target = code if isinstance(code, Tag) else child
                classes = " ".join(target.get("class") or [])
                match = re.search(r"(?:language|lang)-([\w+-]+)", classes)
                if match:
                    language = match.group(1)
                text = child.get_text().strip("\n").rstrip()
                if text.strip():
                    emit("code", text, tag=name, metadata={"language": language})
                continue
            if name == "blockquote":
                text = _clean_text(child.get_text(" ", strip=True))
                if text:
                    emit("quote", text, tag=name)
                continue
            if name in _CONTAINER_TAGS:
                walk(child)
                continue
            if child.find(list(_HEADING_TAGS | {"p", "ul", "ol", "table", "pre", "blockquote"})):
                walk(child)

    walk(root)
    if not blocks and title:
        blocks.append(
            RawBlock(
                block_type="heading",
                content=title,
                heading_path=[title],
                metadata={"level": 1},
                provenance={
                    "format": "webpage",
                    "url": fetched.url,
                    "section": title,
                    "tag": "title",
                },
            )
        )
    metadata: dict[str, Any] = {
        "format": "webpage",
        "url": fetched.url,
        "content_type": fetched.content_type,
        "bytes": len(fetched.data),
    }
    if title:
        metadata["title"] = title
    if description:
        metadata["description"] = description
    result = ExtractionResult(blocks=blocks, metadata=metadata)
    if not blocks:
        result.add_error("malformed_content", "No readable content was found on the webpage.")
        return result
    return result
