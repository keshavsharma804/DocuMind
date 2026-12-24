"""Technical-identifier-preserving tokenization and PostgreSQL tsquery helpers."""

from __future__ import annotations

import re

# Preserve HTTP endpoints, snake_case identifiers, dotted versions, camelCase splits, and words.
_HTTP_ENDPOINT_RE = re.compile(
    r"\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+/[A-Za-z0-9_{}./:-]*", re.I
)
_PATH_RE = re.compile(r"/[A-Za-z0-9_{}./:-]{2,}")
_TECH_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[._:/+-][A-Za-z0-9]+)*|[A-Za-z0-9_]+")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TSQUERY_SAFE_RE = re.compile(r"[^a-z0-9_./:-]+")

STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "there",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
    }
)


def extract_technical_tokens(text: str, *, include_stopwords: bool = False) -> list[str]:
    """Tokenize text while keeping exact technical identifiers intact.

    Examples preserved:
    - ``POST /api/v1/projects`` -> ``post``, ``/api/v1/projects``, ``api``, ``v1``, ``projects``
    - ``user_id`` -> ``user_id``, ``user``, ``id``
    - ``PostgreSQL`` -> ``postgresql``
    - ``JWT`` -> ``jwt``
    """
    if not text:
        return []
    tokens: list[str] = []
    seen_local: list[str] = []

    def add(tok: str) -> None:
        cleaned = tok.strip(".,;:!?()[]{}\"'`").lower()
        if not cleaned or len(cleaned) < 2:
            return
        if not include_stopwords and cleaned in STOPWORDS:
            return
        seen_local.append(cleaned)

    for endpoint in _HTTP_ENDPOINT_RE.findall(text):
        parts = endpoint.split()
        if len(parts) == 2:
            add(parts[0])
            add(parts[1])

    for path in _PATH_RE.findall(text):
        add(path)

    for raw in _TECH_TOKEN_RE.findall(text):
        lowered = raw.lower()
        add(lowered)
        # Split snake_case / path / dotted identifiers into searchable components too.
        if any(sep in raw for sep in ("_", "/", ".", ":", "-")):
            for part in re.split(r"[_/.:-]+", raw):
                add(part)
        # Split camelCase tokens while keeping the original identifier.
        camel_parts = _CAMEL_SPLIT_RE.split(raw)
        if len(camel_parts) > 1:
            for part in camel_parts:
                add(part)

    # Preserve order while deduplicating lightly.
    dedup: set[str] = set()
    for token in seen_local:
        if token not in dedup:
            dedup.add(token)
            tokens.append(token)
    return tokens


def build_pg_tsquery(query: str, *, max_terms: int = 24) -> str:
    """Build a safe PostgreSQL ``to_tsquery('simple', ...)`` OR query string.

    Uses ``simple`` dictionary semantics so identifiers like ``user_id``,
    ``PostgreSQL``, ``JWT`` and version strings are not destroyed by stemming.
    """
    raw_tokens = extract_technical_tokens(query, include_stopwords=False)
    safe_terms: list[str] = []
    for token in raw_tokens:
        # Strip characters that could break tsquery syntax.
        sanitized = _TSQUERY_SAFE_RE.sub("", token.strip("/"))
        if not sanitized or len(sanitized) < 2:
            continue
        # Quote-free lexemes: split remaining separators into phrase-adjacent tokens for safety.
        for piece in re.split(r"[/:.-]+", sanitized):
            if piece and len(piece) >= 2 and piece not in STOPWORDS:
                if piece not in safe_terms:
                    safe_terms.append(piece)
            if len(safe_terms) >= max_terms:
                break
        if len(safe_terms) >= max_terms:
            break
    if not safe_terms:
        return ""
    return " | ".join(safe_terms)


def build_search_text(content: str, heading_path: list[str] | None = None) -> str:
    """Augment chunk content with heading context and split identifiers for FTS indexing."""
    parts: list[str] = []
    if heading_path:
        parts.append(" ".join(heading_path))
    parts.append(content)
    combined = "\n".join(parts)
    # Append exact lowercase identifier forms so simple tsvector catches snake_case/paths.
    extra_tokens = extract_technical_tokens(combined, include_stopwords=True)
    if extra_tokens:
        return f"{combined}\n{' '.join(extra_tokens)}"
    return combined
