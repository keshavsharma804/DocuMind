import json
import re
from typing import Any

import yaml

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import decode_text, markdown_table

DOCKERFILE_INSTRUCTIONS = {
    "ADD",
    "ARG",
    "CMD",
    "COPY",
    "ENTRYPOINT",
    "ENV",
    "EXPOSE",
    "FROM",
    "HEALTHCHECK",
    "LABEL",
    "MAINTAINER",
    "ONBUILD",
    "RUN",
    "SHELL",
    "STOPSIGNAL",
    "USER",
    "VOLUME",
    "WORKDIR",
}
_DOCKERFILE_INSTRUCTION_RE = re.compile(r"^\s*([A-Za-z]+)\b")


def dockerfile_logical_lines(text: str) -> list[str]:
    logical: list[str] = []
    buffer = ""
    for raw_line in text.splitlines():
        stripped = raw_line.rstrip()
        if not buffer and (not stripped.strip() or stripped.lstrip().startswith("#")):
            continue
        if stripped.endswith("\\"):
            buffer += stripped[:-1] + " "
            continue
        candidate = (buffer + stripped).strip()
        buffer = ""
        if candidate and not candidate.startswith("#"):
            logical.append(candidate)
    if buffer.strip():
        logical.append(buffer.strip())
    return logical


_SQL_TABLE_RE = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+([A-Za-z_][\w.$]*)", re.IGNORECASE)
_HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")


def _line_end(text: str) -> int:
    return len(text.split("\n"))


def extract_sql(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"").strip()
    if not text:
        raise ExtractionError("malformed_content", "The SQL file is empty.")
    statements = [part for part in text.split(";") if part.strip()]
    tables = sorted({match.group(1) for match in _SQL_TABLE_RE.finditer(text)})
    return ExtractionResult(
        blocks=[
            RawBlock(
                block_type="code",
                content=text,
                metadata={"language": "sql", "statement_count": len(statements)},
                provenance={
                    "format": "sql",
                    "line_start": 1,
                    "line_end": _line_end(text),
                },
            )
        ],
        metadata={"format": "sql", "statement_count": len(statements), "tables": tables},
    )


def extract_dockerfile(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"").strip()
    if not text:
        raise ExtractionError("malformed_content", "The Dockerfile is empty.")
    logical_lines = dockerfile_logical_lines(text)
    instructions: list[str] = []
    stages: list[str] = []
    for line in logical_lines:
        match = _DOCKERFILE_INSTRUCTION_RE.match(line)
        if not match:
            continue
        instruction = match.group(1).upper()
        if instruction in DOCKERFILE_INSTRUCTIONS:
            instructions.append(instruction)
            if instruction == "FROM":
                stages.append(line.strip())
    if not instructions:
        raise ExtractionError("malformed_content", "No Dockerfile instructions were found.")
    return ExtractionResult(
        blocks=[
            RawBlock(
                block_type="code",
                content=text,
                metadata={"language": "dockerfile", "instruction_count": len(instructions)},
                provenance={
                    "format": "dockerfile",
                    "filename": context.filename,
                    "line_start": 1,
                    "line_end": _line_end(text),
                },
            )
        ],
        metadata={
            "format": "dockerfile",
            "instruction_count": len(instructions),
            "stage_count": len(stages),
        },
    )


def _json_or_yaml_code(
    context: ExtractionContext, fmt: str, text: str, parsed: Any
) -> ExtractionResult:
    keys: list[str] = []
    if isinstance(parsed, dict):
        keys = sorted(str(key) for key in parsed.keys())[:100]
    content = text.strip()
    if fmt == "json":
        try:
            content = json.dumps(parsed, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            content = text.strip()
    metadata: dict[str, Any] = {
        "format": fmt,
        "top_level_type": type(parsed).__name__,
        "line_count": _line_end(text),
    }
    if keys:
        metadata["keys"] = keys
    return ExtractionResult(
        blocks=[
            RawBlock(
                block_type="code",
                content=content,
                metadata={"language": fmt},
                provenance={
                    "format": fmt,
                    "line_start": 1,
                    "line_end": _line_end(text),
                },
            )
        ],
        metadata=metadata,
    )


def extract_json(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ExtractionError("malformed_content", "The JSON file could not be parsed.") from exc
    return _json_or_yaml_code(context, "json", text, parsed)


def _parse_yaml_or_raise(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ExtractionError("malformed_content", "The YAML file could not be parsed.") from exc


def extract_yaml(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    parsed = _parse_yaml_or_raise(text)
    if parsed is None and not text.strip():
        raise ExtractionError("malformed_content", "The YAML file is empty.")
    return _json_or_yaml_code(context, "yaml", text, parsed)


def extract_docker_compose(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    parsed = _parse_yaml_or_raise(text)
    if not isinstance(parsed, dict):
        raise ExtractionError("malformed_content", "Docker Compose input is not a YAML mapping.")
    services = parsed.get("services")
    service_names: list[str] = []
    images: dict[str, str] = {}
    rows: list[list[str]] = []
    if isinstance(services, dict):
        for name in sorted(services.keys(), key=str):
            service_names.append(str(name))
            definition = services.get(name)
            image = ""
            ports: list[str] = []
            if isinstance(definition, dict):
                image = str(definition.get("image") or "")
                raw_ports = definition.get("ports")
                if isinstance(raw_ports, list):
                    ports = [str(port) for port in raw_ports]
            images[str(name)] = image
            rows.append([str(name), image, ", ".join(ports)])
    if not service_names:
        result = _json_or_yaml_code(context, "docker_compose", text, parsed)
        result.warnings.append("No Compose services were found in the YAML mapping.")
        return result.finalize_status()
    blocks = [
        RawBlock(
            block_type="code",
            content=text.strip(),
            metadata={"language": "yaml"},
            provenance={
                "format": "docker_compose",
                "filename": context.filename,
                "line_start": 1,
                "line_end": _line_end(text),
            },
        ),
        RawBlock(
            block_type="table",
            content=markdown_table(["service", "image", "ports"], rows),
            heading_path=["Services"],
            metadata={
                "headers": ["service", "image", "ports"],
                "rows": rows,
                "service_count": len(rows),
            },
            provenance={
                "format": "docker_compose",
                "section": "services",
                "filename": context.filename,
            },
        ),
    ]
    return ExtractionResult(
        blocks=blocks,
        metadata={
            "format": "docker_compose",
            "services": service_names,
            "service_count": len(service_names),
            "images": images,
        },
    )


def extract_openapi_from_data(
    context: ExtractionContext, fmt: str, text: str, spec: Any
) -> ExtractionResult:
    if not isinstance(spec, dict):
        raise ExtractionError("malformed_content", "The OpenAPI document must be an object.")
    info = spec.get("info") if isinstance(spec.get("info"), dict) else {}
    title = str(info.get("title") or "Untitled API")
    version = str(info.get("version") or "")
    openapi_version = str(spec.get("openapi") or spec.get("swagger") or "")
    description = str(info.get("description") or "").strip()
    blocks: list[RawBlock] = [
        RawBlock(
            block_type="heading",
            content=title,
            heading_path=[title],
            metadata={"level": 1, "kind": "api_title", "version": version},
            provenance={"format": fmt, "spec_path": "info.title"},
        )
    ]
    if description:
        blocks.append(
            RawBlock(
                block_type="paragraph",
                content=description,
                heading_path=[title],
                provenance={"format": fmt, "spec_path": "info.description"},
            )
        )
    servers = spec.get("servers")
    if isinstance(servers, list) and servers:
        lines: list[str] = []
        for server in servers:
            if isinstance(server, dict):
                url = str(server.get("url") or "")
                desc = str(server.get("description") or "")
                if url:
                    lines.append(f"{url} - {desc}" if desc else url)
        if lines:
            blocks.append(
                RawBlock(
                    block_type="list",
                    content="\n".join(f"- {line}" for line in lines),
                    heading_path=[title, "Servers"],
                    provenance={"format": fmt, "spec_path": "servers"},
                )
            )
    paths = spec.get("paths") if isinstance(spec.get("paths"), dict) else {}
    operation_count = 0
    for path in sorted(paths.keys(), key=str):
        path_item = paths.get(path)
        if not isinstance(path_item, dict):
            continue
        for method in _HTTP_METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            operation_count += 1
            summary = str(operation.get("summary") or "").strip()
            op_description = str(operation.get("description") or "").strip()
            operation_id = operation.get("operationId")
            tags = operation.get("tags")
            method_upper = method.upper()
            operation_path = f"{method_upper} {path}"
            heading_path = [title, operation_path]
            spec_path = f"paths.{path}.{method}"
            blocks.append(
                RawBlock(
                    block_type="heading",
                    content=operation_path,
                    heading_path=heading_path,
                    metadata={
                        "level": 2,
                        "method": method_upper,
                        "path": str(path),
                        "operation_id": str(operation_id) if operation_id else None,
                        "tags": list(tags) if isinstance(tags, list) else [],
                        "summary": summary or None,
                    },
                    provenance={"format": fmt, "spec_path": spec_path},
                )
            )
            details = "\n\n".join(part for part in (summary, op_description) if part)
            if details:
                blocks.append(
                    RawBlock(
                        block_type="paragraph",
                        content=details,
                        heading_path=heading_path,
                        metadata={
                            "operation_id": str(operation_id) if operation_id else None,
                            "tags": list(tags) if isinstance(tags, list) else [],
                        },
                        provenance={"format": fmt, "spec_path": spec_path},
                    )
                )
    return ExtractionResult(
        blocks=blocks,
        metadata={
            "format": fmt,
            "openapi_version": openapi_version,
            "title": title,
            "version": version,
            "path_count": len(paths),
            "operation_count": operation_count,
        },
    )


def extract_openapi(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ExtractionError(
                "malformed_content", "The OpenAPI JSON could not be parsed."
            ) from exc
        fmt = "openapi-json"
    else:
        parsed = _parse_yaml_or_raise(text)
        fmt = "openapi-yaml"
    if not isinstance(parsed, dict) or not ("openapi" in parsed or "swagger" in parsed):
        raise ExtractionError(
            "malformed_content", "The document is not a valid OpenAPI specification."
        )
    return extract_openapi_from_data(context, fmt, text, parsed)
