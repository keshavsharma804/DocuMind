# DocuMind

From scattered information to reliable, evolving knowledge.

DocuMind helps teams turn documents, spreadsheets, videos, webpages, and transcripts into structured, evidence-backed knowledge — then create, edit, and maintain useful documents from it.

## What it does today

- **Import information** — Upload PDFs, Word docs, Excel sheets, images, transcripts, YouTube videos, webpages, ZIP archives, and more.
- **Understand & organize** — DocuMind extracts text, identifies topics, and builds a knowledge graph with source traceability.
- **Generate documents** — Describe what you need, review an AI-proposed outline, and generate structured documents with citations.
- **Edit rich sections** — Tiptap rich-text editor with bold, italic, strikethrough, links, tables, and nested lists. Every edit creates an immutable version.
- **Export** — Markdown, DOCX, and PDF exports with formatting preserved.
- **Stay consistent** — Detect conflicts, track change impact, and review/approve update proposals before documents change.
- **Work securely** — Authentication, project ownership, and cross-user isolation built in.

## Quick start

```powershell
# 1. Copy the example env and set your database password
Copy-Item .env.example .env
# Edit .env and set POSTGRES_PASSWORD

# 2. Start everything with Docker
docker compose up --build -d --wait

# 3. Open the app
# http://localhost:3000
```

No local PostgreSQL, Redis, or Python installation is needed — Docker handles everything.

## Tech stack

FastAPI · Next.js · PostgreSQL 16 · pgvector · Redis · Celery · Tiptap · Docker Compose

---

Built for knowledge work — not a chatbot, not a legal/medical platform, and not a generic file store. DocuMind turns information into structured, maintainable documents you can trust.
