# DocuMind Phase 10A — Video Understanding Architecture & Design

**Date:** 23 December 2026  
**Status:** Design only — **No application code, dependencies, or migrations modified**  
**Project:** `D:\DocuMind`

---

## 1. Processing Pipeline

1. **Source acquisition (reuse Phase 2):** Validate YouTube URLs, fetch metadata and available transcripts, distinguish unsupported URLs from unavailable/disabled transcripts and transient failures.
2. **Transcript normalization (Phase 10B):** Clean transcription noise, filler words, and repeated phrases while preserving technical terms, numbers, code, speaker labels, and exact segment timestamps (`start_ms`, `end_ms`).
3. **Chapter & topic segmentation (Phase 10C):** Use explicit chapter metadata when present; otherwise detect topic transitions without forcing arbitrary equal-length chunks. Every chapter retains timestamp ranges and source block IDs.
4. **Knowledge extraction (Phase 10C, reusing Phase 4):** Extract definitions, concepts, explanations, examples, procedures, comparisons, and takeaways with strict provenance (`source_excerpt` vs `ai_explanation` vs `assumption` vs `unresolved`).
5. **Missing visual information detection (Phase 10C):** Detect deictic visual references (*"as you can see on screen"*, *"look at this diagram"*, *"this code demonstrates"*, *"notice the highlighted section"*), check whether the detail exists in the transcript, and emit an honest missing-visual flag instead of inventing on-screen content.
6. **Optional visual frame extraction (Phase 10D, transcript-first recommendation):** Only invoke when visual references are flagged and authorized. Hard limits: max 12 frames per video, minimum 10s spacing, max 1280px width, near-duplicate frame deduplication, automatic TTL cleanup, and strict platform/copyright guardrails.

## 2. Recommendation: Transcript-First

Keep the initial Phase 10 release **transcript-first** (10B + 10C + 10E) with zero heavy video/OCR/ffmpeg dependencies required for core operation. Defer optional frame extraction to 10D only after evaluating transcript-first coverage.

## 3. Dependency Assessment

| Capability | Existing Dependency? | Recommendation |
|---|---|---|
| Transcript cleanup & normalization | Yes (pure Python) | Reuse stdlib/existing utilities; **no new deps** |
| Topic/chapter segmentation | Yes (Python + Gemini/Groq) | Reuse existing provider abstraction |
| Missing-visual detection | Yes (deterministic regex + LLM optional) | Pure Python first |
| Frame extraction / OCR / Vision | Not installed | Defer to optional Phase 10D; never required for core |
| Speech-to-text fallback | Not installed | Out of scope for 10B/10C |
