# DocuMind Phase 9A — Visual Intelligence Architecture & Design

**Date:** 23 December 2026  
**Status:** Design proposal — **No diagram rendering or generation code implemented yet**  
**Project:** `D:\DocuMind`

---

## 1. Existing Repository vs. Proposed Architecture

| Layer | Exists Today | Proposed in Phase 9B–9E |
|---|---|---|
| Planning | `DiagramType`, `DiagramPreference`, `suggested_diagrams` | Reuse as-is; add optional `concept_map` & `timeline` / `decision_tree` literals when approved in Phase 9B |
| Canonical Document | `DiagramPlaceholderBlock` v1.0 | Keep v1.0 backward-compatible; attach structured `diagram_spec` JSON inside a new optional field or companion metadata |
| Editor | Tiptap rich text (`section-editor.tsx`) | Read-only safe SVG preview node + structured JSON/label editor drawer |
| Exports | Markdown, DOCX, PDF | Markdown: fenced Mermaid block + alt text; DOCX/PDF: high-DPI static PNG/SVG render with retained caption & source metadata |

## 2. Visualization Types (Prioritized)

1. **Process flowcharts** *(P1)* — linear/branching steps, start/end, decisions.
2. **System architecture diagrams** *(P1)* — services, datastores, external APIs, boundaries/groups.
3. **Concept maps** *(P1)* — ideas/definitions connected by labeled relationships.
4. **Project timelines & roadmaps** *(P1)* — milestones, dates, dependencies, owners (only when sourced).
5. **Decision trees** *(P2)* — conditional branches with explicit criteria.
6. **Component & relationship diagrams** *(P2)* — ER/class/module dependencies.
7. **Sequence diagrams** *(P2)* — multi-actor message ordering.
8. **Data tables & structured comparisons** *(Reuse existing `TableBlock`)*.

## 3. Recommended Representation: Constrained Hybrid (JSON Source of Truth → Deterministic Mermaid)

| Approach | Pros | Cons | Verdict |
|---|---|---|---|
| Raw Mermaid text only | Easy for LLMs | Fragile syntax, hard to validate node IDs/provenance, injection risk | Reject as primary |
| Raw SVG/HTML | Full visual control | XSS risk, non-editable, poor versioning | Reject |
| **Constrained JSON Schema → Deterministic Mermaid** | Strict Pydantic validation, stable node/edge IDs, provenance per node/edge, safe text escaping, diffable versions | Requires a small deterministic serializer | **Recommended** |

### Proposed Core Model (`DiagramSpec` v1.0)
- `diagram_id: str` (stable `diag_<hex16>`)
- `diagram_type: DiagramType`
- `title: str` (1–200 chars), `description: str` (1–1000 chars)
- `alt_text: str` (accessibility description, required)
- `nodes: list[DiagramNode]` (`node_id`, `label`, `kind`, `group_id?`, `evidence_refs[]`) — max 40 nodes
- `edges: list[DiagramEdge]` (`edge_id`, `from_node`, `to_node`, `label?`, `style?`, `evidence_refs[]`) — max 80 edges
- `groups: list[DiagramGroup]` (`group_id`, `label`, `parent_group_id?`) — max 10 groups
- `layout: Literal["TB", "LR", "BT", "RL"] = "TB"`
- `provenance_kind: ProvenanceKind`

## 4. Security & Reliability Guardrails

- Strict Pydantic v2 validation (`extra="forbid"`).
- Hard caps: max 40 nodes, max 80 edges, max 10 groups, max label 120 chars, max total serialized payload 64 KB.
- Zero arbitrary HTML, raw `<svg>`, or executable JavaScript; Mermaid rendered in strict/sandbox mode with HTML labels disabled (`securityLevel: "strict"`, `htmlLabels: false`).
- Deterministic fallback: if rendering fails or diagram data is invalid/insufficient, emit a structured text summary + `alt_text` callout rather than failing the document export.

## 5. Editor & Export Strategy

- **Web editor:** isolated client-side SVG preview generated from validated Mermaid + collapsible source/caption panel.
- **Markdown:** fenced ````mermaid` block with title, caption, and `alt_text`.
- **DOCX / PDF:** static high-resolution rendered image (with page-break-avoid) plus caption and retained `alt_text` / source references; never silently dropped.

## 6. Migration Implications

- **Zero DB migrations required** for Phase 9B if `DiagramSpec` lives inside existing `GeneratedDocument.document` JSONB.
