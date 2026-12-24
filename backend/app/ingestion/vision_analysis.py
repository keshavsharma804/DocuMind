"""Phase 10D vision analysis pipeline.

Runs validated Gemini/Groq visual inference over extracted video frames with
bounded cost and resource controls. Frames are only sent to a vision provider
when there are useful visual candidates and credentials are available. Results
are validated against :class:`VisualObservation`; ``visually_analyzed`` is set
to ``True`` only for frames that receive a valid provider response.

No raw image binaries are stored in JSONB or logged.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.ingestion.frame_extraction import (
    ExtractedFrameRecord,
    VisionAnalysisProvider,
    VisualObservation,
)
from app.ingestion.vision_providers import build_vision_provider

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class VisionAnalysisResult:
    """Outcome of running vision analysis over a set of extracted frames."""

    frames: list[ExtractedFrameRecord]
    observations: list[VisualObservation]
    warnings: list[str]
    provider_used: str | None
    model_used: str | None
    total_requests: int
    total_latency_ms: int
    total_cost_usd: float | None


class VisionAnalyzer:
    """Coordinates bounded visual analysis of extracted frames."""

    def __init__(self, settings: Settings, provider: VisionAnalysisProvider | None) -> None:
        self.settings = settings
        self.provider = provider
        self._started = time.perf_counter()

    @classmethod
    def from_settings(cls, settings: Settings) -> VisionAnalyzer:
        provider = build_vision_provider(settings)
        return cls(settings=settings, provider=provider)

    def _elapsed_ms(self) -> int:
        return max(0, int((time.perf_counter() - self._started) * 1000))

    def _within_duration_budget(self) -> bool:
        return self._elapsed_ms() < self.settings.vision_max_total_duration_seconds * 1000

    def _provider_usage(self) -> Any | None:
        return getattr(self.provider, "_last_usage", None) if self.provider else None

    def _provider_latency(self) -> int:
        return int(getattr(self.provider, "_last_latency_ms", 0) or 0)

    async def analyze(
        self,
        *,
        frames: list[ExtractedFrameRecord],
        frame_bytes: dict[str, bytes],
        source_id: str,
    ) -> VisionAnalysisResult:
        """Analyze extracted frames, returning updated records and observations.

        Frames that cannot be analyzed (no provider, missing bytes, provider
        error, budget exceeded) keep ``visually_analyzed=False`` and are
        recorded in warnings, never as a hard failure.
        """
        warnings: list[str] = []
        observations: list[VisualObservation] = []
        updated: list[ExtractedFrameRecord] = []
        total_requests = 0
        total_latency_ms = 0
        total_cost_usd: float | None = 0.0
        provider_used: str | None = None
        model_used: str | None = None

        if self.provider is None:
            warnings.append(
                "Vision provider is not configured; frames remain transcript-only."
            )
            return VisionAnalysisResult(
                frames=list(frames),
                observations=[],
                warnings=warnings,
                provider_used=None,
                model_used=None,
                total_requests=0,
                total_latency_ms=0,
                total_cost_usd=None,
            )

        if not self._within_duration_budget():
            warnings.append("Vision analysis duration budget exhausted before any frame.")
            return VisionAnalysisResult(
                frames=list(frames),
                observations=[],
                warnings=warnings,
                provider_used=None,
                model_used=None,
                total_requests=0,
                total_latency_ms=0,
                total_cost_usd=None,
            )

        request_budget = self.settings.vision_max_requests_per_source
        analyzed_count = 0

        for frame in frames:
            if analyzed_count >= request_budget:
                warnings.append(
                    f"Vision request limit ({request_budget}) reached for source {source_id}."
                )
                updated.append(
                    frame.model_copy(
                        update={
                            "status": "skipped",
                            "reason": "vision_request_limit_reached",
                            "visually_analyzed": False,
                        }
                    )
                )
                continue

            image_bytes = frame_bytes.get(frame.frame_id)
            if image_bytes is None:
                # Frame was not successfully extracted (e.g. FFmpeg unavailable).
                updated.append(frame)
                continue

            if not self._within_duration_budget():
                warnings.append("Vision duration budget reached; stopping frame analysis.")
                updated.append(frame)
                continue

            started = time.perf_counter()
            try:
                observation = await self.provider.analyze_frame(
                    image_bytes=image_bytes, frame=frame
                )
            except Exception as exc:  # provider errors are explicit limitations
                provider_name = getattr(self.provider, "provider_name", "vision")
                latency_ms = max(0, int((time.perf_counter() - started) * 1000))
                total_latency_ms += latency_ms
                warnings.append(
                    f"Vision analysis failed for frame {frame.frame_id} "
                    f"({provider_name}): {exc}"
                )
                updated.append(
                    frame.model_copy(
                        update={
                            "status": "failed",
                            "reason": "vision_provider_error",
                            "visually_analyzed": False,
                        }
                    )
                )
                continue

            # Capture usage/cost/latency from the provider that served the request.
            usage = self._provider_usage()
            latency_ms = self._provider_latency() or max(
                0, int((time.perf_counter() - started) * 1000)
            )
            total_latency_ms += latency_ms
            total_requests += 1
            analyzed_count += 1

            cost = getattr(usage, "cost_usd", None) if usage is not None else None
            if cost is not None:
                total_cost_usd = (
                    None
                    if total_cost_usd is None
                    else round((total_cost_usd or 0.0) + cost, 8)
                )
            provider_used = (
                observation.analysis_provider
                or getattr(self.provider, "provider_name", None)
                or "vision"
            )
            model_used = observation.analysis_model or getattr(
                self.provider, "model", None
            )

            updated.append(
                frame.model_copy(
                    update={
                        "status": "extracted",
                        "visually_analyzed": True,
                        "content_type": "image/png",
                    }
                )
            )
            observations.append(observation)

        if total_cost_usd == 0.0:
            total_cost_usd = None
        return VisionAnalysisResult(
            frames=updated,
            observations=observations,
            warnings=warnings,
            provider_used=provider_used,
            model_used=model_used,
            total_requests=total_requests,
            total_latency_ms=total_latency_ms,
            total_cost_usd=total_cost_usd,
        )


async def analyze_extracted_frames(
    *,
    settings: Settings,
    frames: list[ExtractedFrameRecord],
    frame_bytes: dict[str, bytes],
    source_id: str,
) -> VisionAnalysisResult:
    """Convenience entry point: build analyzer from settings and run analysis."""
    analyzer = VisionAnalyzer.from_settings(settings)
    return await analyzer.analyze(
        frames=frames, frame_bytes=frame_bytes, source_id=source_id
    )
