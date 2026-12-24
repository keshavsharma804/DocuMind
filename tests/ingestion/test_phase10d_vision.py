"""Phase 10D vision provider and pipeline tests.

All provider calls are mocked with ``httpx.MockTransport`` so ordinary tests are
offline and deterministic. Live API verification is reported separately in the
verification document and never commits credentials.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.generation.providers import ProviderError
from app.ingestion.frame_extraction import (
    ExtractedFrameRecord,
    VisualObservation,
)
from app.ingestion.vision_analysis import VisionAnalyzer
from app.ingestion.vision_providers import (
    GeminiVisionProvider,
    GroqVisionProvider,
    VisionAnalysisFallback,
    build_vision_provider,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _frame() -> ExtractedFrameRecord:
    return ExtractedFrameRecord(
        frame_id="frm_abc123def456",
        source_id="src_1",
        timestamp_ms=15000,
        chapter_id=None,
        missing_visual_ref_id=None,
        extraction_method="missing_visual",
        status="extracted",
        width_px=640,
        height_px=360,
        content_type="image/png",
        visually_analyzed=False,
    )


def _image_bytes() -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 50


def _vision_draft_json() -> str:
    return json.dumps(
        {
            "source_id": "src_1",
            "frame_id": "frm_abc123def456",
            "timestamp_ms": 15000,
            "visual_type": "diagram",
            "concise_description": "Architecture diagram with client, API and database boxes.",
            "detected_elements": ["client", "API", "PostgreSQL"],
            "relationships": ["client -> API", "API -> PostgreSQL"],
            "visible_text": "Client API PostgreSQL",
            "confidence": 0.9,
            "limitations": ["Small text slightly blurred"],
            "analysis_provider": "gemini",
            "analysis_model": "gemini-2.5-flash",
        }
    )


def _vision_draft_json() -> str:
    """Model-facing observation payload (identity fields added server-side)."""
    return json.dumps(
        {
            "visual_type": "diagram",
            "concise_description": "Architecture diagram with client, API and database boxes.",
            "detected_elements": ["client", "API", "PostgreSQL"],
            "relationships": ["client -> API", "API -> PostgreSQL"],
            "visible_text": "Client API PostgreSQL",
            "confidence": 0.9,
            "limitations": ["Small text slightly blurred"],
        }
    )


@dataclass
class FakeResponse:
    status_code: int
    text: str
    content: bytes


def _make_transport(handler) -> httpx.MockTransport:
    def handler_wrapper(request: httpx.Request) -> httpx.Response:
        result = handler(request)
        if isinstance(result, FakeResponse):
            return httpx.Response(
                status_code=result.status_code,
                text=result.text,
                content=result.content,
                request=request,
            )
        return result
    return httpx.MockTransport(handler_wrapper)


def _gemini_handler(payload_text: str, status_code: int = 200):
    def handler(request: httpx.Request):
        if status_code >= 400:
            return httpx.Response(
                status_code=status_code,
                text=json.dumps({"error": {"message": "boom"}}),
                request=request,
            )
        return httpx.Response(
            status_code=200,
            text=json.dumps(
                {
                    "candidates": [
                        {
                            "content": {"parts": [{"text": payload_text}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 120,
                        "candidatesTokenCount": 80,
                    },
                }
            ),
            request=request,
        )

    return handler


def _groq_handler(payload_text: str, status_code: int = 200):
    def handler(request: httpx.Request):
        if status_code >= 400:
            return httpx.Response(
                status_code=status_code,
                text=json.dumps({"error": {"message": "boom"}}),
                request=request,
            )
        return httpx.Response(
            status_code=200,
            text=json.dumps(
                {
                    "choices": [
                        {
                            "message": {"content": payload_text},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 80},
                }
            ),
            request=request,
        )

    return handler


# ---------------------------------------------------------------------------
# Gemini adapter
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gemini_analyzes_image_and_validates_observation():
    payload_text = _vision_draft_json()
    handler = _gemini_handler(payload_text)
    provider = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    observation = await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert isinstance(observation, VisualObservation)
    assert observation.visual_type == "diagram"
    assert observation.confidence == 0.9
    assert observation.analysis_provider == "gemini"
    assert observation.analysis_model == "gemini-2.5-flash"
    # Identity fields are authoritative (from the frame), not echoed from the model.
    assert observation.source_id == "src_1"
    assert observation.frame_id == "frm_abc123def456"
    assert observation.timestamp_ms == 15000
    assert observation.limitations == ["Small text slightly blurred"]


@pytest.mark.asyncio
async def test_gemini_sends_image_as_inline_data():
    payload_text = _vision_draft_json()
    handler = _gemini_handler(payload_text)
    captured: dict[str, Any] = {}

    def capturing_handler(request: httpx.Request):
        captured["body"] = json.loads(request.content.decode())
        captured["headers"] = dict(request.headers)
        return handler(request)

    provider = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(capturing_handler),
    )
    await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    body = captured["body"]
    parts = body["contents"][0]["parts"]
    inline = [p for p in parts if "inlineData" in p]
    assert len(inline) == 1
    assert inline[0]["inlineData"]["mimeType"] == "image/png"
    assert base64.b64decode(inline[0]["inlineData"]["data"]) == _image_bytes()
    assert captured["headers"]["x-goog-api-key"] == "test-gemini-key"


@pytest.mark.asyncio
async def test_gemini_invalid_model_output_rejected():
    def handler(request: httpx.Request):
        return httpx.Response(
            status_code=200,
            text=json.dumps(
                {
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "not json at all"}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
                }
            ),
            request=request,
        )

    provider = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    with pytest.raises(ProviderError) as excinfo:
        await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert excinfo.value.code in {"invalid_response", "schema_validation_error"}


@pytest.mark.asyncio
async def test_gemini_auth_error_is_not_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request):
        calls["n"] += 1
        return httpx.Response(
            status_code=401,
            text=json.dumps({"error": {"message": "invalid key"}}),
            request=request,
        )

    provider = GeminiVisionProvider(
        api_key="bad-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=3,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    with pytest.raises(ProviderError) as excinfo:
        await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert excinfo.value.code == "provider_not_configured"
    assert excinfo.value.retryable is False
    assert calls["n"] == 1  # no retries on auth failure


@pytest.mark.asyncio
async def test_gemini_timeout_is_retried_and_then_falls_back():
    calls = {"n": 0}

    def handler(request: httpx.Request):
        calls["n"] += 1
        raise httpx.TimeoutException("timeout")

    provider = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=1.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    with pytest.raises(ProviderError) as excinfo:
        await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert excinfo.value.code == "provider_timeout"
    assert calls["n"] == 2  # initial + 1 retry


# ---------------------------------------------------------------------------
# Groq adapter
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groq_analyzes_image_and_validates_observation():
    payload_text = _vision_draft_json()
    handler = _groq_handler(payload_text)
    provider = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    observation = await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert isinstance(observation, VisualObservation)
    assert observation.visual_type == "diagram"
    assert observation.analysis_provider == "groq"
    assert observation.analysis_model == "qwen-2.5-vl-32b"


@pytest.mark.asyncio
async def test_groq_sends_image_as_data_uri():
    payload_text = _vision_draft_json()
    handler = _groq_handler(payload_text)
    captured: dict[str, Any] = {}

    def capturing_handler(request: httpx.Request):
        captured["body"] = json.loads(request.content.decode())
        captured["headers"] = dict(request.headers)
        return handler(request)

    provider = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(capturing_handler),
    )
    await provider.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    body = captured["body"]
    user_content = body["messages"][-1]["content"]
    image_parts = [p for p in user_content if p.get("type") == "image_url"]
    assert len(image_parts) == 1
    assert image_parts[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert base64.b64decode(image_parts[0]["image_url"]["url"].split(",", 1)[1]) == _image_bytes()
    auth = (
        captured["headers"].get("authorization")
        or captured["headers"].get("Authorization")
        or ""
    )
    assert auth == "Bearer test-groq-key"


# ---------------------------------------------------------------------------
# Fallback behavior
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fallback_uses_primary_on_success():
    payload_text = _vision_draft_json()
    primary_handler = _gemini_handler(payload_text)
    primary = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(primary_handler),
    )
    fallback = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
    )
    coordinator = VisionAnalysisFallback(primary=primary, fallback=fallback)
    observation = await coordinator.analyze_frame(
        image_bytes=_image_bytes(), frame=_frame()
    )
    assert observation.analysis_provider == "gemini"


@pytest.mark.asyncio
async def test_fallback_engages_on_recoverable_primary_failure():
    # Primary: first call rate-limited, recovers on fallback (Groq succeeds).
    primary_calls = {"n": 0}

    def primary_handler(request: httpx.Request):
        primary_calls["n"] += 1
        if primary_calls["n"] == 1:
            return httpx.Response(
                status_code=429,
                text=json.dumps({"error": {"message": "rate limited"}}),
                request=request,
            )
        return httpx.Response(
            status_code=200,
            text=json.dumps(
                {
                    "candidates": [
                        {
                            "content": {"parts": [{"text": _vision_draft_json()}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
                }
            ),
            request=request,
        )

    primary = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=0,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(primary_handler),
    )
    fallback_handler = _groq_handler(_vision_draft_json())
    fallback = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(fallback_handler),
    )
    coordinator = VisionAnalysisFallback(primary=primary, fallback=fallback)
    observation = await coordinator.analyze_frame(
        image_bytes=_image_bytes(), frame=_frame()
    )
    assert observation.analysis_provider == "groq"
    assert primary_calls["n"] == 1  # primary failed once (recoverable), fallback used


@pytest.mark.asyncio
async def test_no_fallback_on_auth_error():
    def primary_handler(request: httpx.Request):
        return httpx.Response(
            status_code=401,
            text=json.dumps({"error": {"message": "invalid key"}}),
            request=request,
        )

    primary = GeminiVisionProvider(
        api_key="bad-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(primary_handler),
    )
    fallback = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
    )
    coordinator = VisionAnalysisFallback(primary=primary, fallback=fallback)
    with pytest.raises(ProviderError) as excinfo:
        await coordinator.analyze_frame(image_bytes=_image_bytes(), frame=_frame())
    assert excinfo.value.code == "provider_not_configured"


@pytest.mark.asyncio
async def test_both_providers_failure_raises():
    def handler(request: httpx.Request):
        return httpx.Response(
            status_code=503,
            text=json.dumps({"error": {"message": "unavailable"}}),
            request=request,
        )

    primary = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=0,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    fallback = GroqVisionProvider(
        api_key="test-groq-key",
        model="qwen-2.5-vl-32b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30.0,
        max_retries=0,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    coordinator = VisionAnalysisFallback(primary=primary, fallback=fallback)
    with pytest.raises(ProviderError):
        await coordinator.analyze_frame(image_bytes=_image_bytes(), frame=_frame())


# ---------------------------------------------------------------------------
# Missing credentials
# ---------------------------------------------------------------------------


def test_build_vision_provider_returns_none_without_credentials():
    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        gemini_api_key=None,
        groq_api_key=None,
        vision_primary_provider="auto",
    )
    result = build_vision_provider(settings)
    assert result is None


def test_build_vision_provider_gemini_primary_groq_fallback():
    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        gemini_api_key="test-gemini-key",
        groq_api_key="test-groq-key",
        vision_primary_provider="auto",
        vision_fallback_provider="groq",
        vision_primary_model="gemini-2.5-flash",
        vision_fallback_model="qwen-2.5-vl-32b",
    )
    result = build_vision_provider(settings)
    assert result is not None
    assert result.primary.provider_name == "gemini"
    assert result.primary.model == "gemini-2.5-flash"
    assert result.fallback is not None
    assert result.fallback.provider_name == "groq"
    assert result.fallback.model == "qwen-2.5-vl-32b"


# ---------------------------------------------------------------------------
# Frame-to-vision pipeline
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analyze_extracted_frames_without_provider_skips_gracefully():
    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        gemini_api_key=None,
        groq_api_key=None,
        vision_primary_provider="auto",
    )
    analyzer = VisionAnalyzer.from_settings(settings)
    result = await analyzer.analyze(
        frames=[_frame()],
        frame_bytes={"frm_abc123def456": _image_bytes()},
        source_id="src_1",
    )
    assert result.provider_used is None
    assert result.model_used is None
    assert result.total_requests == 0
    assert result.frames[0].visually_analyzed is False
    assert any("not configured" in w.lower() for w in result.warnings)


@pytest.mark.asyncio
async def test_analyze_extracted_frames_pipeline():
    payload_text = _vision_draft_json()
    handler = _gemini_handler(payload_text)
    provider = GeminiVisionProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=30.0,
        max_retries=1,
        retry_backoff_seconds=0.1,
        max_tokens=1024,
        max_image_size_bytes=1_000_000,
        transport=_make_transport(handler),
    )
    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        gemini_api_key="test-gemini-key",
        groq_api_key=None,
        vision_primary_provider="gemini",
        vision_primary_model="gemini-2.5-flash",
        vision_max_requests_per_source=12,
        vision_max_total_duration_seconds=120,
    )
    analyzer = VisionAnalyzer(settings=settings, provider=provider)
    result = await analyzer.analyze(
        frames=[_frame()],
        frame_bytes={"frm_abc123def456": _image_bytes()},
        source_id="src_1",
    )
    assert result.provider_used == "gemini"
    assert result.model_used == "gemini-2.5-flash"
    assert result.total_requests == 1
    assert len(result.observations) == 1
    assert result.observations[0].visual_type == "diagram"
    assert result.frames[0].visually_analyzed is True


@pytest.mark.asyncio
async def test_analyze_extracted_frames_missing_bytes_stays_unanalyzed():
    settings = Settings(
        postgres_user="u",
        postgres_password="p",
        gemini_api_key="test-gemini-key",
        vision_primary_provider="gemini",
        vision_primary_model="gemini-2.5-flash",
    )
    analyzer = VisionAnalyzer.from_settings(settings)
    # provider will be built but no bytes supplied -> frame stays unanalyzed
    result = await analyzer.analyze(
        frames=[_frame()],
        frame_bytes={},
        source_id="src_1",
    )
    assert result.frames[0].visually_analyzed is False
    assert result.total_requests == 0


# ---------------------------------------------------------------------------
# VisualObservation persistence through the bundle
# ---------------------------------------------------------------------------


def test_visual_observation_persists_in_video_knowledge_bundle():
    obs = VisualObservation(
        source_id="src_1",
        frame_id="frm_abc123def456",
        timestamp_ms=15000,
        visual_type="chart",
        concise_description="Bar chart showing quarterly revenue.",
        detected_elements=["bars", "axis"],
        relationships=[],
        visible_text="Q1 Q2 Q3 Q4",
        confidence=0.8,
        limitations=[],
        analysis_provider="gemini",
        analysis_model="gemini-2.5-flash",
    )
    from app.ingestion.video_understanding import VideoKnowledgeBundle

    bundle = VideoKnowledgeBundle(visual_observations=[obs.model_dump(mode="json")])
    assert len(bundle.visual_observations) == 1
    assert bundle.visual_observations[0]["visual_type"] == "chart"


# ---------------------------------------------------------------------------
# Document-generation context integration
# ---------------------------------------------------------------------------


def test_generation_runner_accepts_visual_observations():
    from app.generation.engine import GenerationRunner
    from app.generation.providers import HeuristicGenerationProvider
    from app.planning.schemas import (
        DocumentCreationSpec,
        DocumentPlanContent,
        InformationProvenance,
        PlanConfiguration,
        SourceAnalysisSummary,
    )

    plan = DocumentPlanContent.model_construct(
        plan_id="plan_1",
        project_id="proj_1",
        task_type="generate_from_sources",
        document_type="technical_report",
        title="Test",
        target_audience="developers",
        detail_level="standard",
        expected_output_format="markdown",
        sections=[],
        information_provenance=InformationProvenance.model_construct(user_supplied=[]),
        configuration=PlanConfiguration.model_construct(
            detail_level="standard",
            document_type="technical_report",
            tone="professional",
            language="en",
            citation_required=False,
            source_grounding_required=True,
            allow_explanations=False,
            diagram_preference="auto",
            requested_diagram_types=[],
            creation_spec=DocumentCreationSpec.model_construct(
                purpose=None,
                audience_preset=None,
                content_requirements=[],
                writing_style="professional",
                reading_level="standard",
                terminology_preferences=None,
                additional_instructions=None,
                structure_mode="auto",
            ),
        ),
        source_analysis=SourceAnalysisSummary.model_construct(
            selected_sources=[],
            conflicts=[],
            missing_information=[],
            document_type_reason="test",
            source_types=[],
            selected_source_ids=[],
            context_chars=0,
            truncated=False,
        ),
    )
    runner = GenerationRunner(
        plan_id="plan_1",
        project_id="proj_1",
        generation_id=None,
        plan=plan,
        sources=[],
        settings=Settings(
            postgres_user="u",
            postgres_password="p",
            gemini_api_key=None,
            groq_api_key=None,
        ),
        provider=HeuristicGenerationProvider(),
        allow_explanations=False,
        visual_observations={
            "src_1": [
                {
                    "source_id": "src_1",
                    "frame_id": "frm_1",
                    "timestamp_ms": 15000,
                    "visual_type": "diagram",
                    "concise_description": "A flowchart of the login flow.",
                    "detected_elements": ["login button", "token endpoint"],
                    "relationships": ["login button -> token endpoint"],
                    "visible_text": "Login",
                    "confidence": 0.85,
                    "limitations": [],
                    "analysis_provider": "gemini",
                    "analysis_model": "gemini-2.5-flash",
                }
            ],
        },
    )
    assert runner.visual_observations["src_1"][0]["visual_type"] == "diagram"
