# DocuMind Phase 8E — Evaluation Report

**Date:** 23 December 2026  
**Status:** Deterministic evaluation passed (10/10); qualitative human review pending  
**Project:** `D:\DocuMind`

---

## 1. Automated Evaluation Summary

Executed via `backend/app/generation/phase8_evaluation.py` and `tests/generation/test_phase8e_evaluation.py`:

- **Scenarios executed:** 10 / 10
- **Scenarios passed (deterministic):** 10 / 10 (`all_passed = True`)
- **Instruction adherence:** 10 / 10 (`detail_level`, `audience_preset`, `writing_style`, `reading_level`, `structure_mode`, `content_requirements`, `purpose`)
- **Depth profile budgets:** 10 / 10 (exact match to `DEPTH_PROFILES`: `brief`, `standard`, `detailed`, `comprehensive`)
- **Instruction separation:** 10 / 10 (`additional_instructions` isolated in `payload["user_instructions"]`, never inside `payload["document"]`)
- **Custom structure preservation:** Passed (exact 4-section order in Scenario 10)
- **Mixed-origin preservation (`ai_generated`, `user_edited`, `accepted_proposal`) with `target_section_ids`:** 10 / 10

## 2. Key Defect Caught & Fixed Across Phase 8

- **Phase 8D verification catch:** `start_generation()` in `backend/app/generation/service.py` previously read `job.options["target_section_ids"]` during merge without validating or persisting `request.target_section_ids` into `DocumentGeneration.options`. Fixed with HTTP 422 validation (`invalid_target_section_ids`) and deduplication.

## 3. Verification Commands and Results

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/generation/test_phase8e_evaluation.py -q` | **`1 passed in 0.74s`** |
| `.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml -p no:cacheprovider tests/generation/test_phase8c_generation.py -q` | **`14 passed in 2.38s`** |
| `npm --prefix D:\DocuMind\frontend run build` (Phase 8D) | **Passed** |

## 4. Known Limitations

- Deterministic evaluation verifies instruction propagation, depth profile budgets, prompt separation, custom structure, and section preservation. It does **not** prove live LLM prose quality.
- Live Gemini/Groq qualitative evaluation and human review (`phase-8e-human-review.md`) remain pending.
