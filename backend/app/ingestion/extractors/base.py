from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID

ExtractionStatus = Literal["completed", "partial", "failed"]


@dataclass(slots=True)
class IngestionLimits:
    max_upload_bytes: int = 25 * 1024 * 1024
    max_url_bytes: int = 2 * 1024 * 1024
    max_archive_entries: int = 200
    max_archive_uncompressed_bytes: int = 100 * 1024 * 1024
    max_archive_depth: int = 2
    max_spreadsheet_rows: int = 5000
    max_url_redirects: int = 3
    max_text_chars: int = 2_000_000
    url_timeout_seconds: float = 10.0


@dataclass(slots=True)
class RawBlock:
    block_type: str
    content: str
    heading_path: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ExtractionResult:
    blocks: list[RawBlock] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)
    status: ExtractionStatus = "completed"

    def add_error(self, code: str, message: str) -> None:
        self.errors.append({"code": code, "message": message})
        self.status = "failed"

    def finalize_status(self) -> "ExtractionResult":
        if self.errors:
            self.status = "failed"
        elif self.warnings:
            self.status = "partial"
        else:
            self.status = "completed"
        return self


@dataclass(slots=True)
class ExtractionContext:
    source_id: UUID
    source_type: str
    filename: str | None = None
    data: bytes | None = None
    url: str | None = None
    video_path: Path | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    limits: IngestionLimits = field(default_factory=IngestionLimits)


class Extractor(Protocol):
    def __call__(self, context: ExtractionContext) -> ExtractionResult: ...


class ExtractionError(Exception):
    """Classified, user-safe extraction or validation failure."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
