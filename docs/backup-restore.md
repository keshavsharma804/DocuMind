# DocuMind — Backup and Restore Procedure

**Date:** 2026-12-23 IST  
**Applies to:** PostgreSQL 16 + `pgvector` (`postgres_data`), Redis 7.4 (`redis_data`), export artifacts (`exports_data`), and `.env` configuration.

## 1. What Is Covered vs Not Covered

- **Covered:**
  - All relational & vector data in PostgreSQL (`documind` database, migrations `0001`–`0007`).
  - Exported Markdown/DOCX/PDF files and SHA-256 sidecars in `exports_data` (`/app/data/exports`).
  - Secret/runtime configuration checklist (`.env`).
- **Not covered by DB dump alone:**
  - Ephemeral Redis task queue payloads (PostgreSQL `background_jobs` is the authoritative job record).
  - External API keys (`GEMINI_API_KEY`, `GROQ_API_KEY`) — store securely in your password manager / secrets vault.

## 2. PostgreSQL Backup (Non-Destructive)

```powershell
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d documind -Fc' > documind_backup.dump
```

## 3. PostgreSQL Restore (Isolated Verification First)

Always test restores into an isolated database before touching production:

```powershell
# Copy dump into container and restore to a temporary database
docker compose cp documind_backup.dump postgres:/tmp/documind_backup.dump
docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" documind_restore_test'
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d documind_restore_test --no-owner /tmp/documind_backup.dump'

# Verify migration version and key table counts
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d documind_restore_test -tAc "SELECT version_num FROM alembic_version"'
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d documind_restore_test -tAc "SELECT count(*) FROM projects"'

# Remove temporary test database and dump
docker compose exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" documind_restore_test && rm -f /tmp/documind_backup.dump'
```

## 4. Export Volume Backup

```powershell
docker run --rm -v documind_exports_data:/data:ro -v ${PWD}:/backup alpine tar czf /backup/exports_backup.tar.gz -C /data .
```

## 5. Verification Evidence (2026-12-23 IST)

Tested live against `documind-postgres-1`:
- `pg_dump -Fc` produced a `386K` custom-format archive.
- `pg_restore` into isolated `documind_restore_test` completed with exit code `0`.
- Live `documind` database and Docker volumes were never modified or overwritten; temporary database and dump were deleted immediately afterward.
