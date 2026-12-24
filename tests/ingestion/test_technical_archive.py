import io
import stat
import zipfile
from uuid import uuid4

import pytest
from app.ingestion.extractors.archive import extract_archive
from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    IngestionLimits,
)
from app.ingestion.extractors.technical_files import (
    dockerfile_logical_lines,
    extract_json,
    extract_openapi,
)
from app.ingestion.registry import default_registry


def _zip_with_entries(entries, *, symlinks=()):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in entries.items():
            archive.writestr(path, data)
        for path in symlinks:
            info = zipfile.ZipInfo(path)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "target")
    return buffer.getvalue()


def test_sql_extracts_code_and_tables(make_context, sample_files):
    result = default_registry.extract(
        make_context("sql", sample_files.sql, filename="schema.sql")
    )
    assert result.status == "completed"
    block = result.blocks[0]
    assert block.block_type == "code"
    assert block.metadata == {"language": "sql", "statement_count": 2}
    assert block.provenance["format"] == "sql"
    assert block.provenance["line_end"] == 2
    assert result.metadata["tables"] == ["users"]


def test_openapi_json_detection_and_operation_blocks(make_context, sample_files):
    detection = default_registry.detect("openapi.json", sample_files.openapi_json)
    assert detection.source_type == "openapi"
    result = default_registry.extract(
        make_context(
            "openapi",
            sample_files.openapi_json,
            filename="openapi.json",
            metadata=detection.metadata,
        )
    )
    assert result.status == "completed"
    assert result.metadata["operation_count"] == 2
    assert result.metadata["openapi_version"] == "3.1.0"
    assert result.metadata["title"] == "Pet API"
    blocks = result.blocks
    assert blocks[0].content == "Pet API"
    assert blocks[0].provenance == {"format": "openapi-json", "spec_path": "info.title"}
    assert blocks[1].block_type == "paragraph"
    assert blocks[1].content == "Manage pets."
    assert blocks[2].block_type == "list"
    assert "https://api.example.com - Production" in blocks[2].content
    operation_headings = [
        block
        for block in blocks
        if block.block_type == "heading" and block.metadata.get("method")
    ]
    assert [block.content for block in operation_headings] == [
        "GET /pets",
        "DELETE /pets/{id}",
    ]
    delete_heading = operation_headings[1]
    assert delete_heading.metadata["operation_id"] == "deletePet"
    assert delete_heading.heading_path == ["Pet API", "DELETE /pets/{id}"]
    assert delete_heading.provenance["spec_path"] == "paths./pets/{id}.delete"


def test_openapi_yaml_detection(make_context, sample_files):
    detection = default_registry.detect("orders.yaml", sample_files.openapi_yaml)
    assert detection.source_type == "openapi"
    assert detection.metadata == {"format": "openapi-yaml"}
    result = default_registry.extract(
        make_context("openapi", sample_files.openapi_yaml, filename="orders.yaml")
    )
    assert result.metadata["format"] == "openapi-yaml"
    assert result.metadata["title"] == "Orders API"
    assert result.metadata["operation_count"] == 1
    assert any(block.content == "POST /orders" for block in result.blocks)


def test_json_yaml_detection_and_extraction(make_context, sample_files):
    json_detection = default_registry.detect("data.json", sample_files.json)
    assert json_detection.source_type == "json"
    json_result = default_registry.extract(
        make_context("json", sample_files.json, filename="data.json")
    )
    assert json_result.metadata["format"] == "json"
    assert json_result.metadata["keys"] == ["active", "features", "name"]
    assert json_result.blocks[0].metadata == {"language": "json"}

    yaml_detection = default_registry.detect("config.yml", sample_files.yaml)
    assert yaml_detection.source_type == "yaml"
    yaml_result = default_registry.extract(
        make_context("yaml", sample_files.yaml, filename="config.yml")
    )
    assert yaml_result.metadata["keys"] == ["features", "replicas", "service"]
    assert yaml_result.blocks[0].content == sample_files.yaml.decode().strip()


def test_malformed_json_and_yaml_are_rejected(make_context):
    with pytest.raises(ExtractionError) as json_exc:
        extract_json(make_context("json", b'{"broken": }', filename="bad.json"))
    assert json_exc.value.code == "malformed_content"
    with pytest.raises(ExtractionError) as yaml_exc:
        default_registry.extract(
            make_context("yaml", b"key: [unclosed", filename="bad.yaml")
        )
    assert yaml_exc.value.code == "malformed_content"
    with pytest.raises(ExtractionError) as openapi_exc:
        extract_openapi(
            make_context(
                "openapi",
                b'{"name": "not an api"}',
                filename="openapi.json",
            )
        )
    assert openapi_exc.value.code == "malformed_content"


def test_dockerfile_detection_and_logical_instruction_count(make_context, sample_files):
    text = sample_files.dockerfile.decode()
    logical = dockerfile_logical_lines(text)
    assert any("RUN pip install" in line and "useradd app" in line for line in logical)
    assert len(logical) == 7
    detection = default_registry.detect("Dockerfile", sample_files.dockerfile)
    assert detection.source_type == "dockerfile"
    result = default_registry.extract(
        make_context("dockerfile", sample_files.dockerfile, filename="Dockerfile")
    )
    assert result.status == "completed"
    assert result.metadata["instruction_count"] == 7
    assert result.metadata["stage_count"] == 2
    assert result.blocks[0].block_type == "code"
    assert result.blocks[0].provenance["filename"] == "Dockerfile"
    assert result.blocks[0].provenance["line_end"] == 9


def test_docker_compose_detection_and_service_table(make_context, sample_files):
    detection = default_registry.detect("docker-compose.yml", sample_files.compose)
    assert detection.source_type == "docker_compose"
    result = default_registry.extract(
        make_context(
            "docker_compose",
            sample_files.compose,
            filename="docker-compose.yml",
        )
    )
    assert result.status == "completed"
    assert result.metadata["services"] == ["api", "db"]
    assert result.metadata["images"] == {
        "api": "documind/backend:latest",
        "db": "postgres:16",
    }
    assert len(result.blocks) == 2
    assert result.blocks[0].block_type == "code"
    table = result.blocks[1]
    assert table.block_type == "table"
    assert table.heading_path == ["Services"]
    assert table.metadata["rows"] == [
        ["api", "documind/backend:latest", "8000:8000"],
        ["db", "postgres:16", "5432:5432"],
    ]
    assert result.blocks[0].provenance["filename"] == "docker-compose.yml"


def test_zip_extracts_nested_entries_with_archive_provenance(
    make_context, sample_files
):
    data = _zip_with_entries(
        {
            "docs/": b"",
            "docs/README.md": sample_files.markdown,
            "data/people.csv": sample_files.csv,
            "schema.sql": sample_files.sql,
        }
    )
    detection = default_registry.detect("project.zip", data)
    assert detection.source_type == "archive"
    result = default_registry.extract(
        make_context("archive", data, filename="project.zip")
    )
    assert result.status == "completed"
    assert result.metadata["entry_count"] == 3
    entry_paths = [entry["path"] for entry in result.metadata["entries"]]
    assert entry_paths == ["docs/README.md", "data/people.csv", "schema.sql"]
    heading_paths = [
        block.heading_path
        for block in result.blocks
        if block.content == "docs/README.md"
    ]
    assert heading_paths == [["docs/README.md"]]
    markdown_heading = next(
        block
        for block in result.blocks
        if block.block_type == "heading" and block.content == "Architecture Guide"
    )
    assert markdown_heading.heading_path == ["docs/README.md", "Architecture Guide"]
    assert markdown_heading.provenance["archive_path"] == "docs/README.md"
    assert markdown_heading.provenance["archive_filename"] == "README.md"
    assert markdown_heading.provenance["format"] == "markdown"
    assert markdown_heading.metadata["archive_path"] == "docs/README.md"


def test_zip_skips_unsupported_entries_with_warnings(make_context, sample_files):
    data = _zip_with_entries(
        {
            "notes.txt": sample_files.text,
            "tool.exe": b"MZ\x90\x00",
        }
    )
    result = default_registry.extract(
        make_context("archive", data, filename="mixed.zip")
    )
    assert result.status == "partial"
    assert any("tool.exe" in warning for warning in result.warnings)
    assert result.metadata["entries"][1]["source_type"] == "unsupported"


def test_zip_rejects_traversal_absolute_duplicate_and_symlink_entries(
    make_context, sample_files
):
    for name in (
        "../evil.txt",
        "folder/../../evil.txt",
        "/absolute.txt",
        "C:\\windows\\evil.txt",
        "a/./b.txt",
    ):
        data = _zip_with_entries({name: sample_files.text})
        with pytest.raises(ExtractionError) as exc_info:
            default_registry.detect("bad.zip", data)
        assert exc_info.value.code == "invalid_file", name

    symlink_zip = _zip_with_entries(
        {"safe.txt": sample_files.text}, symlinks=("link.txt",)
    )
    with pytest.raises(ExtractionError) as exc_info:
        default_registry.detect("symlink.zip", symlink_zip)
    assert exc_info.value.code == "invalid_file"


def test_zip_enforces_entry_size_and_depth_limits(make_context, sample_files):
    many = _zip_with_entries(
        {f"file-{index}.txt": sample_files.text for index in range(4)}
    )
    with pytest.raises(ExtractionError) as exc_info:
        extract_archive(
            make_context(
                "archive",
                many,
                filename="many.zip",
                limits=IngestionLimits(max_archive_entries=2),
            )
        )
    assert exc_info.value.code == "too_large"

    with pytest.raises(ExtractionError) as exc_info:
        extract_archive(
            make_context(
                "archive",
                many,
                filename="many.zip",
                limits=IngestionLimits(max_archive_uncompressed_bytes=10),
            )
        )
    assert exc_info.value.code == "too_large"

    large = _zip_with_entries({"large.txt": b"x" * 20})
    result = extract_archive(
        make_context(
            "archive",
            large,
            filename="large.zip",
            limits=IngestionLimits(max_upload_bytes=10),
        )
    )
    assert result.errors[0]["code"] == "unsupported_format"
    assert any(
        "exceeds the single-file size limit" in warning for warning in result.warnings
    )

    nested = _zip_with_entries(
        {
            "top.txt": sample_files.text,
            "inner.zip": _zip_with_entries({"inner.txt": sample_files.text}),
        }
    )
    limited_depth = extract_archive(
        make_context(
            "archive",
            nested,
            filename="nested.zip",
            limits=IngestionLimits(max_archive_depth=0),
        )
    )
    assert limited_depth.status == "partial"
    assert any("archive depth limit" in warning for warning in limited_depth.warnings)


def test_zip_failure_when_no_supported_files(make_context):
    data = _zip_with_entries({"only.exe": b"MZ\x90\x00"})
    result = extract_archive(make_context("archive", data, filename="empty.zip"))
    assert result.errors[0]["code"] == "unsupported_format"


def test_registry_rejects_unsupported_wrong_magic_and_malformed_containers():
    with pytest.raises(ExtractionError) as unsupported:
        default_registry.detect("malware.exe", b"MZ\x90\x00")
    assert unsupported.value.code == "unsupported_format"

    wrong_magic_cases = [
        ("fake.pdf", b"plain text"),
        ("fake.png", b"plain text"),
        ("fake.jpg", b"plain text"),
        ("fake.docx", b"plain text"),
        ("fake.zip", b"plain text"),
        ("fake.docx", _zip_with_entries({"[Content_Types].xml": b"<Types/>"})),
    ]
    for filename, data in wrong_magic_cases:
        with pytest.raises(ExtractionError) as exc_info:
            default_registry.detect(filename, data)
        assert exc_info.value.code == "invalid_file", filename

    with pytest.raises(ExtractionError) as empty:
        default_registry.detect("empty.txt", b"")
    assert empty.value.code == "invalid_file"


def test_registry_handles_non_zip_office_container_safely():
    data = _zip_with_entries(
        {"[Content_Types].xml": b"<Types/>", "ppt/presentation.xml": b"<p/>"}
    )
    detection = default_registry.detect("deck.pptx", data)
    assert detection.source_type == "pptx"


def test_context_uses_distinct_source_ids_and_archive_depth_passthrough(make_context):
    ctx = make_context(
        "archive", _zip_with_entries({"a.txt": b"hello"}), filename="a.zip"
    )
    assert isinstance(ctx.source_id, type(uuid4()))
    assert ExtractionContext(source_id=ctx.source_id, source_type="txt").metadata == {}
