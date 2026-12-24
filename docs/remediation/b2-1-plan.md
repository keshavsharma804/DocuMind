# B2.1 Implementation Plan

## Phase 0 — Inspection Findings

### Where nested list hierarchy is lost
- `_list_items_to_runs()` (richtext.py:459-478): When a `RichListItemNode` contains a `RichBulletListNode`/`RichOrderedListNode`, it calls `_nested_list_to_text()` which flattens the nested list into indented plain text (`"    - Nested item"`). The canonical `items` list stores flat strings, so nesting is destroyed.
- `blocks_to_tiptap_doc()` (richtext.py:561-584): Reconstructs lists from flat `items` strings, so no nested structure can be restored.

### Where table cell content is restricted
- `RichTableCellNode.content` (richtext.py:158): Typed as `list[RichParagraphNode]` only — no lists or other block types within cells.
- `_table_to_canonical()` (richtext.py:494-526): Flattens cell content to a single joined string per cell.
- `_canonical_table_to_tiptap()` (richtext.py:627-662): Reconstructs each cell as a single paragraph.

## Phase 1 — Nested List Preservation

**Canonical schema change (additive, backward-compatible):**
- List items change from flat `str` to `dict[str, Any]` with keys: `text` (str), `runs` (list), `items` (list[dict] | None for nested lists)
- Backward compatibility: If an item is a plain `str`, treat it as `{"text": str, "runs": [], "items": None}`

**Code changes in `richtext.py`:**
- `_list_items_to_runs()`: Recursively handle nested lists, producing nested item dicts instead of flattening
- `blocks_to_tiptap_doc()`: Reconstruct nested list structure from nested item dicts
- Update `tiptap_doc_to_plain_text()` for nested lists (indentation)

## Phase 2 — Rich Table Cell Content

**Schema change:**
- `RichTableCellNode.content`: Change from `list[RichParagraphNode]` to `list[RichParagraphNode | RichBulletListNode | RichOrderedListNode]`

**Code changes in `richtext.py`:**
- `_table_to_canonical()`: Preserve cell content structure (paragraphs + lists) instead of flattening to string
- `_canonical_table_to_tiptap()`: Reconstruct cell content with paragraphs and lists

**Export changes:**
- `markdown.py`: Render nested lists in table cells
- `docx.py`: Render lists inside table cells
- `pdf.py`: Render lists inside table cells

## Phase 3 — Export Verification

Test nested lists and rich table cells through save → reload → MD/DOCX/PDF export.

## Phase 4 — Testing

Add regression tests for nested lists and rich table cells.

## Phase 5 — Documentation

Create `docs/remediation/b2-1-richtext-roundtrip.md`. Update TRACKER.md and remediation-roadmap.md.
