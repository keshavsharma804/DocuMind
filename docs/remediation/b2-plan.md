# B2 Implementation Plan

## Phase 0 — Inspection (COMPLETE)
- Tiptap v3.35.3 with StarterKit; Link, Strike, BulletList, OrderedList, ListItem installed
- `strike: false` disables strike; `sanitizeForBackend` strips link/strike/table nodes
- Backend `richtext.py` only supports marks: bold/italic/code; nodes: paragraph/heading/bulletList/orderedList/listItem/codeBlock/heading/blockquote; no nested lists, no table nodes
- `@tiptap/extension-table` not installed
- Export pipelines (md/docx/pdf) don't handle link/strike marks in runs

## Phase 1 — Hyperlink (Frontend + Backend + Exports)
- Enable Link extension in editor (already installed via StarterKit)
- Add link toolbar button with insert/edit/remove dialog
- URL validation (reject javascript:, data:, unsafe schemes)
- Backend: add `link` mark with `href` attr to `richtext.py`
- Exports: render links in md (`[text](url)`), docx (hyperlink), pdf (`<a href>`)

## Phase 2 — Strikethrough
- Enable Strike extension in editor (`strike: false` → enabled)
- Add strike toolbar button with toggle
- Backend: add `strike` mark to `richtext.py`
- Exports: render strike in md (`~~text~~`), docx (`run.font.strike`), pdf (`<strike>`)

## Phase 3 — Tables
- Install `@tiptap/extension-table@3.35.3`
- Add Table, TableRow, TableHeader, TableCell extensions
- Add table toolbar button with insert dialog (rows/cols)
- Add row/column add/delete, delete table actions (context menu or toolbar)
- Backend: add table nodes to `richtext.py`; support in conversion functions
- Exports: tables already partially supported in md/docx/pdf; verify

## Phase 4 — Nested Lists
- ListItem already supports nesting via Tiptap; enable in editor
- Backend: allow `RichListItemNode.content` to contain nested bulletList/orderedList
- Exports: verify nested list rendering

## Phase 5 — Toolbar & Editor Experience
- Match existing design (active states, disabled handling, accessible labels)
- Responsive at desktop/mobile

## Phase 6 — Persistence & Export Compatibility
- Test save/reload for all formats
- Test MD/DOCX/PDF export for all formats
- Document limitations

## Phase 7 — Testing
- Backend unit tests for richtext codec + exports
- Frontend tests for editor behavior
- Run pytest, ruff, typecheck, lint, build

## Phase 8 — Documentation
- `docs/remediation/b2-tiptap-editor-improvements.md`
- Update `TRACKER.md`, `docs/audit/remediation-roadmap.md`
