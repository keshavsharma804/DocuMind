"""Phase 10B deterministic transcript normalization, timestamp validation & error classification.

Preserves original transcript text, exact timestamp precision, speaker labels,
and source/segment provenance with zero new dependencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

TimestampStatus = Literal["valid", "missing", "invalid", "overlapping"]
ErrorDisposition = Literal["permanent", "transient"]

_ARTIFACT_RE = re.compile(
    r"\[(?:music|applause|laughter|cheering|silence|inaudible|crosstalk)\]",
    re.IGNORECASE,
)
_MULTISPACE_RE = re.compile(r"[ \t\r\n]+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?])")
_REPEATED_WORD_RE = re.compile(r"\b(\w+)(\s+\1\b)+", re.IGNORECASE)
_FILLER_RE = re.compile(r"\b(?:um+|uh+|er+|ah+)\b[,\s]*", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RawTranscriptSegment:
    segment_id: str
    text: str
    source_id: str | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    speaker: str | None = None
    order_index: int = 0
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NormalizedTranscriptSegment:
    source_id: str | None
    segment_id: str
    original_text: str
    normalized_text: str
    start_ms: int | None
    end_ms: int | None
    speaker: str | None
    order_index: int
    timestamp_status: TimestampStatus
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TranscriptNormalizationResult:
    segments: list[NormalizedTranscriptSegment]
    warnings: list[str]
    is_empty: bool


def normalize_segment_text(text: str) -> str:
    """Deterministically clean transcription noise without altering factual meaning."""
    cleaned = _ARTIFACT_RE.sub(" ", text)
    cleaned = _FILLER_RE.sub("", cleaned)
    cleaned = _REPEATED_WORD_RE.sub(r"\1", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    cleaned = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    return cleaned


def _validate_timestamp(
    start_ms: int | None,
    end_ms: int | None,
    prev_end_ms: int | None,
) -> TimestampStatus:
    if start_ms is None and end_ms is None:
        return "missing"
    if start_ms is None or end_ms is None:
        return "invalid"
    if start_ms < 0 or end_ms < 0 or end_ms < start_ms:
        return "invalid"
    if prev_end_ms is not None and start_ms < prev_end_ms:
        return "overlapping"
    return "valid"


def normalize_transcript(
    segments: list[RawTranscriptSegment],
) -> TranscriptNormalizationResult:
    """Normalize transcript segments while preserving provenance and exact timestamps."""
    normalized: list[NormalizedTranscriptSegment] = []
    warnings: list[str] = []
    prev_end_ms: int | None = None

    for idx, seg in enumerate(segments):
        status = _validate_timestamp(seg.start_ms, seg.end_ms, prev_end_ms)
        if status == "invalid":
            warnings.append(f"Segment {seg.segment_id!r} has invalid timestamp range.")
        elif status == "overlapping":
            warnings.append(f"Segment {seg.segment_id!r} overlaps previous segment.")

        if status in {"valid", "overlapping"} and seg.end_ms is not None:
            prev_end_ms = max(prev_end_ms or seg.end_ms, seg.end_ms)

        norm_text = normalize_segment_text(seg.text)
        normalized.append(
            NormalizedTranscriptSegment(
                source_id=seg.source_id,
                segment_id=seg.segment_id,
                original_text=seg.text,
                normalized_text=norm_text,
                start_ms=seg.start_ms,
                end_ms=seg.end_ms,
                speaker=seg.speaker,
                order_index=seg.order_index if seg.order_index >= 0 else idx,
                timestamp_status=status,
                metadata=dict(seg.metadata),
            )
        )

    is_empty = not any(s.normalized_text for s in normalized)
    if is_empty:
        warnings.append("Transcript contains no usable text after normalization.")

    return TranscriptNormalizationResult(
        segments=normalized,
        warnings=warnings,
        is_empty=is_empty,
    )


_PERMANENT_ERROR_CODES = frozenset(
    {
        "transcript_unavailable",
        "transcript_disabled",
        "video_private",
        "video_inaccessible",
        "unsupported_url",
        "unsupported_format",
        "malformed_transcript",
        "empty_transcript",
    }
)


def classify_transcript_error(error_code: str) -> ErrorDisposition:
    """Distinguish permanent source limitations from transient retryable failures."""
    if error_code in _PERMANENT_ERROR_CODES:
        return "permanent"
    return "transient"
