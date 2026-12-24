# DocuMind — Controlled Real-User Testing Plan

**Status:** Protocol ready. **No external users have been invited and no user feedback has been collected yet.**

## 1. Cohort

- **Size:** 5–10 individual testers (mix of software developers, AI engineers, and technical students).
- **Isolation:** Each tester registers their own account and works strictly inside their own projects/sources.

## 2. Guided Tasks

1. Register an account on `/register` and complete (or skip + restart from `/settings`) the 4-step Product Tour.
2. Create a project and rename it on `/projects`.
3. Upload a technical PDF/Markdown file or paste real architecture notes under `Sources`, then click `Index`.
4. Create a document plan under `Documents`, review it, approve it, and run background generation.
5. Open the generated document in `/documents/[id]`, inspect citations/evidence in the right panel.
6. Edit a section with bold, italic, inline code, and a list; save as a new immutable version and verify formatting survives reload.
7. Compare versions (`Compare` tab) and export the document to Markdown, DOCX, and PDF via background export jobs.
8. Open `/intelligence` and run consistency analysis.

## 3. Metrics to Record (Actual Observations Only)

| Metric | Target / Observation |
|---|---|
| Task completion rate (1–8) | Record actual % per task |
| Time to first useful generated document | Record median & range |
| Background generation success rate | Record completed / attempted |
| Export success rate (MD / DOCX / PDF) | Record completed / attempted |
| Rich-text editing errors or conflicts | Record count & repro steps |
| Top 3 points of user confusion | Collect verbatim notes |
| Repeat usage within 7 days | Track returning accounts |

## 4. Feedback Template

- **Tester role / date:**
- **Task attempted:**
- **Did it succeed? (Yes / Partial / No):**
- **What felt clear:**
- **What felt confusing or broken:**
- **Screenshot / error message (no secrets or private source text):**
