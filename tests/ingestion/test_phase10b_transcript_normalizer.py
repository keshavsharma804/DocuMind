"""Phase 10B unit tests for transcript normalization, timestamps & error classification."""

from __future__ import annotations

import pytest
from app.ingestion.transcript_normalizer import (
    RawTranscriptSegment,
    classify_transcript_error,
    normalize_segment_text,
    normalize_transcript,
)


def test_clean_transcript_and_original_text_preserved() -> None:
    raw = [
        RawTranscriptSegment(
            segment_id="seg_1",
            source_id="src_1",
            text="Hello world. Today we discuss PostgreSQL 16.",
            start_ms=0,
            end_ms=4000,
            speaker="Host",
        )
    ]
    res = normalize_transcript(raw)
    assert not res.is_empty
    seg = res.segments[0]
    assert seg.original_text == raw[0].text
    assert seg.normalized_text == "Hello world. Today we discuss PostgreSQL 16."
    assert seg.timestamp_status == "valid"
    assert seg.speaker == "Host"
    assert seg.source_id == "src_1"


def test_artifacts_fillers_repeated_words_and_punctuation_spacing() -> None:
    raw_text = "[Music] Um, this is the the API  ,   running on https://example.com !"
    cleaned = normalize_segment_text(raw_text)
    assert "[Music]" not in cleaned
    assert "Um" not in cleaned
    assert "the the" not in cleaned
    assert "https://example.com" in cleaned
    assert " ," not in cleaned
    assert " !" not in cleaned


def test_preserves_technical_terms_and_code() -> None:
    text = "Run `SELECT * FROM chunks WHERE score >= 0.85;` using pgvector 0.7."
    assert normalize_segment_text(text) == text


def test_missing_invalid_and_overlapping_timestamps() -> None:
    res = normalize_transcript(
        [
            RawTranscriptSegment(segment_id="s_missing", text="No times."),
            RawTranscriptSegment(segment_id="s_invalid", text="Bad.", start_ms=5000, end_ms=1000),
            RawTranscriptSegment(segment_id="s_ok", text="Good.", start_ms=1000, end_ms=5000),
            RawTranscriptSegment(segment_id="s_overlap", text="Overlap.", start_ms=4000, end_ms=6000),
        ]
    )
    statuses = {s.segment_id: s.timestamp_status for s in res.segments}
    assert statuses == {
        "s_missing": "missing",
        "s_invalid": "invalid",
        "s_ok": "valid",
        "s_overlap": "overlapping",
    }
    assert res.segments[0].start_ms is None
    assert res.segments[0].end_ms is None
    assert len(res.warnings) == 2


def test_empty_transcript_flagged() -> None:
    res = normalize_transcript([RawTranscriptSegment(segment_id="s_1", text="[Music]  [Applause]")])
    assert res.is_empty is True
    assert any("no usable text" in w.lower() for w in res.warnings)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("transcript_unavailable", "permanent"),
        ("transcript_disabled", "permanent"),
        ("video_private", "permanent"),
        ("unsupported_url", "permanent"),
        ("malformed_transcript", "permanent"),
        ("network_timeout", "transient"),
        ("rate_limited", "transient"),
        ("provider_503", "transient"),
    ],
)
def test_classify_transcript_error(code: str, expected: str) -> None:
    assert classify_transcript_error(code) == expected


def test_normalization_is_idempotent_and_preserves_order() -> None:
    raw = [
        RawTranscriptSegment(
            segment_id="s1",
            source_id="src_1",
            text="[Music] Um, first  first point , check `SELECT 1;`.",
            start_ms=0,
            end_ms=2500,
            speaker="Alice",
            order_index=0,
        ),
        RawTranscriptSegment(
            segment_id="s2",
            source_id="src_1",
            text="Second point with 42 items and https://documind.local/docs.",
            start_ms=2500,
            end_ms=5000,
            speaker="Bob",
            order_index=1,
        ),
    ]
    once = normalize_transcript(raw)
    twice = normalize_transcript(
        [
            RawTranscriptSegment(
                segment_id=s.segment_id,
                source_id=s.source_id,
                text=s.normalized_text,
                start_ms=s.start_ms,
                end_ms=s.end_ms,
                speaker=s.speaker,
                order_index=s.order_index,
            )
            for s in once.segments
        ]
    )
    assert [s.normalized_text for s in twice.segments] == [
        s.normalized_text for s in once.segments
    ]
    assert [s.order_index for s in once.segments] == [0, 1]
    assert [s.start_ms for s in once.segments] == [0, 2500]
    assert [s.end_ms for s in once.segments] == [2500, 5000]
    assert once.segments[0].original_text == raw[0].text


def test_mixed_valid_invalid_and_whitespace_only_segments() -> None:
    res = normalize_transcript(
        [
            RawTranscriptSegment(segment_id="ws", text="   \t\n  ", start_ms=0, end_ms=1000),
            RawTranscriptSegment(segment_id="ok", text="Valid segment.", start_ms=1000, end_ms=3000),
            RawTranscriptSegment(segment_id="neg", text="Negative.", start_ms=-5, end_ms=100),
        ]
    )
    assert not res.is_empty
    by_id = {s.segment_id: s for s in res.segments}
    assert by_id["ws"].normalized_text == ""
    assert by_id["ok"].timestamp_status == "valid"
    assert by_id["neg"].timestamp_status == "invalid"

