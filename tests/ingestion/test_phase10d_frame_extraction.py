"""Phase 10D unit tests for bounded, timestamp-aware video frame selection."""

from __future__ import annotations

from app.ingestion.frame_extraction import (
    DEFAULT_MAX_FRAMES,
    FrameExtractionLimits,
    select_bounded_frames,
)
from app.ingestion.video_understanding import MissingVisualReference, VideoChapter


def _mv(ref_id: str, ts: int | None) -> MissingVisualReference:
    return MissingVisualReference(
        ref_id=ref_id,
        ref_type="diagram",
        transcript_text="Look at this diagram.",
        timestamp_ms=ts,
        segment_ids=["s1"],
        explanation="Diagram absent from transcript.",
    )


def _ch(cid: str, start_ms: int | None) -> VideoChapter:
    return VideoChapter(
        chapter_id=cid,
        title=f"Chapter {cid}",
        description="desc",
        start_ms=start_ms,
        end_ms=None if start_ms is None else start_ms + 5000,
        segment_ids=["s1"],
        topic_ids=["t1"],
    )


def test_prioritizes_missing_visuals_and_enforces_spacing() -> None:
    plan = select_bounded_frames(
        source_id="src_1",
        missing_visuals=[_mv("mv1", 15_000), _mv("mv2", 18_000)],
        chapters=[_ch("ch1", 14_000), _ch("ch2", 40_000)],
        limits=FrameExtractionLimits(max_frames=12, min_spacing_ms=10_000),
    )
    assert plan.supported is True
    timestamps = [f.timestamp_ms for f in plan.frames]
    assert timestamps == [15_000, 40_000]
    assert plan.frames[0].missing_visual_ref_id == "mv1"
    assert plan.frames[0].visually_analyzed is False
    assert plan.frames[1].chapter_id == "ch2"


def test_enforces_max_frames_limit_and_determinism() -> None:
    mvs = [_mv(f"mv_{i}", i * 20_000) for i in range(25)]
    p1 = select_bounded_frames(source_id="src_2", missing_visuals=mvs)
    p2 = select_bounded_frames(source_id="src_2", missing_visuals=mvs)
    assert len(p1.frames) == DEFAULT_MAX_FRAMES
    assert [f.frame_id for f in p1.frames] == [f.frame_id for f in p2.frames]
    assert any("maximum frame limit" in w.lower() for w in p1.warnings)


def test_missing_or_invalid_timestamps_never_fabricated() -> None:
    plan = select_bounded_frames(
        source_id="src_3",
        missing_visuals=[_mv("mv_none", None), _mv("mv_neg", -100)],
        chapters=[_ch("ch_none", None)],
    )
    assert plan.supported is False
    assert plan.frames == []
    assert any("no reliable timestamps" in w.lower() for w in plan.warnings)


def test_exceeds_max_source_duration_returns_unsupported() -> None:
    plan = select_bounded_frames(
        source_id="src_4",
        missing_visuals=[_mv("mv1", 10_000)],
        source_duration_ms=999_999_999,
    )
    assert plan.supported is False
    assert plan.frames == []
    assert any("exceeds limit" in w.lower() for w in plan.warnings)
