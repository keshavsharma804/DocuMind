# DocuMind Phase 8A — Architecture & Implementation Design

**Date:** 23 December 2026  
**Status:** Design proposal — awaiting approval before Phase 8B implementation  
**Project:** `D:\DocuMind`

---

## 1. Current Implementation Assessment

Inspected modules and exact reuse vs. gap breakdown:

| Module / File | What Exists Today (Reuse As-Is) | What Needs Extension (Phase 8B–8D) |
|---|---|---|
| `backend/app/planning/schemas.py` | `PlanConfiguration`, `PlanCreateRequest`, `PlanConfigUpdate`, `PlanSection`, `PlanSectionsUpdate`, `DocumentPlanContent`, `MissingInfoItem`, `SourceConflict`, `InformationProvenance`. `extra="forbid"` strict validation. | Add `"comprehensive"` to `DetailLevel`. Add optional `creation_spec` fields (`purpose`, `audience_preset`, `writing_style`, `reading_level`, `terminology_notes`, `custom_instructions`, `content_requirements`, `depth_profile`, `structure_mode`, `output_preferences`). Keep defaults backward-compatible so existing v1 plans validate unchanged. |
| `backend/app/planning/models.py` | `DocumentPlan` stores `content` as **PostgreSQL `JSONB`** with `current_revision`. `DocumentPlanRevision` stores full `snapshot` `JSONB` with `action` check constraint (`created`, `config_updated`, `sections_updated`, `approved`). | **No migration strictly required** for Phase 8B if `creation_spec` lives inside `DocumentPlan.content` JSONB and existing `action` values are reused (`config_updated`, `sections_updated`). A migration is only needed if we later add a new `action` literal (e.g. `spec_updated`) or query by spec fields in SQL. |
| `backend/app/planning/registry.py` | 10 well-structured technical `DocumentTypeSpec` entries with required/optional sections, validation requirements, and suggested diagrams. | Add reusable universal presets (e.g., `learning_notes`, `executive_report`, `standard_operating_procedure`, `comparison_report`, `meeting_summary`, `custom_document`) without altering the existing 10 specs. |
| `backend/app/generation/schemas.py` | `CanonicalDocument` v1.0 with 11 typed `ContentBlock` models, `ProvenanceKind` (`source_excerpt`, `user_input`, `ai_explanation`, `inference`, `assumption`, `unresolved`), `Citation`, `UnresolvedItem`, `KnowledgeConflict`, `GenerationEffectiveOptions`. | Widen `detail_level` literal to include `"comprehensive"`. Carry `content_requirements`, `writing_style`, `reading_level`, `terminology_notes`, `custom_instructions`, `purpose`, and `depth_budget` inside `GenerationEffectiveOptions`. No breaking change to `CanonicalDocument` schema v1.0. |
| `backend/app/generation/engine.py` | Bounded extract-then-generate pipeline, `EvidenceIndex`, `payload["document"]` & `payload["section"]` passed to provider, retry loop, token/cost tracking, `allow_explanations`. | Apply `DEPTH_PROFILES` to actual budgets (`max_tokens`, `max_section_items`, `evidence_budget`, prompt guidance). Inject typed `content_requirements` and `writing_preferences` into section prompts and heuristic fallback. Add optional `target_section_ids` for single-section regeneration. |
| `backend/app/documents/service.py` | `merge_preserved_user_edited_sections()` copies `content_origin='user_edited'` sections from previous version into newly generated document. Immutable document versioning and optimistic concurrency. | Optionally preserve `accepted_proposal` sections and explicitly locked sections (not just `user_edited`). Ensure section-level regeneration appends a new immutable `GeneratedDocument` version with accurate `content_origin`. |
| `backend/app/documents/schemas.py` & `backend/app/exports/` | `SectionEditRequest`, `DocumentSectionDetail`, `ExportFormat` (`md`, `docx`, `pdf`), validated exporters with SHA-256 sidecars, and scheduled TTL cleanup via Celery Beat. | **Reuse directly.** Map `DocumentCreationSpec.output.format` (`markdown`, `docx`, `pdf`) to existing export endpoints/jobs. |
| `backend/app/jobs/schemas.py` & `backend/app/jobs/tasks.py` | `generate_document` Celery job loads persisted `DocumentPlan` by `plan_id` and forwards `allow_explanations` and `retrieval_mode`. | **Reuse directly.** Because `creation_spec` is persisted & versioned inside `DocumentPlan.content`, background jobs automatically receive the exact approved instructions with no oversized Redis payload. Optionally accept `section_ids` in `payload` for single-section regeneration. |
| `backend/app/retrieval/` | Hybrid dense + PostgreSQL FTS + RRF retrieval with project scoping and provenance. | **Reuse directly.** Higher depth profiles can request slightly larger `top_k` / parent context within bounded limits. |
| `backend/app/planning/evaluation.py` & `backend/app/generation/evaluation.py` | Rule-based deterministic evaluation harnesses with fixed in-memory snapshots. | Extend or add `backend/app/planning/phase8_evaluation.py` (in Phase 8E) reusing the same `BlockSnapshot`/`SourceSnapshot` helpers to measure instruction-following. |
| `frontend/app/projects/[projectId]/page.tsx` | Document creation form with `request_text`, `document_type` dropdown, `source_ids` checkboxes, plan approve button, and background job trigger. | Upgrade in Phase 8D into a progressive-disclosure creation flow: prompt + sources first, optional structured controls drawer, editable outline list before approval. |

---

## 2. Unified Document Creation Specification (`DocumentCreationSpec`)

Rather than creating a separate competing table or duplicating `PlanConfiguration`, Phase 8 extends planning schemas with a cohesive, strict Pydantic v2 model embedded inside `DocumentPlanContent` (and mirrored into `GenerationEffectiveOptions` at generation time).

### A. User Intent
- `request_text: str` (existing, 3–20,000 chars) — primary natural-language request.
- `purpose: str | None` (max 500 chars) — intended outcome (e.g., "onboard new hires", "prepare executive decision memo").
- `additional_instructions: str | None` (max 2,000 chars) — free-form constraints.
- `source_ids: list[UUID]` (existing, max 50) — selected project sources.

### B. Audience
- `audience_preset: Literal["beginner", "student", "technical_professional", "business_professional", "executive", "researcher", "custom"] | None`
- `audience: str` (existing, 1–300 chars) — human-readable description or custom audience label.

### C. Depth (Actionable, Not Just a Label)
- `detail_level: Literal["brief", "standard", "detailed", "comprehensive"]` (widened from 3 to 4 values).

Proposed `DEPTH_PROFILES` mapping (enforced inside `generation/engine.py`, bounded by global settings):

| Depth | Target Section Words | `max_section_items` | `evidence_budget` (chars) | `max_tokens` per Section | Structural Expectation |
|---|---:|---:|---:|---:|---|
| `brief` | 80–180 | 6 | 2,500 | 768 | Concise summary + key points; skip lengthy background |
| `standard` | 200–450 | 12 | 5,000 | 1,536 | Balanced prose, bullets, and source evidence |
| `detailed` | 450–900 | 20 | 8,000 | 3,072 | Thorough explanations, examples, tables where requested |
| `comprehensive` | 800–1,600 | 30 | 12,000 | 4,096 | Deep coverage, worked examples, edge cases, definitions, full citations |

*Note: Per-job `generation_max_total_tokens` and `generation_max_cost_usd` caps remain authoritative so `comprehensive` stays cost-bounded.*

### D. Structure
- `structure_mode: Literal["auto", "template", "custom"] = "auto"`
- Reuses existing `sections: list[PlanSection]` (each with `section_id`, `title`, `description`, `required`, `required_content`, `expected_content_types`, `source_references`).
- Users can **add, remove, rename, reorder**, and toggle `required` before plan approval using the existing `PATCH /api/v1/projects/{project_id}/plans/{plan_id}/sections` route.
- Custom templates can be selected from the expanded `DOCUMENT_TYPE_REGISTRY` (existing 10 + 6 new general presets).

### E. Content Requirements
Typed enum flags replacing ambiguous free-text guesses:

```python
ContentRequirement = Literal[
    "simple_explanations",
    "technical_explanations",
    "practical_examples",
    "step_by_step_instructions",
    "tables",
    "comparisons",
    "key_takeaways",
    "important_definitions",
    "checklists",
    "faqs",
    "exercises_and_questions",
    "recommendations_and_actions",
]
```

Mapping to existing `CanonicalDocument` v1.0 blocks (zero new block schemas needed):
- `step_by_step_instructions`, `checklists` → `numbered_list` / `bullet_list`
- `tables`, `comparisons` → `table`
- `important_definitions`, `key_takeaways` → `callout` / `bullet_list`
- `practical_examples` → `paragraph` / `code_block` / `callout`
- `faqs`, `exercises_and_questions` → `heading` + `paragraph` / `numbered_list`
- `recommendations_and_actions` → `table` or `numbered_list` (Action / Owner / Due when present in sources; marked missing otherwise)

### F. Writing Preferences
- `writing_style: Literal["formal", "professional", "conversational", "academic", "instructional"] = "professional"`
- `reading_level: Literal["simple", "standard", "advanced"] = "standard"`
- `tone: str` (existing, 1–80 chars)
- `language: str` (existing BCP-47 validated, default `"en"`)
- `terminology_preferences: str | None` (max 500 chars) — preferred terms, acronyms to define, or terms to avoid.

### G. Source & Evidence Requirements
Reuses existing fields directly:
- `source_grounding_required: bool = True`
- `citation_required: bool = False` (or auto-recommended when `audience_preset in {"researcher", "executive"}` or sources > 1)
- `allow_explanations: bool` (existing generation flag — clearly distinguishes `source_fact` from `ai_explanation` via `ProvenanceKind`)
- Existing `MissingInfoItem` and `SourceConflict` records preserved verbatim; unsupported factual claims remain forbidden.

### H. Output Requirements
- `output_format: OutputFormat` (existing: `"markdown" | "html" | "json" | "docx" | "pdf"`)
- `include_toc: bool = False` (consumed by Markdown/DOCX/PDF exporters in Phase 8C/later)
- `include_references_section: bool = True` (default true when `citation_required=True`)
- Reuses existing `backend/app/exports/{markdown,docx,pdf}.py` and background `export_document` job.

---

## 3. Proposed User Workflow (Natural-Language First)

```
[1. Describe + Select Sources]
        │  User enters natural-language request & picks project sources
        │  (Optional: expand "Customize options" for audience/depth/content/style/output)
        ▼
[2. Interpret & Propose Spec + Outline]   POST /api/v1/projects/{id}/plans
        │  Backend infers missing defaults, records assumptions & conflicts,
        │  returns draft DocumentPlan + CreationSpec + editable sections
        ▼
[3. Review & Refine (Optional)]
        │  User tweaks config/spec (PATCH .../config)
        │  User adds/removes/renames/reorders sections (PATCH .../sections)
        ▼
[4. Approve Outline]                      POST /api/v1/projects/{id}/plans/{plan_id}/approve
        │  Validates blocking issues; locks plan revision for generation
        ▼
[5. Background Generation]                POST /api/v1/projects/{id}/jobs (generate_document)
        │  Worker loads approved plan + spec from PostgreSQL, applies depth profile
        │  & content requirements, preserves source provenance
        ▼
[6. Review, Edit, Regenerate & Export]
        │  User edits sections in Tiptap (immutable versions)
        │  User regenerates single section (preserves user_edited & accepted_proposal)
        │  User exports MD / DOCX / PDF via existing export pipeline
```

**Progressive disclosure principle:** A user who only types *"Create detailed beginner learning notes from this lecture transcript"* and clicks **Create Plan** must never be forced to fill out 15 form fields. All structured controls have smart inferred defaults and remain editable in the review step.

---

## 4. Data Model, Versioning & API Impact

### Database Schema (Zero Migration Required for Phase 8B)
- `DocumentPlan.content` (`JSONB`) stores the extended `PlanConfiguration` / `creation_spec` fields with safe defaults so all existing rows deserialize cleanly.
- `DocumentPlanRevision.snapshot` (`JSONB`) automatically versions every spec, config, and section edit using existing actions (`created`, `config_updated`, `sections_updated`, `approved`).
- `DocumentGeneration.options` (`JSONB`) records the exact resolved `GenerationEffectiveOptions` (including `depth_budget`, `content_requirements`, `writing_style`, `reading_level`) used for that run, ensuring full auditability and replay across background jobs.
- `GeneratedDocument.document` (`JSONB`) remains `CanonicalDocument` schema v1.0.

### API Surface (Minimal Extensions)
| Endpoint | Change |
|---|---|
| `POST /api/v1/projects/{id}/plans` | Extend `PlanCreateRequest` with optional Phase 8 fields (`purpose`, `audience_preset`, `content_requirements`, `writing_style`, `reading_level`, `terminology_preferences`, `additional_instructions`, `structure_mode`, `detail_level="comprehensive"`). |
| `PATCH /api/v1/projects/{id}/plans/{plan_id}/config` | Extend `PlanConfigUpdate` with the same optional fields. |
| `PATCH /api/v1/projects/{id}/plans/{plan_id}/sections` | **Reuse as-is** (already validates unique `section_id`, order, title, description, `required`, `required_content`). |
| `POST /api/v1/projects/{id}/plans/{plan_id}/approve` | **Reuse as-is.** |
| `POST /api/v1/projects/{id}/jobs` (`generate_document`) | Add optional `target_section_ids: list[str]` for single/subset section regeneration. Worker still loads the authoritative plan/spec from PostgreSQL. |
| `GET /api/v1/document-types` | Returns existing 10 technical types + 6 new general presets (backward compatible). |
| Export endpoints (`/export`, `/exports/{export_id}/download`) | **Reuse as-is.** |

### Preservation on Regeneration
Extend `merge_preserved_user_edited_sections()` in `backend/app/documents/service.py` to:
1. Preserve both `content_origin='user_edited'` **and** `content_origin='accepted_proposal'` sections during full regeneration (unless explicitly listed in `force_regenerate_section_ids`).
2. When `target_section_ids` is supplied, copy **all other sections** unchanged from the previous latest document version and increment `version` immutably.

---

## 5. Frontend Interaction Design (Phase 8D Preview)

In `frontend/app/projects/[projectId]/page.tsx` (Documents tab):
1. **Primary bar (always visible):** Natural-language request textarea + source multi-select chips + `"Create plan"` button.
2. **Collapsible `"Customize document"` panel (closed by default):**
   - **Audience** chips (`Beginner`, `Student`, `Technical`, `Business`, `Executive`, `Researcher`, `Custom`).
   - **Depth** segmented control (`Brief`, `Standard`, `Detailed`, `Comprehensive`) with short behavioral hint (e.g., *"~800–1,600 words/section, deep examples"*).
   - **Document type / template** selector (grouped: *General* vs. *Technical*).
   - **Content requirements** multi-select pill checkboxes (12 options).
   - **Writing style & reading level** + language + terminology notes.
   - **Evidence & output** toggles (`Require citations`, `Allow AI explanations`, `Markdown / DOCX / PDF`).
3. **Draft Plan Review Card:**
   - Displays inferred spec summary as editable badges (*Audience · Depth · Style · Format*).
   - Interactive outline list with **Move Up / Move Down, Rename, Required/Optional toggle, Remove, and Add Section**.
   - **Approve & Generate** action triggers existing `approve` → `generate_document` job flow.
4. **Document Workspace (`/documents/[id]`):**
   - Add per-section **"Regenerate section"** button with optional micro-instruction (e.g., *"Make simpler"* / *"Add a table"*), respecting existing `user_edited` lock badge.

---

## 6. Dependencies, Risks & Mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| **`comprehensive` runs hit token/cost/time limits** | High | Enforce `generation_max_total_tokens` and `generation_max_cost_usd`; keep Celery `soft_time_limit`; report partial completion honestly with retryable failed sections. |
| **Instruction drift (model ignores audience/content flags)** | High | Put explicit structured constraints in system/user prompt **and** add deterministic post-generation warnings (e.g., missing `table` when `tables` requested). Measure via Phase 8E eval suite. |
| **Breaking existing plans or API clients** | Medium | Make every new field optional with safe defaults; do not bump `CanonicalDocument` from `1.0`; run existing Phases 1–7 regression tests. |
| **Overwhelming UI with too many fields** | Medium | Progressive disclosure: natural-language input stays primary; structured controls collapse by default and are also editable post-interpretation. |
| **Overwriting user edits during regeneration** | High | Preserve `user_edited` and `accepted_proposal` by default; require explicit opt-in to regenerate a locked section. |
| **Unresolved Milestone E job test flake** | Medium | Before Phase 8C/8E load testing, verify `test_background_jobs_full_lifecycle_idempotency_and_isolation` so background generation reliability is solid. |
