import io
import stat
import zipfile

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.security import validate_archive_path


def _entry_metadata(path: str, source_type: str, size: int, block_count: int) -> dict[str, object]:
    return {
        "path": path,
        "source_type": source_type,
        "size": size,
        "block_count": block_count,
    }


def extract_archive(context: ExtractionContext) -> ExtractionResult:
    from app.ingestion.registry import default_registry

    limits = context.limits
    try:
        archive = zipfile.ZipFile(io.BytesIO(context.data or b""), "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ExtractionError("invalid_file", "The ZIP archive is invalid or corrupted.") from exc

    blocks: list[RawBlock] = []
    warnings: list[str] = []
    entries: list[dict[str, object]] = []
    depth = int(context.metadata.get("archive_depth") or 0)
    try:
        infos = archive.infolist()
        if len(infos) > limits.max_archive_entries:
            raise ExtractionError(
                "too_large",
                f"Archive exceeds the maximum of {limits.max_archive_entries} entries.",
            )
        total_size = 0
        for info in infos:
            mode = info.external_attr >> 16
            if mode and stat.S_ISLNK(mode):
                raise ExtractionError("invalid_file", "Archive contains a symbolic link entry.")
            validate_archive_path(info.filename)
            if not info.is_dir():
                total_size += max(0, info.file_size)
        if total_size > limits.max_archive_uncompressed_bytes:
            raise ExtractionError(
                "too_large",
                "Archive exceeds the configured uncompressed size limit.",
            )
        actual_uncompressed = 0
        for info in infos:
            if info.is_dir():
                continue
            safe_path = validate_archive_path(info.filename)
            if info.file_size > limits.max_upload_bytes:
                warnings.append(
                    f"Skipped archive entry '{safe_path}': exceeds the single-file size limit."
                )
                continue
            try:
                with archive.open(info, "r") as handle:
                    data = handle.read(limits.max_upload_bytes + 1)
            except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                warnings.append(
                    f"Skipped archive entry '{safe_path}': could not be read "
                    f"({type(exc).__name__})."
                )
                continue
            if len(data) > limits.max_upload_bytes:
                warnings.append(
                    f"Skipped archive entry '{safe_path}': exceeds the single-file size limit."
                )
                continue
            actual_uncompressed += len(data)
            if actual_uncompressed > limits.max_archive_uncompressed_bytes:
                raise ExtractionError(
                    "too_large",
                    "Archive exceeds the configured uncompressed size limit.",
                )
            if not data:
                warnings.append(f"Skipped empty archive entry '{safe_path}'.")
                continue
            try:
                detected = default_registry.detect(safe_path, data)
            except ExtractionError as exc:
                warnings.append(f"Skipped archive entry '{safe_path}': {exc.message}")
                entries.append(_entry_metadata(safe_path, "unsupported", len(data), 0))
                continue
            if detected.source_type == "archive" and depth + 1 > limits.max_archive_depth:
                warnings.append(
                    f"Skipped nested archive '{safe_path}': archive depth limit reached."
                )
                entries.append(_entry_metadata(safe_path, "archive", len(data), 0))
                continue
            inner_context = ExtractionContext(
                source_id=context.source_id,
                source_type=detected.source_type,
                filename=safe_path,
                data=data,
                url=None,
                metadata={
                    **detected.metadata,
                    "archive_depth": depth + 1,
                },
                limits=limits,
            )
            try:
                inner_result = default_registry.extract(inner_context)
            except ExtractionError as exc:
                warnings.append(f"Archive entry '{safe_path}' failed: {exc.message}")
                entries.append(_entry_metadata(safe_path, detected.source_type, len(data), 0))
                continue
            except Exception as exc:
                warnings.append(f"Archive entry '{safe_path}' failed ({type(exc).__name__}).")
                entries.append(_entry_metadata(safe_path, detected.source_type, len(data), 0))
                continue
            for warning in inner_result.warnings:
                warnings.append(f"{safe_path}: {warning}")
            for error in inner_result.errors:
                warnings.append(f"{safe_path}: {error['message']}")
            if inner_result.blocks:
                blocks.append(
                    RawBlock(
                        block_type="heading",
                        content=safe_path,
                        heading_path=[safe_path],
                        metadata={
                            "level": 2,
                            "archive_entry": safe_path,
                            "entry_source_type": detected.source_type,
                        },
                        provenance={
                            "format": "archive",
                            "archive_path": safe_path,
                            "archive_filename": safe_path.rsplit("/", 1)[-1],
                        },
                    )
                )
                for inner_block in inner_result.blocks:
                    provenance = dict(inner_block.provenance)
                    provenance["archive_path"] = safe_path
                    provenance["archive_filename"] = safe_path.rsplit("/", 1)[-1]
                    blocks.append(
                        RawBlock(
                            block_type=inner_block.block_type,
                            content=inner_block.content,
                            heading_path=[safe_path, *inner_block.heading_path],
                            metadata={
                                **inner_block.metadata,
                                "archive_path": safe_path,
                            },
                            provenance=provenance,
                        )
                    )
            entries.append(
                _entry_metadata(
                    safe_path,
                    detected.source_type,
                    len(data),
                    len(inner_result.blocks),
                )
            )
    finally:
        archive.close()

    metadata = {
        "format": "archive",
        "entry_count": len(entries),
        "entries": entries,
        "archive_depth": depth,
    }
    result = ExtractionResult(blocks=blocks, metadata=metadata, warnings=warnings)
    if not blocks:
        result.add_error(
            "unsupported_format",
            "No supported project files were found in the archive.",
        )
        return result
    return result.finalize_status()
