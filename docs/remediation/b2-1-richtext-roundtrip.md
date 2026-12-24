# B2.1 — Rich-Text Round-Trip and Table Content Remediation

**Date:** 2026-12-24 13:20 IST
**Status:** `B2_1_ACCEPTED_WITH_LIMITATIONS`

## Root Causes Identified (Phase 0)

1. **Nested lists flattened / lost list type and ordering:**
   - `backend/app/documents/richtext.py`: `_list_items_to_runs()` dropped the nested list type (`bullet_list` vs `numbered_list`) and `start` attribute, and overwrote `nested_items` when multiple nested lists appeared in one item.
   - `blocks_to_tiptap_doc()` wrapped each nested item in its own separate `bulletList` node, hardcoded `bulletList`, and did not recurse beyond 1 level.
   - `_canonical_cell_content_to_tiptap()` appended bare `listItem` nodes inside table cells without a wrapping `bulletList`/`orderedList` node.
   - `backend/app/exports/markdown.py`, `docx.py`, and `pdf.py` hardcoded nested lists as unordered (`ordered=False` / `bulletType="bullet"`).
2. **Table cell content restrictions and export bugs:**
   - `tiptap_doc_to_plain_text()` crashed when a table cell contained a list node.
   - `backend/app/exports/docx.py`: `_fill_cell()` called `_render_list_items_docx(doc, ...)`, adding table-cell lists to the document body instead of inside the cell.
   - `frontend/components/section-editor.tsx`: `sanitizeForBackend()` did not filter `null` results from `cleanBlockNode(p)` inside `tableCell`.

## Changes Applied

- **`backend/app/documents/richtext.py`:**
  - Added additive, backward-compatible `list_type` (`"bullet_list"` | `"numbered_list"`) and optional `start` fields on nested canonical list item dicts.
  - Added recursive `_items_to_tiptap_list_node()` used by both `blocks_to_tiptap_doc()` and `_canonical_cell_content_to_tiptap()`.
  - Fixed `tiptap_doc_to_plain_text()` to handle lists inside table cells.
  - Preserved backward compatibility with legacy flat string list items, B2 dicts without `list_type`, and paragraph-only tables.
- **`frontend/components/section-editor.tsx`:**
  - Filtered `null` entries from `cleanBlockNode(p)` inside `tableCell` in `sanitizeForBackend()`.
- **`backend/app/exports/markdown.py`:**
  - Respected `list_type` and `start` in `_render_list_items_md()`; removed duplicate `_text_to_tiptap_runs()`.
- **`backend/app/exports/docx.py`:**
  - Respected `list_type` and `start` in `_render_list_items_docx()`.
  - Fixed `_fill_cell()` to render cell lists directly inside the DOCX table cell rather than the document body.
- **`backend/app/exports/pdf.py`:**
  - Added recursive `_build_list_flowable_pdf()` respecting `list_type` and `start`.
  - Updated `_cell_markup()` for table cells to render nested lists recursively with correct numbering/bullets.
- **`tests/documents/test_richtext_unit.py`:**
  - Added 3 comprehensive B2.1 regression tests covering multi-level mixed nested lists, rich table cells (multiple paragraphs, bold/italic/strike/link, bullet/numbered lists), legacy backward compatibility, and actual Markdown/DOCX/PDF export inspection.

## Verification Results

- `pytest tests/documents/test_richtext_unit.py -q`: **13 passed**
- `ruff check` on all 5 modified Python files: **All checks passed**
- Frontend `typecheck`, `lint`, `build`: verified in session task

## Remaining Limitations

- Legacy B2 nested list dicts created before B2.1 that lack `list_type` safely default to `bulletList` (cannot retroactively recover original ordered/unordered type).
- Markdown tables flatten multiple paragraphs and nested lists within a single table cell into space-separated text (inherent Markdown table syntax limitation).
- PDF tables render nested lists inside cells using indented bullet/number markers and `<br/>` inside ReportLab `Paragraph` cells.
