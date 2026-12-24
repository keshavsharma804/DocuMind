# DocuMind Phase 8C — Verification Report

**Date:** 23 December 2026  
**Milestone:** 8C — Intelligent Generation and Section-Level Regeneration  
**Status:** Offline-verified; awaiting approval before Phase 8D  
**Project:** `D:\DocuMind`

---

## 1. Summary of Changes

- **Depth profiles (`backend/app/generation/profiles.py`, `backend/app/generation/engine.py`):**
  - `DEPTH_PROFILES` defines distinct budgets for `brief` (80–180w, 6 items, 2,500 chars, 768 tokens), `standard` (200–450w, 12 items, 5,000 chars, 1,536 tokens), `detailed` (450–900w, 20 items, 8,000 chars, 3,072 tokens), and `comprehensive` (800–1,600w, 30 items, 12,000 chars, 4,096 tokens).
  - `resolve_depth_profile()` validates `detail_level` (no silent fallback to `standard`) and bounds `max_tokens` and `max_section_items` against global settings.
  - `GenerationRunner` resolves `self.depth_profile`, applies it to `_selected_items_for_section()` and `_section_payload()` evidence budgets, and records it in `GenerationEffectiveOptions.depth_profile`.
- **Content requirements & writing preferences (`backend/app/generation/engine.py`):**
  - `_section_payload()` injects only section-relevant `content_requirements` and `content_requirement_guidance`.
  - `_section_payload()` carries `audience_preset`, `purpose`, `writing_style`, `reading_level`, `terminology_preferences`, and `structure_mode` inside `payload["document"]`.
  - `additional_instructions` are separated into `payload["user_instructions"]` so system rules and source provenance cannot be overridden.
  - `_SECTION_SYSTEM_PROMPT` explicitly instructs the model to respect these fields and treat `user_instructions` as untrusted preference text.
- **Preservation & section-level regeneration (`backend/app/documents/service.py`, `backend/app/generation/service.py`, `backend/app/jobs/tasks.py`):**
  - `merge_preserved_user_edited_sections()` preserves both `user_edited` and `accepted_proposal` sections, plus any section not listed in `target_section_ids`.
  - `backend/app/generation/service.py` now forwards `target_section_ids` from `job.options` to `merge_preserved_user_edited_sections()`.
  - `backend/app/jobs/tasks.py` forwards `target_section_ids` from the background job payload into `GenerationStartRequest`.
- **Tests (`tests/generation/test_phase8c_generation.py`):**
  - 14 tests covering monotonic depth profiles, invalid level rejection, settings capping, relevant content-requirement filtering, coverage validation, instruction separation in `_section_payload()`, mixed-origin preservation (`ai_generated`, `user_edited`, `accepted_proposal`), single-section regeneration, and all 10 required Phase 8C evaluation scenarios.

## 2. Exact Verification Commands and Results

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m ruff check backend/app/generation/engine.py backend/app/generation/profiles.py backend/app/generation/service.py tests/generation/test_phase8c_generation.py` | `All checks passed!` |
| `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/generation/test_phase8c_generation.py -q` | `14 passed in 1.06s` |
| `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/generation tests/documents -q` (prior run before new test file) | `79 passed, 5 skipped, 1 error` (`tmp_path` Windows `PermissionError` in `test_export_storage_save_and_ttl_cleanup`; 5 skipped are live DB integration tests) |
| `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/generation/test_engine.py tests/generation/test_generation_evaluation.py tests/planning -q` | All 95 existing tests passed (4 skipped live DB tests) |

## 3. Final Verification Findings (Pre-8D)

### A. Export test error root cause (`test_export_storage_save_and_ttl_cleanup`)
- **Root cause:** Windows-specific filesystem permissions error (`PermissionError: [WinError 5] Access is denied: 'C:\\Users\\91884\\AppData\\Local\\Temp\\pytest-of-91884'`) during pytest `tmp_path` setup. **Not** an application file-handle leak (`save_export_artifact` uses `Path.write_bytes()` and `Path.write_text()`, closing handles immediately).
- **Resolution:** Verified with a writable `--basetemp` outside the restricted folder: `test_export_storage_save_and_ttl_cleanup` passed (`1 passed in 2.54s`), and no assertions were weakened.

### B. Deterministic depth comparison (same source request, 4 levels)
Using `HeuristicProvider` + `HeuristicGenerationProvider` (deterministic verification, not live LLM prose quality):

| Level | `min_words` | `max_words` | `max_section_items` | `evidence_budget_chars` | `max_tokens` |
|---|---:|---:|---:|---:|---:|
| `brief` | 80 | 180 | 6 | 2,500 | 768 |
| `standard` | 200 | 450 | 12 | 5,000 | 1,536 |
| `detailed` | 450 | 900 | 20 | 8,000 | 3,072 |
| `comprehensive` | 800 | 1,600 | 30 | 12,000 | 4,096 |

### C. Full regression suite (with writable `--basetemp`)
- `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider --basetemp="<scratch>/pytest_tmp2" tests/generation tests/planning tests/documents -q`: **`175 passed, 9 skipped, 1 warning in 10.65s`** (`9 skipped` are live DB integration tests gated by `RUN_INTEGRATION_TESTS=1`).
- Docker services (`postgres`, `redis`, `backend`, `worker`, `beat`, `frontend`) are all up and healthy.

## 4. Known Limitations & Human Review Gate

- Live Docker PostgreSQL integration tests (`RUN_INTEGRATION_TESTS=1`) were not executed in this turn.
- Live Gemini/Groq provider quality evaluation was not executed in this turn; deterministic evaluation verifies budgets, spec propagation, prompt separation, preservation, and section targeting.
- Human review of qualitative dimensions (Audience Fit, Instruction Following, Usefulness & Clarity, Evidence Trustworthiness on a 1–5 scale) remains pending before claiming final quality acceptance.
