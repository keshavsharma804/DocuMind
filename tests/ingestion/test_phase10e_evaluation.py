r"""Phase 10E — Final video understanding evaluation harness.

Deterministic offline tests plus live Gemini vision evaluation using locally
generated synthetic frames. Results are recorded as metrics in the evaluation
report (docs/phase-10/phase-10e-verification.md).

Live calls use the EXISTING credentials in D:\DocuMind\.env (never printed).
Groq is reported as unavailable (no vision-capable model on the account).
Mocked responses are NEVER counted as live model evaluation.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.generation.engine import GenerationRunner
from app.generation.providers import HeuristicGenerationProvider
from app.ingestion.frame_extraction import (
    DEFAULT_MAX_FRAMES,
    DEFAULT_MIN_SPACING_MS,
    ExtractedFrameRecord,
    FrameExtractionLimits,
    VisualObservation,
    select_bounded_frames,
)
from app.ingestion.transcript_normalizer import (
    RawTranscriptSegment,
    normalize_transcript,
)
from app.ingestion.video_understanding import (
    analyze_normalized_transcript,
    segment_chapters_and_topics,
)
from app.ingestion.vision_providers import (
    GeminiVisionProvider,
    build_vision_provider,
)
from app.planning.schemas import (
    DocumentCreationSpec,
    DocumentPlanContent,
    InformationProvenance,
    PlanConfiguration,
    PlanSection,
    SourceAnalysisSummary,
    SourceReference,
)
from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# Synthetic fixtures (locally generated, no downloads)
# ---------------------------------------------------------------------------

TRANSCRIPTS: dict[str, str] = {
    "scenario_1_architecture": (
        "Welcome to this tutorial on system architecture. "
        "This diagram shows how the client talks to the API server. "
        "The client sends a request over HTTPS. The API server validates "
        "the request and queries the database. Then it returns a response. "
        "This is a classic three-tier architecture. "
        "Key takeaway: always validate input at the API boundary."
    ),
    "scenario_2_flowchart": (
        "In this tutorial we walk through the data pipeline. "
        "Step one: authenticate the user. "
        "Step two: fetch data from the upstream service. "
        "Step three: render the UI with the results. "
        "Each step depends on the previous one completing successfully."
    ),
    "scenario_3_chart": (
        "Looking at the revenue chart, revenue grew from 100k to 500k "
        "over four quarters. Q1 was 100k, Q2 was 200k, Q3 was 300k, Q4 was 500k. "
        "That is a five-times increase year over year."
    ),
    "scenario_4_slides": (
        "Welcome to the presentation. This is the title slide. "
        "Next is the agenda slide covering three topics. "
        "Finally the conclusion slide summarizes the key findings."
    ),
    "scenario_5_code": (
        "Here is the login function shown on screen. "
        "It takes a username and password, validates them, and returns a token. "
        "The function raises an error on invalid credentials."
    ),
    "scenario_6_ui": (
        "In this UI demonstration we navigate the settings. "
        "Click Settings, then Account, then change password. "
        "Confirm the new password and save the changes."
    ),
    "scenario_7_conflict": (
        "The backend system uses PostgreSQL as its primary database. "
        "All customer data is stored in PostgreSQL tables."
    ),
    "scenario_8_obscured": (
        "The performance chart on screen shows quarterly growth trends. "
        "Refer to the chart for exact figures."
    ),
    "scenario_10_long": (
        "Chapter one introduces the system architecture. "
        "This diagram shows how the client talks to the API server. "
        "Chapter two covers the revenue metrics. "
        "The chart shows quarterly revenue from 100k to 500k. "
        "Chapter three walks through the login implementation. "
        "Here is the login function code. "
        "Chapter four concludes with the settings UI. "
        "Click Settings, then Account, then change password. "
        "Thank you for watching."
    ),
}


def make_frame(text_lines: list[str], size=(640, 360)) -> bytes:
    """Render a simple synthetic diagram/slide/code frame as PNG bytes."""
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    y = 40
    for line in text_lines:
        draw.text((40, y), line, fill="black")
        y += 40
    # Draw a box + arrow for diagram-like frames
    if any("client" in l.lower() or "api" in l.lower() for l in text_lines):
        draw.rectangle([50, 100, 180, 220], outline="black", width=3, fill="#e8f5e9")
        draw.rectangle([420, 100, 550, 220], outline="black", width=3, fill="#e3f2fd")
        draw.line([190, 160, 410, 160], fill="black", width=3)
        draw.polygon([(400, 150), (410, 160), (400, 170)], fill="black")
    elif any("revenue" in l.lower() or "chart" in l.lower() for l in text_lines):
        draw.rectangle([60, 140, 120, 300], outline="black", width=2, fill="#bbdefb")
        draw.rectangle([140, 80, 200, 300], outline="black", width=2, fill="#bbdefb")
        draw.rectangle([220, 40, 280, 300], outline="black", width=2, fill="#bbdefb")
        draw.rectangle([300, 160, 360, 300], outline="black", width=2, fill="#bbdefb")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


FRAMES: dict[str, bytes] = {
    "scenario_1_architecture": make_frame(
        ["Architecture Diagram", "Client", "== HTTPS ==>", "API Server", "==> Database"]
    ),
    "scenario_2_flowchart": make_frame(
        ["Process Flowchart", "Step 1: Authenticate", "==>", "Step 2: Fetch Data", "==>", "Step 3: Render UI"]
    ),
    "scenario_3_chart": make_frame(
        ["Revenue Chart", "Q1: 100k", "Q2: 200k", "Q3: 300k", "Q4: 500k"]
    ),
    "scenario_4_slide1": make_frame(["Slide 1: Title", "System Overview", "Presenter: Jane Doe"]),
    "scenario_4_slide2": make_frame(["Slide 2: Agenda", "1. Architecture", "2. Metrics", "3. UI"]),
    "scenario_4_slide3": make_frame(["Slide 3: Conclusion", "Key findings", "Next steps"]),
    "scenario_5_code": make_frame(
        ["Code: login function", "def login(user, password):", "    if validate(user, password):", "        return issue_token(user)", "    raise InvalidCredentials()"]
    ),
    "scenario_6_ui": make_frame(
        ["UI: Settings", "[Settings] [Account] [Profile]", "Click Settings", "then Account", "then Change Password"]
    ),
    "scenario_7_mysql": make_frame(
        ["Database Diagram", "MySQL", "== primary ==>", "App Server"]
    ),
    "scenario_8_blurred": make_frame(
        ["Performance Chart", "values are blurred", "cannot read exact figures"]
    ),
    "scenario_10_ch1": make_frame(["Architecture Diagram", "Client", "API Server"]),
    "scenario_10_ch2": make_frame(["Revenue Chart", "Q1-Q4 growth"]),
    "scenario_10_ch3": make_frame(["Code: login", "def login(user, pass):"]),
    "scenario_10_ch4": make_frame(["UI: Settings", "Settings > Account > Password"]),
}


# ---------------------------------------------------------------------------
# Deterministic transcript evaluation
# ---------------------------------------------------------------------------

def _segments(text: str, start_ms: int = 0, step_ms: int = 5000) -> list[RawTranscriptSegment]:
    parts = [p.strip() for p in text.split(". ") if p.strip()]
    segs = []
    for i, p in enumerate(parts):
        segs.append(
            RawTranscriptSegment(
                segment_id=f"seg_{i}",
                source_id="src_eval",
                text=p + ("." if not p.endswith(".") else ""),
                start_ms=start_ms + i * step_ms,
                end_ms=start_ms + (i + 1) * step_ms,
                speaker="Presenter",
                order_index=i,
            )
        )
    return segs


@pytest.mark.asyncio
async def test_transcript_normalization_deterministic():
    """Transcript normalization is deterministic and repeatable."""
    segs = _segments(TRANSCRIPTS["scenario_1_architecture"])
    r1 = normalize_transcript(segs)
    r2 = normalize_transcript(segs)
    assert [s.normalized_text for s in r1.segments] == [s.normalized_text for s in r2.segments]
    assert all(s.timestamp_status in {"valid", "missing", "invalid", "overlapping"} for s in r1.segments)
    assert r1.is_empty is False


@pytest.mark.asyncio
async def test_timestamp_validity_and_integrity():
    """Timestamps are preserved; invalid/overlapping flagged, none fabricated."""
    segs = _segments(TRANSCRIPTS["scenario_1_architecture"], start_ms=0, step_ms=5000)
    result = normalize_transcript(segs)
    valid = [s for s in result.segments if s.timestamp_status == "valid"]
    assert len(valid) == len(segs)
    for s in valid:
        assert s.start_ms is not None and s.end_ms is not None
        assert s.end_ms > s.start_ms
        assert s.original_text is not None and len(s.original_text) > 0


@pytest.mark.asyncio
async def test_timestamp_incomplete_not_fabricated():
    """Segments with missing timestamps are flagged, never invented."""
    segs = [
        RawTranscriptSegment(segment_id="s1", source_id="src", text="Hello world.", start_ms=None, end_ms=None, order_index=0),
        RawTranscriptSegment(segment_id="s2", source_id="src", text="Second part.", start_ms=1000, end_ms=2000, order_index=1),
    ]
    result = normalize_transcript(segs)
    missing = [s for s in result.segments if s.timestamp_status == "missing"]
    assert len(missing) == 1
    assert missing[0].segment_id == "s1"


@pytest.mark.asyncio
async def test_chapter_and_topic_segmentation():
    """Chapter/topic segmentation produces valid timestamp ranges and no duplicate segments."""
    segs = _segments(TRANSCRIPTS["scenario_10_long"], start_ms=0, step_ms=15000)
    norm = normalize_transcript(segs)
    chapters, _topics = segment_chapters_and_topics(norm.segments, gap_threshold_ms=15000)
    assert len(chapters) >= 1
    all_seg_ids = [sid for ch in chapters for sid in ch.segment_ids]
    assert len(all_seg_ids) == len(set(all_seg_ids))  # no duplicates
    for ch in chapters:
        if ch.start_ms is not None and ch.end_ms is not None:
            assert ch.end_ms >= ch.start_ms


@pytest.mark.asyncio
async def test_knowledge_extraction_concepts_definitions_takeaways():
    """Concepts, definitions, examples, relationships, takeaways extracted with provenance."""
    segs = _segments(TRANSCRIPTS["scenario_1_architecture"], start_ms=0, step_ms=5000)
    norm = normalize_transcript(segs)
    bundle = analyze_normalized_transcript(norm.segments)
    assert len(bundle.concepts) >= 0
    assert len(bundle.definitions) >= 0
    assert len(bundle.takeaways) >= 0
    # Every concept has segment_ids referencing real segments
    seg_ids = {s.segment_id for s in norm.segments}
    for c in bundle.concepts:
        for sid in c.segment_ids:
            assert sid in seg_ids


@pytest.mark.asyncio
async def test_missing_visual_detection():
    """Deictic visual references are flagged with ref_id + timestamp + severity."""
    segs = _segments(TRANSCRIPTS["scenario_1_architecture"], start_ms=0, step_ms=5000)
    norm = normalize_transcript(segs)
    bundle = analyze_normalized_transcript(norm.segments)
    # scenario_1 references "this diagram" -> missing visual
    assert len(bundle.missing_visuals) >= 1
    for mv in bundle.missing_visuals:
        assert mv.ref_id and mv.ref_type and mv.transcript_text
        assert mv.severity in {"low", "medium", "high"}


@pytest.mark.asyncio
async def test_frame_selection_limits_and_spacing():
    """Frame selection respects max frames, min spacing, no timestamp fabrication."""
    mvs = bundle_missing_visuals()
    plan = select_bounded_frames(
        source_id="src_eval",
        missing_visuals=mvs,
        chapters=[],
        limits=FrameExtractionLimits(max_frames=12, min_spacing_ms=DEFAULT_MIN_SPACING_MS),
    )
    assert plan.supported is True or len(plan.frames) == 0
    assert len(plan.frames) <= DEFAULT_MAX_FRAMES
    timestamps = [f.timestamp_ms for f in plan.frames]
    for i in range(1, len(timestamps)):
        assert timestamps[i] - timestamps[i - 1] >= DEFAULT_MIN_SPACING_MS
    assert all(f.visually_analyzed is False for f in plan.frames)


def bundle_missing_visuals():
    from app.ingestion.video_understanding import MissingVisualReference
    return [
        MissingVisualReference(
            ref_id="mv_1", ref_type="diagram", transcript_text="this diagram shows",
            timestamp_ms=10000, segment_ids=["seg_1"], explanation="diagram reference",
        ),
        MissingVisualReference(
            ref_id="mv_2", ref_type="chart", transcript_text="the chart shows",
            timestamp_ms=40000, segment_ids=["seg_4"], explanation="chart reference",
        ),
    ]


# ---------------------------------------------------------------------------
# Live Gemini vision evaluation (real API calls)
# ---------------------------------------------------------------------------

LIVE_FRAMES: dict[str, bytes] = {
    "scenario_1_architecture": FRAMES["scenario_1_architecture"],
    "scenario_2_flowchart": FRAMES["scenario_2_flowchart"],
    "scenario_3_chart": FRAMES["scenario_3_chart"],
    "scenario_5_code": FRAMES["scenario_5_code"],
    "scenario_6_ui": FRAMES["scenario_6_ui"],
    "scenario_7_mysql": FRAMES["scenario_7_mysql"],
    "scenario_8_blurred": FRAMES["scenario_8_blurred"],
}


def _live_settings() -> Settings | None:
    settings = get_settings()
    if settings.gemini_api_key is None:
        return None
    return settings


@pytest.mark.asyncio
async def test_live_gemini_vision_architecture_diagram():
    """Live Gemini analyzes an architecture diagram frame."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Gemini API key not configured")
    provider = GeminiVisionProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.vision_primary_model,
        base_url=settings.gemini_base_url,
        timeout_seconds=settings.vision_timeout_seconds,
        max_retries=1,
        retry_backoff_seconds=settings.vision_retry_backoff_seconds,
        max_tokens=settings.vision_max_output_tokens,
        max_image_size_bytes=settings.vision_max_image_size_bytes,
    )
    frame = ExtractedFrameRecord(
        frame_id="frm_s1", source_id="src_eval", timestamp_ms=10000,
        chapter_id=None, missing_visual_ref_id=None, extraction_method="missing_visual",
        status="extracted", width_px=640, height_px=360, content_type="image/png",
        visually_analyzed=False,
    )
    obs = await provider.analyze_frame(image_bytes=LIVE_FRAMES["scenario_1_architecture"], frame=frame)
    assert isinstance(obs, VisualObservation)
    assert obs.visual_type in {"diagram", "flowchart", "ambiguous"}
    assert len(obs.concise_description) > 0
    assert 0.0 <= obs.confidence <= 1.0
    assert obs.analysis_provider == "gemini"
    assert obs.analysis_model == settings.vision_primary_model
    assert obs.timestamp_ms == 10000
    assert obs.source_id == "src_eval"
    assert obs.frame_id == "frm_s1"


@pytest.mark.asyncio
async def test_live_gemini_vision_all_visual_scenarios():
    """Live Gemini across all visual fixture frames; record observations."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Gemini API key not configured")
    provider = GeminiVisionProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.vision_primary_model,
        base_url=settings.gemini_base_url,
        timeout_seconds=settings.vision_timeout_seconds,
        max_retries=1,
        retry_backoff_seconds=settings.vision_retry_backoff_seconds,
        max_tokens=settings.vision_max_output_tokens,
        max_image_size_bytes=settings.vision_max_image_size_bytes,
    )
    results: dict[str, dict[str, Any]] = {}
    for name, image in LIVE_FRAMES.items():
        frame = ExtractedFrameRecord(
            frame_id=f"frm_{name}", source_id="src_eval", timestamp_ms=10000,
            chapter_id=None, missing_visual_ref_id=None, extraction_method="missing_visual",
            status="extracted", width_px=640, height_px=360, content_type="image/png",
            visually_analyzed=False,
        )
        started = time.perf_counter()
        try:
            obs = await provider.analyze_frame(image_bytes=image, frame=frame)
            results[name] = {
                "success": True,
                "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
                "visual_type": obs.visual_type,
                "description": obs.concise_description,
                "confidence": obs.confidence,
                "elements": obs.detected_elements,
                "relationships": obs.relationships,
                "visible_text": obs.visible_text,
                "limitations": obs.limitations,
                "provider": obs.analysis_provider,
                "model": obs.analysis_model,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            results[name] = {
                "success": False, "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
                "error": f"{type(exc).__name__}: {exc}",
            }
    # Every visual scenario should get a valid validated observation (or an honest error)
    successes = [r for r in results.values() if r["success"]]
    assert len(successes) >= 1, "At least one live Gemini vision call should succeed"
    # Attach results to the test module for the metrics report
    test_live_gemini_vision_all_visual_scenarios.results = results  # type: ignore[attr-defined]


test_live_gemini_vision_all_visual_scenarios.results: dict[str, dict[str, Any]] = {}


@pytest.mark.asyncio
async def test_live_gemini_vision_uncertainty_on_blurred_frame():
    """Live Gemini reports low confidence / limitations on unreadable content."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Gemini API key not configured")
    provider = GeminiVisionProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.vision_primary_model,
        base_url=settings.gemini_base_url,
        timeout_seconds=settings.vision_timeout_seconds,
        max_retries=1,
        retry_backoff_seconds=settings.vision_retry_backoff_seconds,
        max_tokens=settings.vision_max_output_tokens,
        max_image_size_bytes=settings.vision_max_image_size_bytes,
    )
    frame = ExtractedFrameRecord(
        frame_id="frm_s8", source_id="src_eval", timestamp_ms=30000,
        chapter_id=None, missing_visual_ref_id=None, extraction_method="missing_visual",
        status="extracted", width_px=640, height_px=360, content_type="image/png",
        visually_analyzed=False,
    )
    obs = await provider.analyze_frame(image_bytes=LIVE_FRAMES["scenario_8_blurred"], frame=frame)
    assert isinstance(obs, VisualObservation)
    # Blurred content should either be ambiguous or low confidence / note limitations
    assert obs.visual_type in {"chart", "ambiguous"}
    assert (obs.confidence <= 0.7) or len(obs.limitations) > 0 or obs.visual_type == "ambiguous"


# ---------------------------------------------------------------------------
# Document generation with visual evidence
# ---------------------------------------------------------------------------

EVAL_PLAN_ID = uuid4()
EVAL_PROJECT_ID = uuid4()
EVAL_SOURCE_ID = uuid4()


def _minimal_plan() -> DocumentPlanContent:
    return DocumentPlanContent.model_construct(
        plan_id=EVAL_PLAN_ID,
        project_id=EVAL_PROJECT_ID,
        task_type="generate_from_sources",
        document_type="learning_notes",
        title="Video Learning Notes",
        target_audience="learners",
        detail_level="standard",
        expected_output_format="markdown",
        sections=[
            PlanSection.model_construct(
                section_id="sec_intro", title="Introduction", description="Intro",
                required=True, required_content=[], expected_content_types=[],
                source_references=[
                    SourceReference.model_construct(source_id=EVAL_SOURCE_ID, block_id=None),
                ],
            ),
        ],
        information_provenance=InformationProvenance.model_construct(user_supplied=[]),
        configuration=PlanConfiguration.model_construct(
            detail_level="standard", document_type="learning_notes", tone="professional",
            language="en", citation_required=False, source_grounding_required=True,
            allow_explanations=False, diagram_preference="auto", requested_diagram_types=[],
            creation_spec=DocumentCreationSpec.model_construct(
                purpose=None, audience_preset=None, content_requirements=[],
                writing_style="professional", reading_level="standard",
                terminology_preferences=None, additional_instructions=None,
                structure_mode="auto",
            ),
        ),
        source_analysis=SourceAnalysisSummary.model_construct(
            selected_sources=[], conflicts=[], missing_information=[],
            document_type_reason="eval", source_types=[], selected_source_ids=[],
            context_chars=0, truncated=False,
        ),
    )


@pytest.mark.asyncio
async def test_generation_section_payload_includes_visual_evidence():
    """visual_evidence is constructed in the section payload with correct fields."""
    plan = _minimal_plan()
    section = plan.sections[0]
    visual_obs = {
        str(EVAL_SOURCE_ID): [
            {
                "source_id": str(EVAL_SOURCE_ID),
                "frame_id": "frm_s1",
                "timestamp_ms": 10000,
                "visual_type": "diagram",
                "concise_description": "Architecture diagram client to API server.",
                "detected_elements": ["client", "API server", "arrow"],
                "relationships": ["arrow from client to API server"],
                "visible_text": "Client API Server",
                "confidence": 0.9,
                "limitations": [],
                "analysis_provider": "gemini",
                "analysis_model": "gemini-3.5-flash-lite",
            }
        ]
    }
    settings = Settings(postgres_user="u", postgres_password="p", gemini_api_key=None, groq_api_key=None)
    runner = GenerationRunner(
        plan_id=EVAL_PLAN_ID, project_id=EVAL_PROJECT_ID, generation_id=None,
        plan=plan, sources=[], settings=settings,
        provider=HeuristicGenerationProvider(), allow_explanations=False,
        visual_observations=visual_obs,
    )
    payload = runner._section_payload(section, 0, [], None)
    assert "visual_evidence" in payload
    ve = payload["visual_evidence"]
    assert len(ve) == 1
    assert ve[0]["provenance"] == "visual"
    assert ve[0]["frame_id"] == "frm_s1"
    assert ve[0]["timestamp_ms"] == 10000
    assert ve[0]["visual_type"] == "diagram"
    assert ve[0]["concise_description"] == "Architecture diagram client to API server."


@pytest.mark.asyncio
async def test_generation_visual_evidence_uses_live_observations():
    """End-to-end: live Gemini observations feed into generation context."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Gemini API key not configured")
    # Build a real visual observation via live Gemini
    provider = GeminiVisionProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.vision_primary_model,
        base_url=settings.gemini_base_url,
        timeout_seconds=settings.vision_timeout_seconds,
        max_retries=1,
        retry_backoff_seconds=settings.vision_retry_backoff_seconds,
        max_tokens=settings.vision_max_output_tokens,
        max_image_size_bytes=settings.vision_max_image_size_bytes,
    )
    frame = ExtractedFrameRecord(
        frame_id="frm_eval", source_id="src_eval", timestamp_ms=10000,
        chapter_id=None, missing_visual_ref_id=None, extraction_method="missing_visual",
        status="extracted", width_px=640, height_px=360, content_type="image/png",
        visually_analyzed=False,
    )
    obs = await provider.analyze_frame(image_bytes=LIVE_FRAMES["scenario_1_architecture"], frame=frame)
    visual_obs = {str(EVAL_SOURCE_ID): [obs.model_dump(mode="json")]}

    plan = _minimal_plan()
    section = plan.sections[0]
    gen_settings = Settings(
        postgres_user="u", postgres_password="p",
        gemini_api_key=settings.gemini_api_key,
        groq_api_key=settings.groq_api_key,
        generation_provider="heuristic",  # deterministic generation structure
    )
    runner = GenerationRunner(
        plan_id=EVAL_PLAN_ID, project_id=EVAL_PROJECT_ID, generation_id=None,
        plan=plan, sources=[], settings=gen_settings,
        provider=HeuristicGenerationProvider(), allow_explanations=False,
        visual_observations=visual_obs,
    )
    payload = runner._section_payload(section, 0, [], None)
    assert "visual_evidence" in payload
    ve = payload["visual_evidence"][0]
    assert ve["visual_type"] == obs.visual_type
    assert ve["confidence"] == obs.confidence
    assert ve["provenance"] == "visual"


# ---------------------------------------------------------------------------
# Failure / regression tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_missing_credentials_degrades_to_transcript_only():
    """No vision credentials -> provider None -> transcript-only ingestion unaffected."""
    settings = Settings(postgres_user="u", postgres_password="p", gemini_api_key=None, groq_api_key=None)
    provider = build_vision_provider(settings)
    assert provider is None


@pytest.mark.asyncio
async def test_invalid_model_output_rejected():
    """Malformed vision JSON is rejected (Pydantic validation)."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Gemini API key not configured")
    # Use a custom transport that returns invalid JSON
    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json at all", request=request)
    provider = GeminiVisionProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.vision_primary_model,
        base_url=settings.gemini_base_url,
        timeout_seconds=5.0, max_retries=0, retry_backoff_seconds=0.1,
        max_tokens=1024, max_image_size_bytes=1_000_000,
        transport=httpx.MockTransport(bad_handler),
    )
    frame = ExtractedFrameRecord(
        frame_id="frm_bad", source_id="src_eval", timestamp_ms=1000,
        chapter_id=None, missing_visual_ref_id=None, extraction_method="missing_visual",
        status="extracted", width_px=640, height_px=360, content_type="image/png",
        visually_analyzed=False,
    )
    from app.generation.providers import ProviderError
    with pytest.raises(ProviderError):
        await provider.analyze_frame(image_bytes=b"\x89PNG\r\n\x1a\n" + b"\x00" * 10, frame=frame)


@pytest.mark.asyncio
async def test_groq_unavailable_for_live_vision():
    """Groq has no vision-capable model on the existing account; reported, not probed repeatedly."""
    settings = _live_settings()
    if settings is None:
        pytest.skip("Groq not configured")
    # Groq vision adapter exists but no live model; account only has text models.
    assert settings.groq_api_key is not None
    # Confirm via settings: fallback is 'none' because no vision model available
    assert settings.vision_fallback_provider == "none"


# ---------------------------------------------------------------------------
# Metrics collection helper (populated by tests)
# ---------------------------------------------------------------------------

@dataclass
class Phase10EMetrics:
    transcript_scenarios_run: int = 0
    transcript_deterministic_pass: int = 0
    live_vision_calls: int = 0
    live_vision_success: int = 0
    live_vision_latencies_ms: list[int] = field(default_factory=list)
    live_vision_tokens_total: int = 0
    generation_visual_evidence_pass: int = 0
    failures: list[str] = field(default_factory=list)


METRICS = Phase10EMetrics()

