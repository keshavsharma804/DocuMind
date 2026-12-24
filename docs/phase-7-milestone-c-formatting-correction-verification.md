# Phase 7 Milestone C — Formatting-Preserving Tiptap Serialization Correction

**Date:** 2026-12-23 IST  
**Project:** `D:\DocuMind`  
**Decision:** `FORMATTING_CORRECTION_ACCEPTED`

## 1. Root Cause & Existing Representation

Previously, `frontend/components/section-editor.tsx` serialized edits with `editor.getText({ blockSeparator: "\n\n" })` and initialized the editor with `plainTextToHtml(section.text)`. Even though the Tiptap toolbar offered bold, italic, lists, and code blocks, saving stripped all formatting down to plain paragraph blocks.

`CanonicalDocument` `1.0` (`backend/app/generation/schemas.py`) already supports structured block types (`paragraph`, `heading`, `bullet_list`, `numbered_list`, `table`, `code_block`, `quote`, `formula`, `callout`, `citation_reference`, `diagram_placeholder`), but had no inline-mark representation or strict Tiptap JSON contract.

## 2. Final Structured Content Contract

Added `backend/app/documents/richtext.py` defining a strict, HTML-free Pydantic v2 codec (`extra="forbid"`, bounded counts/lengths):

- **Root:** `doc`
- **Block nodes:** `paragraph`, `bulletList` → `listItem` → `paragraph`, `orderedList` (optional `attrs.start`) → `listItem` → `paragraph`, `codeBlock` (optional `attrs.language`), `heading` (level `1..6`), `blockquote` → `paragraph`
- **Inline nodes:** `text`, `hardBreak`
- **Marks:** `bold`, `italic`, `code` (inline code; duplicates rejected)
- **Rejected:** any unknown/unsafe node or mark type (e.g., `script`, `rawHtml`, `link`, `iframe`) returns HTTP `422`

### Additive CanonicalDocument 1.0 Persistence (no migration needed)

- `section["blocks"]` stores canonical `CanonicalDocument 1.0` blocks (`paragraph`, `bullet_list`, `numbered_list`, `code_block`, `heading`, `quote`), with inline runs preserved in `block["metadata"]["runs"]`, `item_runs`, and `paragraph_runs`, and empty paragraphs flagged via `metadata.empty_paragraph=True`.
- `section["metadata"]["tiptap_doc"]` stores the validated Tiptap JSON for lossless editor reload.
- Historical plain-text `CanonicalDocument 1.0` sections without `tiptap_doc` seamlessly reconstruct Tiptap JSON via `blocks_to_tiptap_doc(...)` (supporting both legacy `list`/`code` and canonical `bullet_list`/`numbered_list`/`code_block`/`heading`/`quote` blocks).
- `SectionEditRequest` remains backward compatible: accepts either `rich_content` (preferred) or legacy `content` string (rejecting requests missing both with `422`).
- Zero `dangerouslySetInnerHTML` and zero raw HTML stored anywhere in PostgreSQL.

## 3. Files Created & Modified

- **Created:**
  - `backend/app/documents/richtext.py`
  - `tests/documents/test_richtext_unit.py`
  - `docs/phase-7-milestone-c-formatting-correction-verification.md`
- **Modified:**
  - `backend/app/documents/schemas.py` (`rich_content` on `DocumentSectionDetail` & `SectionEditRequest`)
  - `backend/app/documents/service.py` (persist/reload structured `rich_content`, preserve citations/evidence/unrelated sections/history/optimistic concurrency/`user_edited` origin)
  - `backend/app/exports/markdown.py` (render `**bold**`, `*italic*`, `` `code` ``, canonical block types)
  - `backend/app/exports/docx.py` (render bold/italic/Courier New inline runs & canonical block types)
  - `backend/app/exports/pdf.py` (DejaVuSans italic/bold-italic font family registration, inline RML marks, canonical block types)
  - `frontend/components/section-editor.tsx` (`editor.getJSON()`, `sanitizeForBackend`, added inline `` `code` `` button, disabled unsupported `strike`/`horizontalRule`, zero `plainTextToHtml`/`getText`)
  - `tests/documents/test_documents_integration.py` (added live Docker `test_rich_formatting_roundtrip_exports_and_validation`)
  - `docs/phase-7-milestone-c-verification.md` (corrected OpenAPI counts & linked this report)
  - `docs/architecture.md`, `TRACKER.md`

## 4. OpenAPI Count Correction

Inspected live `http://127.0.0.1:8000/openapi.json`:
- **Total OpenAPI paths:** `70` (up from `65` after Milestone B)
- **Total HTTP operations:** `82`
- **Milestone C paths added:** **`5`**
- **Milestone C HTTP operations added:** **`7`** (`GET`/`POST` `.../export`, `GET` `.../sections`, `GET`/`PATCH` `.../sections/{section_id}`, `GET` `.../sections/{section_id}/revisions`, `GET` `.../exports/{export_id}/download`)
- No duplicate routes found.

## 5. Verification Results

- **Ruff check & format:** `All checks passed!` (6 files formatted, 7 unchanged)
- **Frontend `npm run lint`:** `0 errors, 0 warnings`
- **Frontend `npm run typecheck`:** passed (`next typegen && tsc --noEmit`)
- **Frontend `npm run build`:** passed (Next.js 16.5.3 Turbopack, `/documents/[id]`)
- **Offline backend pytest (`-c backend/pyproject.toml`):** **`276 passed, 24 skipped, 0 failed, 1 warning in 19.10s`**
- **Live Docker integration pytest (`docker compose --profile test run --rm tests`):** **`300 passed, 0 failed, 0 skipped, 2 warnings in 41.15s`**
  - Verified live PostgreSQL save & reload of bold, italic, inline code, bullet list, ordered list, SQL code block, and mixed formatting.
  - Verified `422` rejection of unsupported `<script>`/`rawHtml` nodes.
  - Verified backward compatibility of plain-text `CanonicalDocument 1.0` sections loading into `rich_content`.
  - Verified Markdown (`**strict SLA**`, `*zero drift*`, `` `pgvector` ``, fenced SQL), DOCX (reopened via `python-docx`, checked run `bold`/`italic`/`Courier New`), and PDF (reopened via `pymupdf`, checked extracted text & code block).
  - Verified all Phase 1–6 and Milestone A/B/C regressions pass.

## 6. Remaining Limitations

1. Links, strikethrough, tables, and nested lists inside the Tiptap editor are intentionally excluded from this minimal Milestone C contract (tables generated by AI remain preserved untouched in `CanonicalDocument 1.0` and export properly, but are not edited inside Tiptap yet).
2. Automated Playwright visual/interaction testing of `/documents/[id]` and rebuilding the containerized `frontend` image remain deferred to Milestone D/E.
3. Two pre-existing harmless warnings: Starlette `httpx2` deprecation and SQLAlchemy `SAWarning: Did not recognize type 'vector'`.
