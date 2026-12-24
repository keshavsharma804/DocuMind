# DocuMind Phase 10D — Verification Report (Vision Integration)

**Date:** 23 December 2026  
**Milestone:** 10D — Live Gemini and Groq Vision Integration  
**Status:** **PHASE_10D_ACCEPTED_WITH_LIMITATIONS** — **Phase 10E NOT started**  
**Project:** `D:\DocuMind`

---

## 1. Goal

Connect the existing Phase 10D FFmpeg frame extraction to actual Gemini and Groq vision inference, producing validated `VisualObservation` records that are persisted as source-linked visual evidence and made available to document generation.

Workflow implemented:

**Video/transcript ingestion → Phase 10B normalization → Phase 10C video understanding → Phase 10D bounded timestamp selection → FFmpeg frame extraction → Gemini/Groq visual analysis → Validated `VisualObservation` records → Persisted source-linked visual evidence → Document-generation context.**

---

## 2. Files Created / Modified

### Created
- `backend/app/ingestion/vision_providers.py`: `GeminiVisionProvider`, `GroqVisionProvider` (both implement the `VisionAnalysisProvider` protocol), `VisionAnalysisFallback` (primary → fallback on recoverable errors only), and `build_vision_provider(settings)`. Reuses `HTTPStructuredProvider` / `ProviderError` for HTTP transport, retry/backoff, status classification and structured validation — no retry logic duplicated. No new SDKs (existing `httpx` only).
- `backend/app/ingestion/vision_analysis.py`: `VisionAnalyzer` / `analyze_extracted_frames()` — bounded vision pipeline enforcing max requests per source, max image size, per-request timeout, bounded retries and max total duration. Sets `visually_analyzed=True` only for frames with a validated provider response.
- `tests/ingestion/test_phase10d_vision.py`: 18 deterministic offline tests (mocked `httpx.MockTransport`).

### Modified
- `backend/app/ingestion/frame_extraction.py`: `VisionAnalysisProvider.analyze_frame` made `async` (HTTP-based providers).
- `backend/app/ingestion/extractors/base.py`: `ExtractionContext` gains optional `video_path: Path | None`.
- `backend/app/ingestion/service.py`: `_run_extraction()` runs the frame → vision pipeline for locally accessible video files; `create_youtube_source` / `create_transcript_source` accept optional `video_path`. Transcript-only sources (no `video_path`) skip vision gracefully.
- `backend/app/core/config.py`: Vision settings (`vision_primary_provider`, `vision_primary_model`, `vision_fallback_provider`, `vision_fallback_model`, `vision_timeout_seconds`, `vision_max_retries`, `vision_max_output_tokens`, `vision_max_requests_per_source`, `vision_max_image_size_bytes`, `vision_max_total_duration_seconds`, plus optional vision cost fields).
- `backend/app/generation/engine.py`: `GenerationRunner` accepts `visual_observations` and injects `visual_evidence` into each section payload (provenance-kind `visual`) so generation can incorporate diagram explanations, chart interpretations, table contents, slide explanations, code demos and UI workflows.
- `backend/app/generation/service.py`: `start_generation()` loads visual observations from `source_metadata["video_understanding"]["visual_observations"]` and passes them to `run_generation`.
- `docs/phase-10/phase-10-overview.md`: Roadmap status updated.

---

## 3. Vision Providers

### Gemini (`GeminiVisionProvider`)
- Endpoint: `models/{model}:generateContent` (Gemini `v1beta`), `x-goog-api-key` auth.
- Image input: `inlineData` (`image/png` base64) in a multimodal `contents` part.
- Structured output: `responseMimeType: application/json` + `responseSchema` constraining output to the observation fields.
- **Verified model:** `gemini-3.5-flash-lite` — **live API call succeeded** (HTTP 200, returned a complete validated `VisualObservation`). NOTE: `gemini-2.5-flash` / `gemini-2.0-flash` / `gemini-1.5-flash` returned HTTP 404 (retired/not found); `gemini-3.5-flash-lite` is the current default per the architecture decision record.

### Groq (`GroqVisionProvider`)
- Endpoint: `chat/completions`, `Authorization: Bearer` auth.
- Image input: `image_url` data URI (`data:image/png;base64,...`) in multimodal message content.
- **Configured model:** `qwen-2.5-vl-32b`. **Live verification: NOT available.** The Groq account associated with the existing credentials exposes only text models (e.g. `qwen/qwen3.8-27b`); no vision-capable model is accessible. `qwen-2.5-vl-32b`, `qwen-2.5-vl-7b`, `deepseek-vl2` all returned HTTP 404 `model_not_found`; `llama-3.2-11b-vision-preview` returned HTTP 400 `model_decommissioned`.
- Fallback provider set to `"none"` because no Groq vision model is available with the existing credentials (per the task rule: model availability requires otherwise).

### Fallback behavior
- Primary → fallback only on **recoverable** provider failures (timeout, rate limit, unavailable).
- Authentication errors, invalid requests and malformed input are **non-recoverable** and do NOT trigger fallback.
- Missing credentials → `build_vision_provider()` returns `None`; ingestion continues as transcript-only.

---

## 4. Cost & Resource Controls (preserved + added)

Preserved Phase 10D limits: max 12 frames, min 10s spacing, max 1280×720, max 4h source duration, max 50 MiB temp storage.

Added vision controls: `vision_max_requests_per_source` (default 12), `vision_max_image_size_bytes` (default 1 MiB), `vision_timeout_seconds` (default 60s), `vision_max_retries` (default 2), `vision_max_total_duration_seconds` (default 120s). Duplicate frames are not sent; frames are not analyzed when there are no visual candidates.

No raw image binaries are stored in PostgreSQL JSONB or logged. Temporary images are cleaned up by `extract_frames_with_ffmpeg()`'s `TemporaryDirectory`.

---

## 5. Pipeline Integration (ingestion)

In `_run_extraction()`, when a locally accessible video file (`context.video_path`) exists for a youtube/transcript source:
1. `select_bounded_frames()` from Phase 10C missing-visuals / chapters.
2. `extract_frames_with_ffmpeg()` extracts only selected timestamps.
3. `analyze_extracted_frames()` runs vision inference on each extracted frame.
4. Validated `VisualObservation` records are merged into `source_metadata["video_understanding"]["visual_observations"]`, with `vision_provider`, `vision_model`, `vision_requests`, `vision_latency_ms` and optional `vision_cost_usd` recorded.
5. `ExtractedFrameRecord.visually_analyzed` is set to `True` ONLY after a valid provider response.

Transcript-only ingestion (YouTube without a downloaded video, manual transcripts) is unaffected — no `video_path`, no vision, no failure. Missing FFmpeg or missing credentials degrade gracefully to transcript-only.

---

## 6. Document-Generation Integration

`GenerationRunner` stores `visual_observations` keyed by `source_id`. Each section's payload gains a `visual_evidence` list (provenance `visual`) containing, per observation: source_id, frame_id, timestamp_ms, visual_type, concise_description, detected_elements, relationships, visible_text, confidence, limitations.

`start_generation()` reads `source_metadata["video_understanding"]["visual_observations"]` from the selected sources and passes them to `run_generation`. This lets generated learning documents incorporate diagram explanations, chart interpretations, table contents, slide explanations, code demonstrations and UI workflows, with clear provenance separating transcript-derived knowledge from visual-derived knowledge. No information is invented when visual evidence is insufficient (observations carry `limitations` and `confidence`; the generator does not redesign).

---

## 7. Live API Verification (actual provider calls, existing `.env` credentials)

Performed with locally generated synthetic PNG frames (no video downloaded, no credentials printed).

| Provider | Model | Result | Latency | Validated observation | Usage |
|----------|-------|--------|---------|----------------------|-------|
| Gemini | `gemini-3.5-flash-lite` | **Success** | ~1.4s | `visual_type=diagram`, description, elements, relationships, visible_text, confidence=1.0 | 1338 in / 134 out = 1472 total tokens (IMAGE modality 1100 tokens) |
| Groq | `qwen-2.5-vl-32b` | **Failed** | ~0.3s | `model_not_found` — no Groq vision model available with existing credentials | — |

Example validated `VisualObservation` (Gemini, paraphrased, no secrets):

```json
{
  "source_id": "src_live",
  "frame_id": "frm_live_001",
  "timestamp_ms": 12000,
  "visual_type": "diagram",
  "concise_description": "An architecture diagram showing a Client box connected to an API Server box via an arrow.",
  "detected_elements": ["Client box", "API Server box", "Arrow", "Caption text"],
  "relationships": ["Arrow points from Client to API Server"],
  "visible_text": "Client\nAPI Server\nArchitecture diagram: client -> API server",
  "confidence": 1.0,
  "limitations": [],
  "analysis_provider": "gemini",
  "analysis_model": "gemini-3.5-flash-lite"
}
```

**Honest statement:** Live verification was performed for Gemini only. Groq live verification could not be completed because the existing credentials expose no vision-capable model. No public video was downloaded; no API key values are recorded here.

---

## 8. Security

- API keys read from `SecretStr` settings; never logged, printed or persisted.
- No local filesystem paths exposed through APIs.
- No raw image binaries in JSONB; temp images cleaned up after processing.
- Source ownership checks preserved (all ingestion routes are project-scoped).
- Image size and request size limits enforced; bounded provider retries.
- Only selected frames + minimal transcript context are sent to vision providers; unrelated user documents/transcript content are not sent.

---

## 9. Remaining Limitations

- **Groq vision unavailable** with existing credentials; fallback disabled (`vision_fallback_provider="none"`). If Groq vision access is added later, enable `vision_fallback_provider="groq"` and set `vision_fallback_model` to an available vision model ID.
- **Gemini is the sole live vision provider.** Model availability verified only for `gemini-3.5-flash-lite`; other Gemini model IDs returned HTTP 404.
- Visual accuracy was **not human-reviewed** (Phase 10E evaluation / human review not started).
- `gemini-3.5-flash-lite` returned `visual_type` values such as `diagram`; the enum set covers diagram/flowchart/chart/table/slide/code/ui_demo/example/ambiguous.
- Document-generation visual integration injects `visual_evidence` into the section prompt; the generator's use of it depends on the LLM provider's instruction-following (not independently verified for visual fidelity).
- Cost metadata reported only when vision pricing fields are configured (`vision_*_cost_usd_per_million`); otherwise `cost_usd` is `None`.
- Phase 10E (evaluation harness, human review template) is **not started**.

---

## 10. Exact Test Results

- `pytest tests/ingestion/test_phase10d_vision.py`: **18 passed** (offline, mocked `httpx.MockTransport`).
- `pytest tests/ingestion tests/generation tests/diagrams`: **265 passed, 7 skipped** (7 skipped are live DB integration tests).
- `ruff check` on all changed backend/test files: **clean**.
- Live Gemini API call: **success** (HTTP 200, validated `VisualObservation`, real token usage). Live Groq API call: **not available** (no vision model).

---

## 11. Acceptance

**PHASE_10D_ACCEPTED_WITH_LIMITATIONS** — Gemini `gemini-3.5-flash-lite` vision integration is live-verified and wired end-to-end; Groq vision unavailable with existing credentials (documented limitation); Phase 10E not started.
