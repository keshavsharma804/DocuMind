# Phase 7 Milestone C Verification — Section-Level Editing & Validated Exports

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**API Version:** `0.7.1` (**70 OpenAPI paths**, 82 HTTP operations; **5 new Milestone C paths / 7 HTTP operations**)  
**Migration Head:** `0007_phase_7_productization` (no new migration needed; reuses `generated_documents`, `document_generations`, and `section_version_history` from `0004`/`0006`)  
**Decision:** `MILESTONE_C_ACCEPTED` (formatting-loss issue subsequently resolved in [phase-7-milestone-c-formatting-correction-verification.md](phase-7-milestone-c-formatting-correction-verification.md))

## 1. Architecture & Implementation Summary

- **Section-level editing (`backend/app/documents/`)**:
  - `schemas.py` & `service.py`: retrieve all or individual sections, edit a single section creating a new immutable `generated_documents` version (`provider="user_edit"`, `model="section-editor"`), mark edited sections with `content_origin="user_edited"`, preserve all unrelated sections verbatim, preserve `evidence_refs`/`citation_ids`/metadata, and append `section_version_history` snapshots.
  - Optimistic concurrency: `PATCH .../sections/{section_id}` checks `expected_version` against both the requested document version and the latest version for `plan_id`, returning `409 version_conflict` on stale writes.
  - Subsequent AI generation preservation: `backend/app/generation/service.py` calls `merge_preserved_user_edited_sections` when saving a newly generated document so `user_edited` sections survive regeneration.
- **Tiptap section editor (`frontend/`)**:
  - Installed `@tiptap/react` + `@tiptap/starter-kit` (0 npm vulnerabilities).
  - Created `frontend/components/section-editor.tsx` (`immediatelyRender: false`, accessible toolbar with `aria-pressed`, origin badges, dirty/unsaved `beforeunload` warning, `409` conflict message, `role="status"`/`role="alert"` feedback) and `frontend/app/documents/[id]/page.tsx` with direct MD/DOCX/PDF export links.
- **Validated exports (`backend/app/exports/`)**:
  - `markdown.py`: UTF-8 Markdown preserving headings, paragraphs, lists, tables, code blocks, callouts, diagrams, citations, empty sections, and Unicode.
  - `docx.py`: `python-docx` valid `.docx` stream with document metadata, headings, lists, tables, code blocks, citations, and Unicode.
  - `pdf.py`: `reportlab` Platypus PDF with DejaVuSans Unicode TTF fonts (`fonts-dejavu-core` installed in `infrastructure/backend.Dockerfile`), headings, lists, repeating-header tables, code blocks, citations, and page breaks.
  - `storage.py`: controlled storage root (`EXPORTS_STORAGE_DIR`, `/app/data/exports` backed by Docker named volume `exports_data`), safe traversal-proof key validation, SHA-256 checksums, JSON sidecars, and TTL cleanup (`EXPORTS_TTL_HOURS=72`, `cleanup_expired_exports`).
- **Background export jobs (`backend/app/jobs/tasks.py`)**:
  - Implemented the reserved `export_document` job type supporting `md`, `docx`, and `pdf`, persisting the export artifact and metadata BEFORE marking the job `completed`/`100%`.
- **APIs (`backend/app/api/documents.py`, all guarded by `require_project_owner`)**:
  - `GET /api/v1/projects/{project_id}/documents/{document_id}/sections`
  - `GET /api/v1/projects/{project_id}/documents/{document_id}/sections/{section_id}`
  - `PATCH /api/v1/projects/{project_id}/documents/{document_id}/sections/{section_id}`
  - `GET /api/v1/projects/{project_id}/documents/{document_id}/sections/{section_id}/revisions`
  - `POST /api/v1/projects/{project_id}/documents/{document_id}/export?format=md|docx|pdf`
  - `GET /api/v1/projects/{project_id}/documents/{document_id}/export?format=md|docx|pdf`
  - `GET /api/v1/projects/{project_id}/exports/{export_id}/download`

## 2. Verification Results

- **Ruff check / format**: `All checks passed!`, formatted cleanly.
- **Offline backend pytest**: **`271 passed, 23 skipped, 0 failed, 1 warning in 13.03s`** (including reopening MD, DOCX via `python-docx`, and PDF via `pymupdf` for Unicode, empty, and multi-page large documents).
- **Live Docker integration pytest (`backend`, `worker`, `beat`, `postgres`, `redis`)**: **`294 passed, 0 failed, 0 skipped, 2 warnings in 41.46s`**.
  - Verified all Phase 1–6 regressions, Milestone A auth/isolation, Milestone B jobs & reconciliation, and Milestone C editing, optimistic concurrency (`409`), cross-user/cross-project isolation (`404`), MD/DOCX/PDF file reopening, historical immutable `v1` export, background Celery `export_document` job + idempotency replay + cross-user artifact isolation, classified failed export job, and rollback preserving history (`v3`).
- **Frontend verification**:
  - `npm run lint`: **0 errors, 0 warnings** (after fixing 2 React 19 `react-hooks/set-state-in-effect` rules).
  - `npm run typecheck`: **passed**.
  - `npm run build`: **passed** (`/documents/[id]` compiled cleanly).
- **OpenAPI & Docker health**: API version **`0.7.1`**, **70 paths**, `postgres`/`redis`/`backend`/`worker`/`frontend` healthy, `beat` running, `migrate` exited `0`.

## 3. Known Limitations

1. **No automated browser/Playwright screenshots of `/documents/[id]` yet** — deferred to Milestone D/E UI quality gate. The containerized `frontend` image was not rebuilt for the new `/documents/[id]` route yet (host build passed).
2. **TTL cleanup helper (`cleanup_expired_exports`) is not yet wired to a periodic Beat schedule** — storage uses the controlled `exports_data` named volume with sidecar timestamps ready for scheduled pruning.
3. **Rich formatting round-trip on save (RESOLVED):** Initial Milestone C used `editor.getText({ blockSeparator: "\n\n" })`. Replaced with the strict, HTML-free Tiptap JSON codec (`backend/app/documents/richtext.py`) and additive `rich_content` persistence/exports — see [phase-7-milestone-c-formatting-correction-verification.md](phase-7-milestone-c-formatting-correction-verification.md).
4. **Two harmless warnings**: Starlette `httpx2` deprecation and SQLAlchemy `SAWarning: Did not recognize type 'vector'`.
