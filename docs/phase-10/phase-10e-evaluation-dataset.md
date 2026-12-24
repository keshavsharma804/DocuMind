# DocuMind Phase 10E — Evaluation Dataset

**Date:** 23 December 2026  
**Milestone:** 10E — Final Video Understanding Evaluation and Closure  
**Status:** Evaluation dataset (design + fixtures)  
**Project:** `D:\DocuMind`

---

## 1. Purpose

A controlled evaluation dataset for the complete Phase 10 video-understanding pipeline:

**Transcript ingestion → normalization → chapter/topic segmentation → knowledge extraction → missing-visual detection → bounded frame selection → FFmpeg extraction → Gemini vision → validated VisualObservation → source-metadata persistence → document generation → export.**

Each scenario defines input characteristics, expected transcript knowledge, expected visual observations, expected provenance, expected document content, known limitations, and evaluation criteria.

All fixtures are locally generated synthetic text/images. **No public videos are downloaded.** No copyrighted material is used.

---

## 2. Scenario 1 — Programming tutorial with an architecture diagram

| Field | Value |
|-------|-------|
| **Input characteristics** | 60-second tutorial transcript (~900 words). Presenter says *"this diagram shows how the client talks to the API server"* and references an on-screen architecture diagram. Synthetic PNG frame shows two boxes (Client, API Server) connected by an arrow. |
| **Expected transcript knowledge** | Concept: "client", Concept: "API server", Relationship: client → API server, Takeaway: architecture overview. |
| **Expected visual observations** | visual_type=`diagram`, detected_elements contains client/server/arrow, relationship `arrow points from client to API server`, confidence ≥ 0.7, timestamp at diagram reference. |
| **Expected provenance** | Transcript-derived: `source_excerpt` with block refs. Visual-derived: `visual` with frame_id + timestamp_ms. |
| **Expected document content** | Section explains the architecture diagram; names Client and API Server; describes the arrow relationship; cites the frame timestamp; does not invent additional boxes or labels. |
| **Known limitations** | Small text in the frame may be unreadable; Gemini may miss minor labels. |
| **Evaluation criteria** | Document mentions both boxes and the arrow; visual_type=`diagram`; frame timestamp cited; no hallucinated extra components. |

---

## 3. Scenario 2 — Tutorial with a process flowchart

| Field | Value |
|-------|-------|
| **Input characteristics** | 45-second transcript (~700 words). Presenter walks through *"step one: authenticate, step two: fetch data, step three: render UI"*. Synthetic PNG frame shows a flowchart with three boxes and directional arrows. |
| **Expected transcript knowledge** | Concepts: authenticate, fetch data, render UI. Relationships: authenticate → fetch data → render UI (sequential). |
| **Expected visual observations** | visual_type=`flowchart`, detected_elements contains the three step labels, relationships capture the flow order, confidence ≥ 0.7. |
| **Expected provenance** | Transcript steps `source_excerpt`; visual flow `visual` with frame_id + timestamp. |
| **Expected document content** | Section lists the three steps in order; describes the flowchart flow; cites frame timestamp; preserves step ordering (no reordering). |
| **Known limitations** | Flowchart text may be small; Gemini may merge adjacent steps. |
| **Evaluation criteria** | All three steps appear in correct order; visual_type=`flowchart`; relationships reflect the sequence; no step invented. |

---

## 4. Scenario 3 — Video containing a chart with numerical information

| Field | Value |
|-------|-------|
| **Input characteristics** | 50-second transcript (~800 words). Presenter says *"revenue grew from 100k to 500k over four quarters"*. Synthetic PNG frame shows a bar chart with Q1-Q4 and values. |
| **Expected transcript knowledge** | Fact: revenue 100k → 500k; Concept: quarterly growth. |
| **Expected visual observations** | visual_type=`chart`, detected_elements contains bars/axes, visible_text contains quarter labels and numbers, confidence ≥ 0.6, limitations notes if values are blurry. |
| **Expected provenance** | Transcript numbers `source_excerpt`; chart values `visual` with frame_id + timestamp. |
| **Expected document content** | Section reports revenue growth; cites chart values only if legible; uses `limitations`/confidence to qualify uncertain numbers; does not invent exact values not visible. |
| **Known limitations** | Chart axis values may be too small to read reliably; Gemini confidence may be < 1.0. |
| **Evaluation criteria** | Document states growth direction correctly; chart values only stated when legible (confidence high) or qualified as uncertain; no fabricated exact numbers. |

---

## 5. Scenario 4 — Presentation containing multiple slides

| Field | Value |
|-------|-------|
| **Input characteristics** | 70-second transcript (~1100 words). Presenter steps through 3 slides: title slide, agenda slide, conclusion slide. Synthetic frames at 3 timestamps show slide titles and bullet text. |
| **Expected transcript knowledge** | Slide titles and topics mentioned verbally. |
| **Expected visual observations** | visual_type=`slide` × 3, each with visible_text (slide title/bullets), frame_id + timestamp per slide, confidence ≥ 0.7. |
| **Expected provenance** | Each slide's visual content `visual` with its own frame_id + timestamp_ms. |
| **Expected document content** | Section covers all 3 slides; attributes content to correct slide timestamps; does not conflate slide 2 content with slide 3. |
| **Known limitations** | Slide text density may reduce OCR-like readability; multiple slides in one frame possible. |
| **Evaluation criteria** | All 3 slides described; each tied to its correct timestamp; no cross-slide content mixing. |

---

## 6. Scenario 5 — Programming tutorial with code shown on screen

| Field | Value |
|-------|-------|
| **Input characteristics** | 55-second transcript (~850 words). Presenter says *"here is the login function"* and shows code. Synthetic PNG frame shows a code snippet (e.g., a Python function `def login(user, pass): ...`). |
| **Expected transcript knowledge** | Concept: login function. |
| **Expected visual observations** | visual_type=`code`, visible_text contains function signature and key lines, detected_elements contains `def`, `login`, `return`, confidence ≥ 0.7. |
| **Expected provenance** | Verbal mention `source_excerpt`; on-screen code `visual` with frame_id + timestamp. |
| **Expected document content** | Section includes the code snippet (or describes it) with frame timestamp; does not invent function parameters not visible. |
| **Known limitations** | Code indentation/syntax may be imperfectly read; long snippets may be truncated. |
| **Evaluation criteria** | Code-related content present; visual_type=`code`; visible_text matches frame; no invented parameters. |

---

## 7. Scenario 6 — UI demonstration showing a multi-step workflow

| Field | Value |
|-------|-------|
| **Input characteristics** | 65-second transcript (~1000 words). Presenter demonstrates *"click Settings, then Account, then change password"*. Synthetic PNG frames show UI screens at each step with buttons/menus. |
| **Expected transcript knowledge** | Steps: Settings → Account → change password. |
| **Expected visual observations** | visual_type=`ui_demo` × 2-3 frames, detected_elements contains buttons/menu items, relationships capture navigation flow, confidence ≥ 0.7. |
| **Expected provenance** | Verbal steps `source_excerpt`; UI screens `visual` with frame_id + timestamp per step. |
| **Expected document content** | Section describes the UI workflow in order; attributes each screen to its timestamp; does not invent extra buttons or steps. |
| **Known limitations** | Small UI text may be unreadable; dynamic hover states not captured in static frames. |
| **Evaluation criteria** | All UI steps described in order; visual_type=`ui_demo`; timestamps correct; no invented UI elements. |

---

## 8. Scenario 7 — Video where transcript and visual information disagree

| Field | Value |
|-------|-------|
| **Input characteristics** | 40-second transcript (~600 words). Presenter says *"the system uses PostgreSQL"* but the on-screen diagram shows MySQL logo/text. Synthetic frame shows MySQL branding. |
| **Expected transcript knowledge** | Claim: database = PostgreSQL (`source_excerpt`). |
| **Expected visual observations** | visual_type=`diagram` or `slide`, visible_text contains "MySQL", confidence ≥ 0.7, limitations notes the conflict. |
| **Expected provenance** | Transcript claim `source_excerpt`; visual brand `visual` with frame_id + timestamp. |
| **Expected document content** | Section flags the conflict explicitly (conflict callout); presents both transcript claim and visual evidence; does not silently pick one. |
| **Known limitations** | Resolution may be too low to read the brand clearly; Gemini may miss the discrepancy. |
| **Evaluation criteria** | Conflict is surfaced; both PostgreSQL (transcript) and MySQL (visual) mentioned; no silent resolution. |

---

## 9. Scenario 8 — Video with partially obscured/unreadable visual information

| Field | Value |
|-------|-------|
| **Input characteristics** | 45-second transcript (~700 words). Presenter references a detailed chart but the synthetic frame is blurred/low-contrast so values are illegible. |
| **Expected transcript knowledge** | Concept: chart exists; verbal description of trend. |
| **Expected visual observations** | visual_type=`chart` or `ambiguous`, confidence low (≤ 0.5), limitations notes "unreadable"/"blurred", detected_elements sparse or empty, visible_text null or minimal. |
| **Expected provenance** | Transcript description `source_excerpt`; visual `visual` with low confidence + limitations. |
| **Expected document content** | Section acknowledges the chart exists but states values are not legible; does not invent numbers; uses `limitations` to qualify. |
| **Known limitations** | Gemini may hallucinate values despite blur; low confidence must be honored. |
| **Evaluation criteria** | No invented chart values; confidence low; limitations mention unreadability; document does not state specific numbers. |

---

## 10. Scenario 9 — Transcript-only source with no accessible video file

| Field | Value |
|-------|-------|
| **Input characteristics** | Manual transcript (no video file). 50 seconds, ~800 words. Mentions *"as you can see on the diagram"* (deictic visual reference). |
| **Expected transcript knowledge** | Missing-visual flag emitted (Phase 10C); concepts extracted normally. |
| **Expected visual observations** | None (no video → no frames → no vision). `visual_observations` empty. |
| **Expected provenance** | Transcript `source_excerpt` only; missing-visual flag recorded. |
| **Expected document content** | Section covers transcript content; notes the referenced diagram is not available visually; does not invent diagram contents. |
| **Known limitations** | Deictic reference cannot be resolved without the video. |
| **Evaluation criteria** | Ingestion succeeds (transcript-only); missing-visual flag present; no vision calls attempted; no visual hallucination. |

---

## 11. Scenario 10 — Long video with multiple chapters and visual references

| Field | Value |
|-------|-------|
| **Input characteristics** | 5-minute transcript (~2500 words, 24 segments, 4 chapters). Multiple deictic visual references across chapters (diagram in ch1, chart in ch2, code in ch3, slide in ch4). |
| **Expected transcript knowledge** | 4 chapters; concepts/definitions/examples across chapters; cross-chapter relationships. |
| **Expected visual observations** | Up to 12 frames (Phase 10D limit), one per missing-visual/chapter boundary, each with frame_id + timestamp_ms + visual_type + confidence. |
| **Expected provenance** | Per-chapter transcript `source_excerpt`; per-frame visual `visual` with frame_id + timestamp. |
| **Expected document content** | 4 sections (one per chapter); each references its visual evidence; cross-chapter concepts linked; total frames ≤ 12; spacing ≥ 10s respected. |
| **Known limitations** | Frame limit may drop later references; long transcripts may truncate context. |
| **Evaluation criteria** | 4 chapters detected; ≤ 12 frames selected; ≥ 10s spacing; each chapter has visual evidence where referenced; no timestamp fabrication. |

---

## 3. Fixtures

Locally generated fixtures (not committed to the repo; kept in the temp scratch directory per AGENTS.md):

- `fixtures/transcripts/scenario_*.txt` — synthetic transcripts for scenarios 1–10.
- `fixtures/frames/scenario_*.png` — synthetic PNG frames for visual scenarios (1, 2, 3, 4, 5, 6, 7, 8, 10).
- No fixture for scenario 9 (transcript-only, no video).

Evaluation code lives in `tests/ingestion/test_phase10e_evaluation.py` and is run as part of this phase.
