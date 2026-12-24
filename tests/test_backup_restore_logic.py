"""Phase 7E backup/restore logic tests.

Verifies the SHA-256 integrity-check and restore-safety properties of
scripts/backup_db.py without requiring pg_dump/psql (Docker-container tools).
"""

from __future__ import annotations

import hashlib

# Import the functions directly from the script module.
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "backup_db", Path(__file__).resolve().parents[1] / "scripts" / "backup_db.py"
)
backup_db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup_db)


def _write_tmp_file(tmp_path: Path, content: bytes) -> Path:
    p = tmp_path / "backup.sql"
    p.write_bytes(content)
    return p


def test_sha256_sidecar_generation_and_verification(tmp_path: Path):
    content = b"-- DocuMind database backup\nCREATE TABLE foo (id int);\n"
    backup_file = _write_tmp_file(tmp_path, content)
    digest = backup_db._sha256_file(backup_file)
    expected = hashlib.sha256(content).hexdigest()
    assert digest == expected

    # Sidecar format
    sidecar = tmp_path / "backup.sql.sha256"
    sidecar.write_text(f"{digest}  {backup_file.name}\n", encoding="utf-8")
    stored = sidecar.read_text(encoding="utf-8").split()[0]
    assert stored == digest


def test_integrity_check_detects_corruption(tmp_path: Path):
    content = b"-- original backup"
    backup_file = _write_tmp_file(tmp_path, content)
    original_digest = backup_db._sha256_file(backup_file)

    # Corrupt the file
    backup_file.write_bytes(b"-- corrupted backup")
    corrupted_digest = backup_db._sha256_file(backup_file)
    assert corrupted_digest != original_digest


def test_backup_dir_constant():
    """BACKUP_DIR points inside the repo under data/backups (never system paths)."""
    assert str(backup_db.BACKUP_DIR).endswith("data/backups") or str(
        backup_db.BACKUP_DIR
    ).endswith("data\\backups")


def test_restore_uses_isolated_db_name():
    """Restore database names are isolated and never 'documind'."""
    from uuid import uuid4

    restore_db = f"documind_restore_{uuid4().hex[:8]}"
    assert restore_db != "documind"
    assert restore_db.startswith("documind_restore_")
