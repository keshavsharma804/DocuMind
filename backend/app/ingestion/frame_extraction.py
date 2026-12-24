"""Phase 10D optional, bounded video frame selection and metadata representation.

Uses Phase 10B timestamps and Phase 10C missing-visual references / chapters to
select bounded candidate timestamps with zero new dependencies and zero DB migrations.
Never downloads full videos or bypasses platform restrictions.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.video_understanding import MissingVisualReference, VideoChapter

FrameExtractionStatus = Literal["selected", "extracted", "skipped", "failed"]

# Centralized Phase 10A/10D hard limits.
DEFAULT_MAX_FRAMES = 12
DEFAULT_MIN_SPACING_MS = 10_000
DEFAULT_MAX_WIDTH_PX = 1280
DEFAULT_MAX_HEIGHT_PX = 720
DEFAULT_MAX_SOURCE_DURATION_MS = 4 * 60 * 60 * 1000  # 4 hours
DEFAULT_MAX_TEMP_BYTES = 50 * 1024 * 1024  # 50 MiB


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FrameExtractionLimits(_StrictModel):
    max_frames: int = Field(default=DEFAULT_MAX_FRAMES, ge=1, le=60)
    min_spacing_ms: int = Field(default=DEFAULT_MIN_SPACING_MS, ge=0, le=300_000)
    max_width_px: int = Field(default=DEFAULT_MAX_WIDTH_PX, ge=160, le=3840)
    max_height_px: int = Field(default=DEFAULT_MAX_HEIGHT_PX, ge=120, le=2160)
    max_source_duration_ms: int = Field(default=DEFAULT_MAX_SOURCE_DURATION_MS, ge=1_000)
    max_temp_bytes: int = Field(default=DEFAULT_MAX_TEMP_BYTES, ge=1_024)


class ExtractedFrameRecord(_StrictModel):
    """Metadata-only record for a selected or extracted video frame (no raw binaries)."""

    frame_id: str
    source_id: str
    timestamp_ms: int = Field(ge=0)
    chapter_id: str | None = None
    missing_visual_ref_id: str | None = None
    extraction_method: Literal["missing_visual", "chapter_boundary"] = "missing_visual"
    status: FrameExtractionStatus = "selected"
    width_px: int | None = Field(default=None, ge=1)
    height_px: int | None = Field(default=None, ge=1)
    content_type: str | None = None
    visually_analyzed: bool = False
    reason: str | None = None


class FrameExtractionPlan(_StrictModel):
    source_id: str
    supported: bool
    frames: list[ExtractedFrameRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    limits: FrameExtractionLimits = Field(default_factory=FrameExtractionLimits)


@dataclass(frozen=True, slots=True)
class _Candidate:
    timestamp_ms: int
    chapter_id: str | None
    missing_visual_ref_id: str | None
    method: Literal["missing_visual", "chapter_boundary"]
    priority: int  # Lower is higher priority (missing visuals beat chapter boundaries).


def _stable_frame_id(source_id: str, timestamp_ms: int, method: str) -> str:
    seed = f"{source_id}|{timestamp_ms}|{method}"
    return f"frm_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:12]}"


def select_bounded_frames(
    *,
    source_id: str,
    missing_visuals: Sequence[MissingVisualReference] = (),
    chapters: Sequence[VideoChapter] = (),
    source_duration_ms: int | None = None,
    limits: FrameExtractionLimits | None = None,
) -> FrameExtractionPlan:
    """Deterministically select bounded candidate frame timestamps for visual inspection.

    Prioritizes Phase 10C missing-visual timestamps over chapter boundaries, enforces
    minimum spacing to avoid redundant frames, and never fabricates timestamps.
    """
    cfg = limits or FrameExtractionLimits()
    warnings: list[str] = []

    if source_duration_ms is not None and source_duration_ms > cfg.max_source_duration_ms:
        warnings.append(
            f"Source duration ({source_duration_ms} ms) exceeds limit "
            f"({cfg.max_source_duration_ms} ms)."
        )
        return FrameExtractionPlan(
            source_id=source_id,
            supported=False,
            frames=[],
            warnings=warnings,
            limits=cfg,
        )

    candidates: list[_Candidate] = []
    for mv in missing_visuals:
        if mv.timestamp_ms is None or mv.timestamp_ms < 0:
            continue
        candidates.append(
            _Candidate(
                timestamp_ms=mv.timestamp_ms,
                chapter_id=None,
                missing_visual_ref_id=mv.ref_id,
                method="missing_visual",
                priority=0,
            )
        )
    for ch in chapters:
        if ch.start_ms is None or ch.start_ms < 0:
            continue
        candidates.append(
            _Candidate(
                timestamp_ms=ch.start_ms,
                chapter_id=ch.chapter_id,
                missing_visual_ref_id=None,
                method="chapter_boundary",
                priority=1,
            )
        )

    if not candidates:
        warnings.append("No reliable timestamps available for bounded frame selection.")
        return FrameExtractionPlan(
            source_id=source_id,
            supported=False,
            frames=[],
            warnings=warnings,
            limits=cfg,
        )

    # Sort deterministically: higher priority first, then chronological timestamp.
    candidates.sort(key=lambda c: (c.priority, c.timestamp_ms))

    selected: list[ExtractedFrameRecord] = []
    chosen_timestamps: list[int] = []
    for cand in candidates:
        if len(selected) >= cfg.max_frames:
            warnings.append(f"Reached maximum frame limit ({cfg.max_frames}).")
            break
        if any(abs(cand.timestamp_ms - ts) < cfg.min_spacing_ms for ts in chosen_timestamps):
            continue
        chosen_timestamps.append(cand.timestamp_ms)
        selected.append(
            ExtractedFrameRecord(
                frame_id=_stable_frame_id(source_id, cand.timestamp_ms, cand.method),
                source_id=source_id,
                timestamp_ms=cand.timestamp_ms,
                chapter_id=cand.chapter_id,
                missing_visual_ref_id=cand.missing_visual_ref_id,
                extraction_method=cand.method,
                status="selected",
                visually_analyzed=False,
            )
        )

    selected.sort(key=lambda f: f.timestamp_ms)
    return FrameExtractionPlan(
        source_id=source_id,
        supported=True,
        frames=selected,
        warnings=warnings,
        limits=cfg,
    )


VisualType = Literal[
    "diagram",
    "flowchart",
    "chart",
    "table",
    "slide",
    "code",
    "ui_demo",
    "example",
    "ambiguous",
]


class VisualObservation(_StrictModel):
    """Strict, timestamp-linked visual observation produced by a VisionAnalysisProvider."""

    source_id: str
    frame_id: str
    timestamp_ms: int = Field(ge=0)
    visual_type: VisualType
    concise_description: str = Field(min_length=1, max_length=1000)
    detected_elements: list[str] = Field(default_factory=list, max_length=50)
    relationships: list[str] = Field(default_factory=list, max_length=50)
    visible_text: str | None = Field(default=None, max_length=2000)
    confidence: float = Field(ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list, max_length=20)
    analysis_provider: str = Field(min_length=1, max_length=64)
    analysis_model: str = Field(min_length=1, max_length=120)


class VisionAnalysisProvider(Protocol):
    """Provider-independent interface for analyzing an extracted video frame."""

    async def analyze_frame(
        self,
        *,
        image_bytes: bytes,
        frame: ExtractedFrameRecord,
    ) -> VisualObservation: ...


def resolve_ffmpeg_executable(ffmpeg_path: str | None = None) -> str | None:
    """Return configured or PATH-discovered FFmpeg executable without downloading."""
    if ffmpeg_path:
        return ffmpeg_path if Path(ffmpeg_path).is_file() else shutil.which(ffmpeg_path)
    return shutil.which("ffmpeg")


def extract_frames_with_ffmpeg(
    *,
    video_path: Path,
    plan: FrameExtractionPlan,
    ffmpeg_path: str | None = None,
    timeout_seconds: float = 30.0,
) -> tuple[list[ExtractedFrameRecord], dict[str, bytes], list[str]]:
    """Extract only the planned timestamps from a local video file via FFmpeg.

    Returns ``(updated_records, frame_bytes_by_id, warnings)``. Cleans up temp files
    after both success and failure. Never downloads remote videos or stores binaries
    in JSONB.
    """
    warnings: list[str] = list(plan.warnings)
    exe = resolve_ffmpeg_executable(ffmpeg_path)
    if exe is None:
        warnings.append("FFmpeg executable is unavailable; falling back to transcript-only.")
        return list(plan.frames), {}, warnings
    if not video_path.is_file():
        warnings.append("Video file does not exist or is inaccessible.")
        return list(plan.frames), {}, warnings
    if not plan.supported or not plan.frames:
        return list(plan.frames), {}, warnings

    limits = plan.limits
    updated: list[ExtractedFrameRecord] = []
    extracted_bytes: dict[str, bytes] = {}
    total_bytes = 0

    with tempfile.TemporaryDirectory(prefix="documind_frames_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for frame in plan.frames[: limits.max_frames]:
            if total_bytes >= limits.max_temp_bytes:
                warnings.append("Temporary frame storage limit reached; stopping extraction.")
                updated.append(
                    frame.model_copy(
                        update={"status": "skipped", "reason": "temp_storage_limit_reached"}
                    )
                )
                continue
            out_file = tmp_root / f"{frame.frame_id}.png"
            ts_sec = f"{frame.timestamp_ms / 1000.0:.3f}"
            vf = (
                f"scale=w='min({limits.max_width_px},iw)':"
                f"h='min({limits.max_height_px},ih)':force_original_aspect_ratio=decrease"
            )
            cmd = [
                exe,
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                ts_sec,
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                vf,
                "-y",
                str(out_file),
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                warnings.append(f"FFmpeg timed out extracting frame {frame.frame_id}.")
                updated.append(
                    frame.model_copy(update={"status": "failed", "reason": "extraction_timeout"})
                )
                continue

            if proc.returncode != 0 or not out_file.is_file():
                warnings.append(f"FFmpeg failed extracting frame {frame.frame_id}.")
                updated.append(
                    frame.model_copy(update={"status": "failed", "reason": "ffmpeg_error"})
                )
                continue

            raw = out_file.read_bytes()
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                updated.append(
                    frame.model_copy(update={"status": "failed", "reason": "invalid_png"})
                )
                continue
            if total_bytes + len(raw) > limits.max_temp_bytes:
                warnings.append("Frame exceeds remaining temporary storage budget.")
                updated.append(
                    frame.model_copy(
                        update={"status": "skipped", "reason": "temp_storage_limit_reached"}
                    )
                )
                continue

            with Image.open(out_file) as img:
                w, h = img.size
            total_bytes += len(raw)
            extracted_bytes[frame.frame_id] = raw
            updated.append(
                frame.model_copy(
                    update={
                        "status": "extracted",
                        "width_px": w,
                        "height_px": h,
                        "content_type": "image/png",
                        "visually_analyzed": False,
                    }
                )
            )
    return updated, extracted_bytes, warnings
