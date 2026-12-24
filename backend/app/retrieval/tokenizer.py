"""Token counting helper with explicit fallback labeling.

Never presents character counts as exact model token counts.
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

TokenCountMethod = Literal["tiktoken", "heuristic_word_estimate"]

_WORD_PUNCT_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")
_HAS_TIKTOKEN = importlib.util.find_spec("tiktoken") is not None


@lru_cache(maxsize=4)
def _load_tiktoken_encoding(model: str | None):
    import tiktoken  # type: ignore[import-not-found]

    try:
        return tiktoken.encoding_for_model(model or "gpt-4o")
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


@dataclass(frozen=True, slots=True)
class TokenCount:
    count: int
    method: TokenCountMethod


def _heuristic_estimate(text: str) -> TokenCount:
    # Explicit fallback: words/punctuation weighted slightly upward for subword splitting.
    pieces = _WORD_PUNCT_RE.findall(text)
    estimate = 0
    for piece in pieces:
        if len(piece) <= 4:
            estimate += 1
        else:
            # Long identifiers / camelCase / URLs split into multiple subwords.
            estimate += max(1, (len(piece) + 3) // 4)
    return TokenCount(count=max(1, estimate), method="heuristic_word_estimate")


def count_tokens(text: str, *, model: str | None = None) -> TokenCount:
    """Count tokens using tiktoken when installed and cached, otherwise an explicit estimate."""
    if not text or not text.strip():
        return TokenCount(
            count=0, method="tiktoken" if _HAS_TIKTOKEN else "heuristic_word_estimate"
        )
    if _HAS_TIKTOKEN:
        try:
            enc = _load_tiktoken_encoding(model)
            return TokenCount(count=len(enc.encode(text)), method="tiktoken")
        except Exception:
            return _heuristic_estimate(text)
    return _heuristic_estimate(text)
