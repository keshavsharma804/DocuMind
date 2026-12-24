# DocuMind working rules

- Read existing code and `TRACKER.md` before changing code or configuration.
- Implement only the user-requested phase or change. Preserve working behavior and existing migrations.
- Prefer simple, fast solutions. Reuse existing code; avoid unnecessary dependencies and abstractions.
- Test significant behavior changes and regressions. Report failures and scope limits honestly.
- Update `TRACKER.md` after every coding, UI, prompt, configuration or data change. Include the date/time in IST, user goal, root cause, exact files/changes, exact verification commands/results and limitations.
- Keep temporary scripts, logs, screenshots and test reports outside the project directory.
- Keep secrets in ignored environment files; never print or commit real API keys or database passwords.
- Use Docker PostgreSQL 16/pgvector and Redis with persistent named volumes. Do not require host database installations.
- Use FastAPI/Python for the backend and Next.js/React/TypeScript for the frontend. Keep a modular monolith.
- Gemini and Groq are the intended AI providers; later AI phases must not require unavailable provider keys.
- Git commits, when requested, use `Shailesh Upadhyay <shaileshrsupadhyay@gmail.com>`.

Current project location: `D:\DocuMind`. Previous entries referencing `D:\acme\acemate\DocuMind` describe the original location before relocation.
