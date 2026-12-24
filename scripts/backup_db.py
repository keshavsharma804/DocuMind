"""PostgreSQL backup and isolated restore utility for DocuMind.

Usage:
  python scripts/backup_db.py backup          # Create a verified backup
  python scripts/backup_db.py restore <file>  # Restore into a temporary isolated DB (never the active DB)

Safety rules:
- Never overwrites the active development database.
- Restores always target a separate temporary database named `documind_restore_<timestamp>`.
- Backup files are stored under data/backups/ with SHA-256 sidecars for integrity verification.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.core.config import get_settings

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    settings = get_settings()
    env["PGPASSWORD"] = settings.postgres_password.get_secret_value()
    env["PGHOST"] = settings.postgres_host
    env["PGPORT"] = str(settings.postgres_port)
    env["PGUSER"] = settings.postgres_user
    env["PGDATABASE"] = "documind"
    return env


def _now_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d_%H%M%S")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_backup() -> int:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    stamp = _now_stamp()
    backup_file = BACKUP_DIR / f"documind_{stamp}.sql"
    sidecar = BACKUP_DIR / f"documind_{stamp}.sha256"

    dump_cmd = [
        "pg_dump",
        "--no-owner",
        "--no-privileges",
        "--format=plain",
        "--file",
        str(backup_file),
        "documind",
    ]

    print(f"[backup] Starting backup of database 'documind' -> {backup_file}")
    result = subprocess.run(
        dump_cmd, check=False, env=_env(), capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"[backup] pg_dump failed:\n{result.stderr}", file=sys.stderr)
        return 1

    digest = _sha256_file(backup_file)
    sidecar.write_text(f"{digest}  {backup_file.name}\n", encoding="utf-8")
    print(f"[backup] Backup complete: {backup_file}")
    print(f"[backup] SHA-256: {digest}")
    print(f"[backup] Sidecar written: {sidecar}")
    return 0


def cmd_restore(backup_file: str) -> int:
    """Restore backup into an isolated temporary database.

    The active `documind` database is NEVER touched.
    """
    backup_path = Path(backup_file)
    if not backup_path.is_file():
        print(f"[restore] Backup file not found: {backup_file}", file=sys.stderr)
        return 1

    # Verify SHA-256 sidecar if present
    sidecar = backup_path.with_suffix(".sha256")
    if sidecar.is_file():
        expected = sidecar.read_text(encoding="utf-8").split()[0]
        actual = _sha256_file(backup_path)
        if expected != actual:
            print(
                f"[restore] Integrity check FAILED: expected {expected}, got {actual}",
                file=sys.stderr,
            )
            return 1
        print("[restore] Integrity check passed (SHA-256 verified).")
    else:
        print("[restore] No sidecar found; skipping integrity check.")

    # Create a temporary isolated restore database name
    restore_db = f"documind_restore_{uuid4().hex[:8]}"

    env = _env()

    # Drop any leftover restore DB with same name (idempotent)
    subprocess.run(
        ["psql", "-c", f'DROP DATABASE IF EXISTS "{restore_db}"'],
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )

    # Create the restore database
    print(f"[restore] Creating isolated database '{restore_db}'")
    create_result = subprocess.run(
        ["psql", "-c", f'CREATE DATABASE "{restore_db}"'],
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
    if create_result.returncode != 0:
        print(f"[restore] Failed to create restore database:\n{create_result.stderr}", file=sys.stderr)
        subprocess.run(
            ["psql", "-c", f'DROP DATABASE IF EXISTS "{restore_db}"'],
            check=False,
            env=env,
            capture_output=True,
            text=True,
        )
        return 1

    # Restore into the isolated database
    restore_env = dict(env)
    restore_env["PGDATABASE"] = restore_db
    print(f"[restore] Restoring backup into '{restore_db}'")
    restore_result = subprocess.run(
        ["psql", "--file", str(backup_path), restore_db],
        check=False,
        env=restore_env,
        capture_output=True,
        text=True,
    )
    if restore_result.returncode != 0:
        print(f"[restore] psql restore failed:\n{restore_result.stderr}", file=sys.stderr)
        subprocess.run(
            ["psql", "-c", f'DROP DATABASE IF EXISTS "{restore_db}"'],
            check=False,
            env=env,
            capture_output=True,
            text=True,
        )
        return 1

    # Verify: count tables in the restored database
    verify_result = subprocess.run(
        [
            "psql",
            "-t",
            "-A",
            "-c",
            "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'",
        ],
        check=False,
        env=restore_env,
        capture_output=True,
        text=True,
    )
    table_count = verify_result.stdout.strip()
    print(f"[restore] Restore complete into isolated database '{restore_db}'")
    print(f"[restore] Public tables in restored DB: {table_count}")

    print(
        "[restore] NOTE: The active 'documind' database was NOT modified. "
        f"Restore target: '{restore_db}'. Drop it manually when done."
    )
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/backup_db.py backup | restore <backup_file>")
        return 1

    command = sys.argv[1]
    if command == "backup":
        return cmd_backup()
    elif command == "restore":
        if len(sys.argv) < 3:
            print("Usage: python scripts/backup_db.py restore <backup_file>", file=sys.stderr)
            return 1
        return cmd_restore(sys.argv[2])
    else:
        print(f"Unknown command: {command}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
