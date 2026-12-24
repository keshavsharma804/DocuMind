"""Phase 10D extension tests: FFmpeg frame extraction, VisualObservation & bundle integration."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from app.ingestion.frame_extraction import (
    ExtractedFrameRecord,
    FrameExtractionLimits,
    VisualObservation,
    extract_frames_with_ffmpeg,
    resolve_ffmpeg_executable,
    select_bounded_frames,
)
from app.ingestion.video_understanding import (
    MissingVisualReference,
    VideoKnowledgeBundle,
)
from pydantic import ValidationError


def _mv(ref_id: str, ts: int) -> MissingVisualReference:
    return MissingVisualReference(
        ref_id=ref_id,
        ref_type="diagram",
        transcript_text="Look at this diagram.",
        timestamp_ms=ts,
        segment_ids=["s1"],
        explanation="Diagram absent from transcript.",
    )


def test_missing_ffmpeg_falls_back_cleanly(tmp_path: Path) -> None:
    dummy = tmp_path / "video.mp4"
    dummy.write_bytes(b"not a real video")
    plan = select_bounded_frames(source_id="src_1", missing_visuals=[_mv("mv1", 1000)])
    frames, blobs, warnings = extract_frames_with_ffmpeg(
        video_path=dummy,
        plan=plan,
        ffmpeg_path="nonexistent_ffmpeg_binary_xyz",
    )
    assert blobs == {}
    assert len(frames) == 1
    assert frames[0].status == "selected"
    assert any("unavailable" in w.lower() for w in warnings)


def test_visual_observation_strict_validation_and_bundle_integration() -> None:
    obs = VisualObservation(
        source_id="src_1",
        frame_id="frm_1",
        timestamp_ms=5000,
        visual_type="diagram",
        concise_description="Architecture diagram showing API and PostgreSQL.",
        detected_elements=["API", "PostgreSQL"],
        relationships=["API -> PostgreSQL"],
        visible_text="FastAPI",
        confidence=0.88,
        limitations=["Minor label slightly blurred"],
        analysis_provider="mock",
        analysis_model="mock-vision-v1",
    )
    assert obs.visual_type == "diagram"
    bundle = VideoKnowledgeBundle(visual_observations=[obs.model_dump(mode="json")])
    assert len(bundle.visual_observations) == 1

    with pytest.raises(ValidationError):
        VisualObservation(
            source_id="src_1",
            frame_id="frm_1",
            timestamp_ms=5000,
            visual_type="diagram",
            concise_description="Bad confidence",
            confidence=1.5,
            analysis_provider="mock",
            analysis_model="mock-vision-v1",
        )


def test_actual_ffmpeg_extraction_on_local_synthetic_fixture(tmp_path: Path) -> None:
    exe = resolve_ffmpeg_executable()
    if exe is None:
        pytest.skip("FFmpeg not installed in this environment.")

    video_path = tmp_path / "sample.mp4"
    gen = subprocess.run(
        [
            exe,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=640x360:rate=5",
            "-y",
            str(video_path),
        ],
        capture_output=True,
        timeout=15,
        check=False,
    )
    if gen.returncode != 0 or not video_path.is_file():
        pytest.skip("FFmpeg lavfi fixture generation unavailable.")

    plan = select_bounded_frames(
        source_id="src_local",
        missing_visuals=[_mv("mv1", 500)],
        limits=FrameExtractionLimits(max_frames=12, min_spacing_ms=10_000, max_width_px=320),
    )
    frames, blobs, _warnings = extract_frames_with_ffmpeg(video_path=video_path, plan=plan)
    assert len(frames) == 1
    assert isinstance(frames[0], ExtractedFrameRecord)
    assert frames[0].status == "extracted"
    assert frames[0].content_type == "image/png"
    assert frames[0].width_px is not None and frames[0].width_px <= 320
    assert frames[0].visually_analyzed is False
    assert blobs[frames[0].frame_id].startswith(b"\x89PNG\r\n\x1a\n")
