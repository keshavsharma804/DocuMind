# DocuMind Phase 9 — Overview: Visual Intelligence & Diagrams

**Date:** 23 December 2026  
**Status:** Milestone 9A (Design & Evaluation Plan) completed; awaiting approval before Phase 9B  
**Project:** `D:\DocuMind`

---

## 1. Purpose

Phase 9 adds reusable, evidence-backed **Visual Intelligence** to DocuMind so generated documents can include meaningful diagrams (flowcharts, architecture diagrams, concept maps, timelines, decision trees, sequence diagrams) alongside structured prose and tables.

Visuals must communicate **verified information from the user's sources**, never decorative filler.

## 2. Existing Foundation (Verified in Repository)

- `backend/app/planning/schemas.py`: already defines `DiagramType` (`architecture`, `flowchart`, `sequence`, `er`, `class`, `data_flow`, `deployment`) and `DiagramPreference` (`auto`, `none`, `requested`).
- `backend/app/generation/schemas.py`: `CanonicalDocument` v1.0 already includes `DiagramPlaceholderBlock` (`block_type: "diagram_placeholder"`, `diagram_type`, `title`, `description`, `concepts`, `evidence_refs`, `provenance_kind`).
- `backend/app/documents/richtext.py` & `frontend/components/section-editor.tsx`: Tiptap editor persists section `blocks` and rich JSON inside immutable document versions.
- `backend/app/exports/{markdown,docx,pdf}.py`: existing export pipeline with SHA-256 sidecars and TTL cleanup.

## 3. Milestone Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **9A** | Architecture, schema design, security/reliability rules, 10-scenario evaluation plan | **Completed (design only)** |
| **9B** | Versioned diagram JSON schema, validation, node/edge limits, safe Mermaid serializer | **Completed (offline-verified; awaiting approval for 9C)** |
| **9C** | Generation integration (auto-recommend vs explicit request, provenance, regeneration) | **Completed (offline-verified; awaiting approval for 9D)** |
| **9D** | Frontend/Tiptap diagram preview, editing, and safe rendering isolation | **Completed (awaiting approval for 9E)** |
| **9E** | Markdown/DOCX/PDF export rendering + fallback + Phase 9 evaluation execution | **Completed (offline-verified; awaiting approval for Phase 10)** |

## 4. Related Documents

- [phase-9a-design.md](file:///D:/DocuMind/docs/phase-9/phase-9a-design.md)
- [phase-9a-evaluation-plan.md](file:///D:/DocuMind/docs/phase-9/phase-9a-evaluation-plan.md)
