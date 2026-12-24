"""Controlled local storage for generated export artifacts with TTL cleanup."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from app.core.config import Settings

_SAFE_KEY_RE = re.compile(r"^[a-f0-9-]{36}_[a-f0-9]{16}\.(md|docx|pdf)$")


def export_storage_root(settings: Settings) -> Path:
    if settings.exports_storage_dir.strip():
        root = Path(settings.exports_storage_dir.strip())
    else:
        root = Path(__file__).resolve().parents[3] / "data" / "exports"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_project_dir(root: Path, project_id: UUID) -> Path:
    proj_dir = (root / str(project_id)).resolve()
    root_resolved = root.resolve()
    if root_resolved not in proj_dir.parents:
        raise ValueError("Invalid project storage path.")
    proj_dir.mkdir(parents=True, exist_ok=True)
    return proj_dir


def save_export_artifact(
    settings: Settings,
    *,
    project_id: UUID,
    document_id: UUID,
    document_version: int,
    fmt: str,
    filename: str,
    media_type: str,
    content: bytes,
) -> dict[str, object]:
    """Persist export bytes + JSON metadata sidecar inside controlled storage."""
    root = export_storage_root(settings)
    proj_dir = _safe_project_dir(root, project_id)
    export_id = uuid4().hex[:16]
    storage_key = f"{document_id}_{export_id}.{fmt}"
    if not _SAFE_KEY_RE.match(storage_key):
        raise ValueError("Invalid export storage key.")

    target = proj_dir / storage_key
    target.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    created_at = datetime.now(UTC)

    meta = {
        "export_id": export_id,
        "project_id": str(project_id),
        "document_id": str(document_id),
        "document_version": document_version,
        "format": fmt,
        "filename": filename,
        "media_type": media_type,
        "size_bytes": len(content),
        "sha256": digest,
        "storage_key": storage_key,
        "created_at": created_at.isoformat(),
    }
    meta_path = proj_dir / f"{export_id}.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def load_export_artifact(
    settings: Settings,
    *,
    project_id: UUID,
    export_id: str,
) -> tuple[dict[str, object], bytes] | None:
    if not re.match(r"^[a-f0-9]{16}$", export_id):
        return None
    root = export_storage_root(settings)
    proj_dir = _safe_project_dir(root, project_id)
    meta_path = proj_dir / f"{export_id}.meta.json"
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if str(meta.get("project_id")) != str(project_id):
        return None
    storage_key = str(meta.get("storage_key", ""))
    if not _SAFE_KEY_RE.match(storage_key):
        return None
    file_path = proj_dir / storage_key
    if not file_path.is_file():
        return None
    return meta, file_path.read_bytes()


def cleanup_expired_exports(settings: Settings) -> int:
    """Remove persisted export files and sidecars older than ``exports_ttl_hours``."""
    root = export_storage_root(settings)
    cutoff = datetime.now(UTC) - timedelta(hours=settings.exports_ttl_hours)
    removed = 0
    for meta_path in root.rglob("*.meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            created = datetime.fromisoformat(str(meta.get("created_at", "")))
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if created < cutoff:
                storage_key = str(meta.get("storage_key", ""))
                if _SAFE_KEY_RE.match(storage_key):
                    artifact = meta_path.parent / storage_key
                    if artifact.is_file():
                        artifact.unlink()
                meta_path.unlink()
                removed += 1
        except (OSError, ValueError, TypeError):
            continue
    return removed
