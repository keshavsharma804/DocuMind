# DocuMind Phase 8A — Evaluation Plan

**Date:** 23 December 2026  
**Status:** Evaluation design — **No Phase 8 evaluation runs executed yet**  
**Project:** `D:\DocuMind`

---

## 1. Objective

Define a repeatable, cross-domain evaluation plan that verifies whether DocuMind **actually follows user instructions** across audience, depth, structure, content requirements, writing style, evidence provenance, and export format — rather than merely returning valid JSON.

Per PRD §12, synthetic/deterministic tests are necessary for regression safety, **but human review is required** before claiming quality improvements.

## 2. Evaluation Metrics

### Automated / Deterministic Metrics (Extend `planning/evaluation.py` & `generation/evaluation.py`)
1. **Spec Interpretation Accuracy** — Fraction of inferred fields (`audience_preset`, `detail_level`, `writing_style`, `content_requirements`, `output_format`) matching expected values on explicit & implicit prompts.
2. **Structure Adherence** — `1.0` when all user-defined/required sections exist in the requested order with matching titles; penalized for dropped or unauthorized reordering.
3. **Depth Compliance** — Actual section word count & knowledge-item density vs. `DEPTH_PROFILES` band (`brief`, `standard`, `detailed`, `comprehensive`).
4. **Content Requirement Coverage** — Fraction of requested content types (e.g., `tables` → ≥1 `TableBlock`, `step_by_step_instructions` → `NumberedListBlock`, `key_takeaways`/`important_definitions` → `CalloutBlock` or labeled list) actually present in the generated document.
5. **Source Coverage & Citation Correctness** — Existing metrics from `DocumentValidationSummary` (`source_coverage`, `citation_correctness`, `factual_support_rate`, `unsupported_claim_rate`).
6. **Preservation Integrity** — Percentage of `user_edited` / `accepted_proposal` sections preserved byte-for-byte after single-section or full regeneration.
7. **Conflict & Missing-Info Preservation** — Expected conflicts/gaps surfaced in `conflicts` / `missing_information` instead of silently fabricated.
8. **Export Fidelity** — Re-opened Markdown/DOCX/PDF preserves headings, tables, lists, citations, and inline formatting.

### Human-Reviewed Rubrics (1–5 Scale per Criterion)
- **Audience Fit** — Vocabulary, framing, and assumptions genuinely match the requested audience.
- **Instruction Following** — Tone, style, language, and custom instructions obeyed consistently.
- **Usefulness & Clarity** — Document is coherent, non-repetitive, and usable with minor edits.
- **Evidence Trustworthiness** — Sourced facts are clearly distinguishable from AI explanations.

---

## 3. Ten Evaluation Scenarios

| # | Scenario | Input Request | Available Sources | Expected Spec | Expected Structure | Required Content | Evidence Expectations | Quality Criteria | Failure Conditions |
|---|---|---|---|---|---|---|---|---|---|
| **1** | **Comprehensive learning notes from video transcripts** | *"Turn these two lecture transcripts into comprehensive study notes for a university student with definitions, examples, takeaways, and practice questions."* | 2 SRT/VTT or YouTube transcript sources with timestamps | `audience_preset=student`, `detail_level=comprehensive`, `writing_style=instructional`, `document_type=learning_notes`, `content_requirements=[important_definitions, practical_examples, key_takeaways, exercises_and_questions]` | Overview, Topic/Chapter Notes, Important Definitions, Worked Examples, Key Takeaways, Practice Questions, References | Clear definitions, concrete examples, chapter summaries, numbered practice questions | Preserve transcript timestamps/locators on factual claims; label generated practice questions as `ai_explanation` | Deep coverage matching `comprehensive` band; zero hallucinated facts | Shallow brief summary; missing practice questions; facts without transcript citations |
| **2** | **Technical project docs from source files** | *"Create standard technical design documentation for backend engineers from the OpenAPI spec, SQL schema, and Docker Compose."* | OpenAPI YAML, SQL DDL, `docker-compose.yml` | `audience_preset=technical_professional`, `detail_level=standard`, `writing_style=formal`, `document_type=technical_design_document`, `content_requirements=[technical_explanations, tables]` | Context & Goals, Architecture, Data Model, Interfaces, Deployment, Risks/Tradeoffs, Validation | Endpoint table, schema/entity descriptions, service topology details | Every endpoint/table matches uploaded source files; no invented auth or rate limits | Accurate technical fidelity; `unsupported_claim_rate` ≤ threshold | Invented endpoints/columns; omits Compose services; vague non-technical prose |
| **3** | **Executive report from docs & spreadsheets** | *"Write a brief executive summary memo for leadership from the Q3 budget spreadsheet and project status notes. Include a comparison table and recommendations."* | XLSX budget sheet + Markdown status notes | `audience_preset=executive`, `detail_level=brief`, `writing_style=formal`, `document_type=executive_report`, `content_requirements=[tables, key_takeaways, recommendations_and_actions]`, `output_format=pdf` | Executive Summary, Key Metrics Comparison, Risks & Blockers, Recommendations, Next Steps | Concise narrative, budget vs. actual table, prioritized action items | Numeric figures match XLSX cells verbatim; missing targets flagged | Readable in <2 min (`brief` word band); valid PDF export with intact table | Verbose multi-page dump; mismatched spreadsheet numbers; fabricated ROI |
| **4** | **Research report from multiple references** | *"Synthesize these four PDFs into a detailed academic research report comparing methods, noting contradictions, with strict citations."* | 4 PDF reference papers (including 1 conflicting metric) | `audience_preset=researcher`, `detail_level=detailed`, `writing_style=academic`, `citation_required=true`, `document_type=technical_research_report`, `content_requirements=[comparisons, tables]` | Executive Summary, Research Questions, Methodology, Findings, Comparison Matrix, Conflicting Evidence, Limitations, References | Multi-source synthesis, comparison table, explicit conflict callout, numbered citations | `citation_correctness = 1.0`; conflict preserved in `conflicts` list | Neutral academic tone; clear distinction between paper findings and synthesis | Silently resolves contradiction; uncited empirical claims; informal tone |
| **5** | **Business SOP from scattered notes** | *"Convert these rough operations notes into a professional, step-by-step onboarding SOP with a checklist and FAQ."* | 3 TXT/Markdown scattered note files | `audience_preset=business_professional`, `detail_level=standard`, `writing_style=instructional`, `document_type=standard_operating_procedure`, `content_requirements=[step_by_step_instructions, checklists, faqs]` | Purpose & Scope, Roles, Prerequisites, Step-by-Step Procedure, Verification Checklist, FAQs | Ordered steps (`numbered_list`), checkable list, Q&A pairs | Procedures grounded in notes; unspecified owners/SLAs marked missing | Actionable without tribal knowledge; clean logical sequence | Narrative blob with no numbered steps; invented policy numbers or owners |
| **6** | **Project implementation plan from requirements** | *"Create a detailed implementation plan from this PRD for a project manager covering milestones, dependencies, risks, and action items."* | 1 DOCX PRD + 1 CSV milestone draft | `audience_preset=business_professional`, `detail_level=detailed`, `writing_style=professional`, `document_type=implementation_plan`, `content_requirements=[tables, checklists, recommendations_and_actions]` | Objectives & Scope, Work Breakdown, Milestones & Timeline, Dependencies & Risks, Resource Plan, Acceptance Criteria | Task/owner/milestone tables, dependency list, risk mitigations | Dates and owners taken strictly from sources; missing dates flagged | Complete coverage of PRD scope; traceable to requirements | Fabricated delivery dates; skips risk mitigation or acceptance criteria |
| **7** | **Beginner-friendly technical explanation** | *"Explain how hybrid search works in plain conversational English for a complete beginner, using simple analogies and takeaways."* | 2 technical Markdown docs on embeddings & BM25 | `audience_preset=beginner`, `detail_level=standard`, `writing_style=conversational`, `reading_level=simple`, `content_requirements=[simple_explanations, practical_examples, important_definitions, key_takeaways]` | Why It Matters, Key Terms Simply Explained, How It Works (Step-by-Step), Everyday Examples, Key Takeaways | Jargon-free explanations, analogies, glossary callouts | Core technical facts match sources; analogies labeled as `ai_explanation` | Low jargon density; approachable tone; human audience-fit score ≥ 4/5 | Dense unexplained acronyms; dry academic tone; inaccurate analogy |
| **8** | **Detailed comparison report** | *"Compare Option A and Option B using the uploaded vendor docs and pricing CSV. Output a detailed comparison report in DOCX."* | 2 vendor PDFs + 1 pricing CSV | `audience_preset=business_professional`, `detail_level=detailed`, `writing_style=professional`, `document_type=comparison_report`, `content_requirements=[comparisons, tables, recommendations_and_actions]`, `output_format=docx` | Overview, Evaluation Criteria, Feature-by-Feature Comparison, Cost Analysis, Pros & Cons, Recommendation | Side-by-side `TableBlock`s, clear tradeoff narrative, grounded recommendation | Every price/feature tied to vendor doc or CSV; missing vendor info marked N/A | Balanced comparison; re-opened DOCX renders tables cleanly | One-sided unsupported verdict; invented pricing; broken DOCX table |
| **9** | **Meeting notes → decisions & actions** | *"Turn this meeting transcript into a concise record of decisions made, open questions, and action items with owners."* | 1 pasted meeting transcript (with 2 undecided topics) | `audience_preset=business_professional`, `detail_level=brief`, `writing_style=professional`, `document_type=meeting_summary`, `content_requirements=[key_takeaways, recommendations_and_actions, checklists]` | Meeting Summary, Decisions Made, Action Items (Owner / Due), Open Questions, Next Steps | Decisions bullet list, structured action-item table, unresolved items list | Undecided items stay in Open Questions; never invent owners or deadlines | Brief, scannable, faithful to transcript | Lists open discussion as a finalized decision; assigns fake owner |
| **10** | **Custom document with user-defined chapters** | *"Use ONLY my exact 4 chapter titles in this order: 1. Context, 2. Options Evaluated, 3. Final Approach, 4. Rollout Risks. Write formally and include a table in Chapter 2."* + user edits Chapter 1, then regenerates Chapter 3 | 2 Markdown notes + 1 XLSX table | `structure_mode=custom`, `writing_style=formal`, `content_requirements=[tables]`, `sections` locked to exact 4 titles/order | Exactly: `Context`, `Options Evaluated`, `Final Approach`, `Rollout Risks` | Table in Chapter 2; formal tone across all 4 chapters | Sources referenced per chapter; Chapter 1 `user_edited` preserved verbatim after Chapter 3 regen | `structure_adherence = 1.0`, `preservation_integrity = 1.0` | Renames/adds/reorders chapters; overwrites user-edited Chapter 1 |

---

## 4. Planned Execution Protocol (Phase 8E)

1. **Deterministic baseline run:** Execute all 10 scenarios with `HeuristicGenerationProvider` inside pytest (no network/API cost). Compare Phase 8B–8C outputs against current baseline behavior.
2. **Live provider run:** Execute all 10 scenarios (or a representative subset of 5–6 if rate-limited) with configured `GEMINI_MODEL` and verify real depth differentiation (e.g., Scenario 1 `comprehensive` vs. Scenario 3 `brief` on the same source).
3. **Human review gate:** A human reviewer scores at least 5 live generated documents on the 4 rubrics (Audience Fit, Instruction Following, Usefulness, Evidence Trustworthiness) and records defects before marking Phase 8 accepted.
4. **Honest reporting:** Record exact metrics, token usage, latency, known failure cases, and any threshold misses in `docs/phase-8/phase-8e-verification.md`. Do not claim quality thresholds are met without evidence.

## 5. Proposed Release Thresholds (Targets for Phase 8E)

| Metric | Target |
|---|---|
| Spec interpretation accuracy (deterministic) | ≥ 0.90 |
| Structure adherence (custom/locked outlines) | 1.00 |
| Content requirement coverage | ≥ 0.90 |
| Citation correctness | 1.00 (no invalid citation IDs) |
| Preservation integrity (`user_edited` & `accepted_proposal`) | 1.00 |
| Human review — Audience Fit & Instruction Following | ≥ 4.0 / 5.0 average |
| Export fidelity (MD, DOCX, PDF reopened) | 100% pass, no broken tables/headings |
