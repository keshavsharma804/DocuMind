# DocuMind Phase 8 — Overview: Advanced, User-Controlled Document Creation

**Date:** 23 December 2026  
**Status:** Milestone 8B (Document Creation Specification) implemented & offline-verified; Phase 8C pending approval  
**Project:** `D:\DocuMind`

---

## 1. Purpose

Phase 8 transforms DocuMind's document creation pipeline from a basic prompt-to-technical-document generator into a **user-controlled, evidence-backed document creation workspace** serving both technical and non-technical users.

Users keep natural language as their primary interaction, while gaining optional structured controls over **audience, depth, structure, content requirements, writing preferences, evidence rules, and output format**. These instructions are compiled into a validated **Document Creation Specification (`DocumentCreationSpec`)** that drives planning, generation, validation, and export end to end.

## 2. Why Phase 8 Matters

Today's Phase 3–7 foundation can already ingest 20 source types, build a validated plan, extract knowledge, generate a `CanonicalDocument` v1.0, preserve `user_edited` sections on regeneration, run background jobs, and export Markdown/DOCX/PDF. However, inspecting the code reveals key gaps between that foundation and DocuMind's PRD §6 Phase 8 goals:

| Area | Current State (Verified) | Phase 8 Gap |
|---|---|---|
| **Document types** | 10 technical-focused specs in `backend/app/planning/registry.py` (PRD, SAD, TDD, API docs, DB design, implementation plan, test plan, research report, troubleshooting guide, deployment runbook). | No general-purpose presets (learning notes, executive brief, SOP, meeting decisions, comparison report, custom outline). |
| **Depth (`detail_level`)** | `brief \| standard \| detailed` in `planning/schemas.py` and `generation/schemas.py`. Passed as metadata in the generation prompt payload. | No `comprehensive` level; depth does **not** alter section token budgets, knowledge-item caps, evidence context budgets, or required block patterns. |
| **Content requirements** | `PlanSection` has free-text `required_content` and `expected_content_types`. `CanonicalDocument` already supports 11 block types (`paragraph`, `heading`, `bullet_list`, `numbered_list`, `table`, `code_block`, `quote`, `formula`, `callout`, `citation_reference`, `diagram_placeholder`). | No typed, user-selectable content requirement flags (examples, comparisons, FAQs, exercises, checklists, takeaways, definitions, recommendations) enforced during planning and validation. |
| **Writing preferences** | `audience`, `tone`, `language` exist on `PlanConfiguration`. | No explicit reading level (`simple`/`advanced`), structured writing style enum, terminology preferences, or persistent custom instructions field. |
| **Creation UI** | `frontend/app/projects/[projectId]/page.tsx` exposes only `request_text`, `document_type`, and `source_ids` checkboxes. | Users cannot configure audience, depth, content requirements, style, output format, or edit/reorder/add/remove outline sections before approval. |
| **Regeneration preservation** | `merge_preserved_user_edited_sections()` in `backend/app/documents/service.py` preserves `content_origin='user_edited'`. | Single-section regeneration API and preservation of `accepted_proposal` / locked sections are not yet wired. |
| **Evaluation** | Deterministic heuristic suites in `planning/evaluation.py` and `generation/evaluation.py`. | No instruction-following metrics (audience fit, depth compliance, requested content coverage, custom structure adherence) and no human-reviewed scenarios. |

## 3. Scope and Non-Goals

### In Scope for Phase 8
- Unified, versioned `DocumentCreationSpec` extending existing `PlanConfiguration` / `DocumentPlanContent` (zero new microservices or databases).
- Depth profiles (`brief`, `standard`, `detailed`, `comprehensive`) that materially change generation budgets, prompts, and validation thresholds.
- Content requirement toggles mapped to existing `CanonicalDocument` v1.0 block types.
- Pre-approval outline editing (add, remove, rename, reorder, mark required/optional) via existing `PATCH .../sections` endpoints.
- Natural-language-first UI with collapsible structured controls (progressive disclosure).
- Section-level regeneration while preserving `user_edited` and locked sections.
- Deterministic + human-reviewable evaluation suite covering 10 cross-domain scenarios.

### Out of Scope for Phase 8
- Rich diagram rendering/SVG generation and export (Phase 9).
- Visual frame extraction / full video understanding beyond transcripts (Phase 10).
- General-purpose cross-domain intelligence graph expansion (Phase 11).
- Public deployment, billing, or external research/web browsing during generation.

## 4. Phase 8 Milestone Roadmap

| Milestone | Scope | Depends On | Status |
|---|---|---|---|
| **8A** | Requirements, architecture, API/data design, evaluation plan | Phases 1–7D | **Completed** |
| **8B** | Backend `DocumentCreationSpec` schema, `comprehensive` detail level, 6 non-technical template presets, backward-compatible JSONB persistence | 8A approval | **Completed (offline-verified; awaiting approval for 8C)** |
| **8C** | Generation engine integration (depth budgets, content-requirement enforcement, writing preferences, `accepted_proposal` preservation, single-section regen) | 8B | **Completed (offline-verified; awaiting approval for 8D)** |
| **8D** | Frontend creation flow (natural-language prompt + optional structured controls + spec/outline review & section reordering) | 8B, 8C | **Completed (lint & typecheck verified; awaiting approval for 8E)** |
| **8E** | Phase 8 evaluation harness execution, 10-scenario verification, human review sample, documentation & acceptance | 8C, 8D | **Completed (deterministic 10/10 verified; human review pending)** |

## 5. Related Documents

- [phase-8a-design.md](file:///D:/DocuMind/docs/phase-8/phase-8a-design.md) — Current-state audit, `DocumentCreationSpec` schema, workflow, API/model impact, generation/preservation design, frontend UX, risks.
- [phase-8a-evaluation-plan.md](file:///D:/DocuMind/docs/phase-8/phase-8a-evaluation-plan.md) — 10 realistic evaluation scenarios, instruction-following metrics, failure conditions, and human-review protocol.
- [PRD.md](file:///D:/DocuMind/docs/PRD.md) — Master Product Requirements Document (§6 Phase 8).
