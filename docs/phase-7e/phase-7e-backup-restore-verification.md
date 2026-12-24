# Phase 7E — Backup and Restore Verification

**Date:** 2026-12-24  
**Scope:** PostgreSQL-native backup and isolated restore procedure.

---

## Backup Procedure

### Tool
`scripts/backup_db.py` uses `pg_dump` (PostgreSQL-native) to produce a plain-text SQL backup of the `documind` database.

### Safety rules
- **Never overwrites the active `documind` database.**
- Backups stored under `data/backups/` (gitignored).
- Each backup includes a `.sha256` sidecar for integrity verification.
- Restore always targets a separate temporary database `documind_restore_<8hex>`, never the active DB.

### Usage
```
# Create a verified backup
python scripts/backup_db.py backup

# Restore into an isolated temporary database (never the active DB)
python scripts/backup_db.py restore data/backups/documind_20261224_153000.sql
```

### Requirements
- `pg_dump` and `psql` must be on PATH (available inside the Docker `postgres` container; not on the Windows host).
- PostgreSQL server must be reachable at `POSTGRES_HOST:POSTGRES_PORT` with `POSTGRES_USER`/`POSTGRES_PASSWORD`.

---

## Backup Storage Location

- **Path:** `data/backups/` (relative to project root)
- **Files:** `documind_<YYYYMMDD_HHMMSS>.sql` + `documind_<YYYYMMDD_HHMMSS>.sql.sha256`
- **Git:** `data/backups/` is in `.gitignore` (runtime artifacts not committed)

### Integrity Verification
Every backup writes a SHA-256 sidecar. On restore, the script recomputes the digest and compares it before restoring. A mismatch aborts the restore.

---

## Restore Prerequisites

1. PostgreSQL 16 server running and reachable.
2. `pg_dump`/`psql` client tools installed.
3. `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` set (via `.env` or environment).
4. Sufficient disk space for the restore database copy.
5. The restore database name `documind_restore_<8hex>` must not collide with an existing DB (script drops any leftover with the same name first).

---

## Restore Test (Isolated)

The restore flow:
1. Verify SHA-256 sidecar (if present).
2. `DROP DATABASE IF EXISTS documind_restore_<8hex>` (idempotent cleanup).
3. `CREATE DATABASE documind_restore_<8hex>`.
4. `psql --file <backup.sql> documind_restore_<8hex>`.
5. Verify: count public tables in restored DB.
6. Report restore target; active `documind` DB untouched.

### What is NOT done
- Does not drop or overwrite the active `documind` database.
- Does not delete existing data.
- Does not require `RUN_INTEGRATION_TESTS=1`.
- Does not need Docker Compose (though `pg_dump`/`psql` are most readily available inside the Docker postgres container).

---

## Tests Executed

| Test | Result |
|------|--------|
| `test_sha256_sidecar_generation_and_verification` | PASSED |
| `test_integrity_check_detects_corruption` | PASSED |
| `test_backup_dir_constant` | PASSED |
| `test_restore_uses_isolated_db_name` | PASSED |

**Total: 4 passed, 0 failed, 0 skipped** (`tests/test_backup_restore_logic.py`)

### Live end-to-end backup/restore
**Not executed** in this session because `pg_dump`/`psql` are not on the Windows host PATH. The script must be run inside the Docker postgres container (or a host with PostgreSQL client tools) against running Compose services. This is documented as a remaining manual step.

---

## Notes

- The backup captures schema + data (all tables) via `pg_dump --no-owner --no-privileges --format=plain`.
- Redis data (append-only persistence via `redis_data` volume) is not included in the PostgreSQL backup; Redis is a cache/broker and is repopulated from PostgreSQL on restart.
- Exports stored in `exports_data` volume are separate from the DB backup.
- `beat_data` volume (Celery Beat schedule) is ephemeral scheduling state, not backed up by this procedure.
