# DocuMind Phase 9A — Visual Intelligence Evaluation Plan

**Date:** 23 December 2026  
**Status:** Design only — **No Phase 9 evaluation executed yet**  
**Project:** `D:\DocuMind`

---

## 1. Ten Concrete Evaluation Scenarios

| # | Scenario | Expected Type | Structural Checks | Visual / Human Review Criteria |
|---:|---|---|---|---|
| 1 | Simple linear process | Flowchart | 4–6 nodes, single path, valid IDs | Clean flow, readable labels |
| 2 | Branching workflow | Decision tree / Flowchart | Branch node with ≥2 labeled outgoing edges | Unambiguous yes/no conditions |
| 3 | Multi-actor process | Sequence / Swimlane | ≥3 actors, ordered messages | Clear sequence without overlap |
| 4 | Architecture with external services | Architecture | Boundary group separating internal vs external | Clear trust/data boundaries |
| 5 | Architecture with dependencies | Architecture / Component | Directed dependency edges, no dangling refs | Accurate component hierarchy |
| 6 | Concept map | Concept map | Labeled relationship edges between definitions | Helps beginner understand links |
| 7 | Project timeline | Timeline / Roadmap | Chronological milestones grounded in sources | Accurate dates; no invented dates |
| 8 | Conflicting relationships | Architecture / Concept | Conflict marked `unresolved`, not silently merged | Honest representation of uncertainty |
| 9 | Insufficient information | Placeholder / Fallback | Emits clear missing-info note instead of fabricating nodes | Zero hallucinated components |
| 10 | Regeneration after source changes | Architecture / Flowchart | Preserves stable IDs for unchanged nodes, updates version | Accurate diff between v1 and v2 |

## 2. Automated Metrics (Planned for Phase 9B–9E)

- Schema validity rate (`1.0` required)
- Dangling edge rate (`0.0` required)
- Node/edge provenance coverage
- Export preservation rate across Markdown, DOCX, and PDF (`1.0` required)
- Safe-text escaping check (zero unescaped HTML/script tokens)
