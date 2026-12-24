import io
import json
import re
import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

import yaml

from app.ingestion.extractors.archive import extract_archive
from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
)
from app.ingestion.extractors.docx import extract_docx
from app.ingestion.extractors.image import extract_image
from app.ingestion.extractors.pdf import extract_pdf
from app.ingestion.extractors.pptx import extract_pptx
from app.ingestion.extractors.spreadsheet import extract_csv, extract_xlsx
from app.ingestion.extractors.technical_files import (
    DOCKERFILE_INSTRUCTIONS,
    dockerfile_logical_lines,
    extract_docker_compose,
    extract_dockerfile,
    extract_json,
    extract_openapi,
    extract_sql,
    extract_yaml,
)
from app.ingestion.extractors.text import extract_markdown, extract_txt
from app.ingestion.extractors.transcript import extract_transcript, extract_youtube
from app.ingestion.extractors.utils import decode_text
from app.ingestion.extractors.webpage import extract_webpage
from app.ingestion.security import validate_archive_path

Extractor = Callable[[ExtractionContext], ExtractionResult]

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_COMPOSE_RE = re.compile(r"^(?:docker-)?compose(?:[._-][a-z0-9.-]+)?\.ya?ml$", re.I)
_MAX_ZIP_ENTRIES = 5000
_MAX_ZIP_UNCOMPRESSED = 100 * 1024 * 1024


@dataclass(slots=True)
class Detection:
    source_type: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _base_name(filename: str | None) -> str:
    return PurePosixPath((filename or "").replace("\\", "/")).name


def _looks_pdf(data: bytes) -> bool:
    return data[:1024].lstrip().startswith(_PDF_MAGIC)


def _looks_zip(data: bytes) -> bool:
    return data.startswith(_ZIP_MAGICS)


def _is_compose_name(name: str) -> bool:
    return bool(_COMPOSE_RE.fullmatch(name))


def _is_dockerfile_name(name: str) -> bool:
    lower = name.lower()
    return (
        lower == "dockerfile"
        or lower.startswith("dockerfile.")
        or lower.endswith(".dockerfile")
        or lower == "containerfile"
    )


def _decode_text_checked(data: bytes, label: str) -> str:
    if (
        _looks_pdf(data)
        or _looks_zip(data)
        or data.startswith(_PNG_MAGIC)
        or data.startswith(_JPEG_MAGIC)
    ):
        raise ExtractionError(
            "invalid_file",
            f"The file content does not match the {label} extension.",
        )
    return decode_text(data)


def _inspect_zip(data: bytes, *, label: str) -> set[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                raise ExtractionError("too_large", "The ZIP container has too many entries.")
            total = sum(max(0, info.file_size) for info in infos)
            if total > _MAX_ZIP_UNCOMPRESSED:
                raise ExtractionError(
                    "too_large",
                    "The ZIP container exceeds the configured uncompressed size limit.",
                )
            names: set[str] = set()
            for info in infos:
                mode = info.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise ExtractionError("invalid_file", "Archive contains a symbolic link entry.")
                names.add(validate_archive_path(info.filename))
            return names
    except ExtractionError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise ExtractionError(
            "invalid_file", f"The file content is not a valid {label} container."
        ) from exc


def _detect_office(
    data: bytes, name: str, *, extension: str, expected_root: str, required: set[str]
) -> Detection:
    if not _looks_zip(data):
        raise ExtractionError(
            "invalid_file", f"The file content does not match the {extension} extension."
        )
    names = _inspect_zip(data, label=extension)
    if expected_root not in names or not required.issubset(names):
        raise ExtractionError(
            "invalid_file", f"The file content does not match the {extension} extension."
        )
    return Detection(name, {"format": name})


def _yaml_parsed_or_none(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return None


def _looks_like_openapi(parsed: Any) -> bool:
    return isinstance(parsed, dict) and ("openapi" in parsed or "swagger" in parsed)


def detect_source(filename: str | None, data: bytes) -> Detection:
    if not data:
        raise ExtractionError("invalid_file", "The uploaded file is empty.")
    name = _base_name(filename)
    if not name:
        raise ExtractionError("invalid_file", "Provide a file with a filename.")
    lower = name.lower()
    extension = PurePosixPath(lower).suffix

    if _is_dockerfile_name(name):
        text = _decode_text_checked(data, name)
        if not text.strip():
            raise ExtractionError("invalid_file", "The Dockerfile is empty.")
        instructions = set()
        for line in dockerfile_logical_lines(text):
            match = re.match(r"^\s*([A-Za-z]+)\b", line)
            if match:
                instruction = match.group(1).upper()
                if instruction in DOCKERFILE_INSTRUCTIONS:
                    instructions.add(instruction)
        if not instructions:
            raise ExtractionError(
                "invalid_file", "The file does not contain Dockerfile instructions."
            )
        return Detection("dockerfile", {"format": "dockerfile"})

    if _is_compose_name(name):
        text = _decode_text_checked(data, "YAML")
        parsed = _yaml_parsed_or_none(text)
        if _looks_like_openapi(parsed):
            return Detection("openapi", {"format": "openapi-yaml"})
        return Detection("docker_compose", {"format": "docker_compose"})

    if extension == ".pdf":
        if not _looks_pdf(data):
            raise ExtractionError(
                "invalid_file", "The file content does not match the .pdf extension."
            )
        return Detection("pdf", {"format": "pdf"})

    if extension == ".docx":
        return _detect_office(
            data,
            "docx",
            extension=".docx",
            expected_root="word/document.xml",
            required={"[Content_Types].xml"},
        )

    if extension == ".pptx":
        return _detect_office(
            data,
            "pptx",
            extension=".pptx",
            expected_root="ppt/presentation.xml",
            required={"[Content_Types].xml"},
        )

    if extension == ".xlsx":
        return _detect_office(
            data,
            "xlsx",
            extension=".xlsx",
            expected_root="xl/workbook.xml",
            required={"[Content_Types].xml"},
        )

    if extension == ".zip":
        if not _looks_zip(data):
            raise ExtractionError(
                "invalid_file", "The file content does not match the .zip extension."
            )
        _inspect_zip(data, label="ZIP")
        return Detection("archive", {"format": "zip"})

    if extension == ".png":
        if not data.startswith(_PNG_MAGIC):
            raise ExtractionError(
                "invalid_file", "The file content does not match the .png extension."
            )
        return Detection("image", {"format": "png", "declared_extension": ".png"})

    if extension in {".jpg", ".jpeg"}:
        if not data.startswith(_JPEG_MAGIC):
            raise ExtractionError(
                "invalid_file",
                f"The file content does not match the {extension} extension.",
            )
        return Detection("image", {"format": "jpeg", "declared_extension": extension})

    if extension == ".json":
        text = _decode_text_checked(data, ".json")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return Detection("json", {"format": "json"})
        if _looks_like_openapi(parsed):
            return Detection("openapi", {"format": "openapi-json"})
        return Detection("json", {"format": "json"})

    if extension in {".yaml", ".yml"}:
        text = _decode_text_checked(data, extension)
        parsed = _yaml_parsed_or_none(text)
        if _looks_like_openapi(parsed):
            return Detection("openapi", {"format": "openapi-yaml"})
        return Detection("yaml", {"format": "yaml"})

    if extension == ".md" or extension == ".markdown":
        _decode_text_checked(data, extension)
        return Detection("markdown", {"format": "markdown"})

    if extension == ".txt":
        _decode_text_checked(data, ".txt")
        return Detection("txt", {"format": "txt"})

    if extension == ".csv":
        _decode_text_checked(data, ".csv")
        return Detection("csv", {"format": "csv"})

    if extension == ".srt":
        _decode_text_checked(data, ".srt")
        return Detection("srt", {"format": "srt"})

    if extension == ".vtt":
        _decode_text_checked(data, ".vtt")
        return Detection("vtt", {"format": "vtt"})

    if extension == ".sql":
        _decode_text_checked(data, ".sql")
        return Detection("sql", {"format": "sql"})

    raise ExtractionError(
        "unsupported_format",
        f"Unsupported file type: {extension or 'no extension'}.",
    )


class ExtractorRegistry:
    def __init__(self) -> None:
        self._extractors: dict[str, Extractor] = {}

    def register(self, source_type: str, extractor: Extractor) -> None:
        self._extractors[source_type] = extractor

    def registered_types(self) -> tuple[str, ...]:
        return tuple(sorted(self._extractors))

    def detect(self, filename: str | None, data: bytes) -> Detection:
        return detect_source(filename, data)

    def extract(self, context: ExtractionContext) -> ExtractionResult:
        extractor = self._extractors.get(context.source_type)
        if extractor is None:
            raise ExtractionError(
                "unsupported_format",
                f"Unsupported source type: {context.source_type}.",
            )
        return extractor(context).finalize_status()


def build_default_registry() -> ExtractorRegistry:
    registry = ExtractorRegistry()
    registry.register("pdf", extract_pdf)
    registry.register("docx", extract_docx)
    registry.register("pptx", extract_pptx)
    registry.register("txt", extract_txt)
    registry.register("markdown", extract_markdown)
    registry.register("csv", extract_csv)
    registry.register("xlsx", extract_xlsx)
    registry.register("srt", extract_transcript)
    registry.register("vtt", extract_transcript)
    registry.register("transcript", extract_transcript)
    registry.register("image", extract_image)
    registry.register("archive", extract_archive)
    registry.register("openapi", extract_openapi)
    registry.register("sql", extract_sql)
    registry.register("json", extract_json)
    registry.register("yaml", extract_yaml)
    registry.register("dockerfile", extract_dockerfile)
    registry.register("docker_compose", extract_docker_compose)
    registry.register("webpage", extract_webpage)
    registry.register("youtube", extract_youtube)
    return registry


default_registry = build_default_registry()
