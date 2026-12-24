import io
import socket
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from app.ingestion import ocr, security
from app.ingestion.extractors.base import ExtractionError, RawBlock
from app.ingestion.normalizer import normalize_blocks, stable_block_id
from app.ingestion.security import (
    fetch_public_url,
    parse_youtube_url,
    resolve_public_url,
    sanitize_display_name,
    sanitize_filename,
    spool_upload,
    validate_archive_path,
    validate_public_url,
)

_REAL_HTTPX_CLIENT = httpx.Client
from fastapi import UploadFile


def test_stable_block_id_is_deterministic_and_content_sensitive():
    source = uuid4()
    first = stable_block_id(source, 0, "paragraph", "Hello")
    assert first == stable_block_id(source, 0, "paragraph", "Hello")
    assert first != stable_block_id(source, 0, "paragraph", "Hello!")
    assert first != stable_block_id(source, 1, "paragraph", "Hello")
    assert first != stable_block_id(source, 0, "heading", "Hello")
    assert first != stable_block_id(uuid4(), 0, "paragraph", "Hello")


def test_normalize_blocks_strips_normalizes_and_assigns_order():
    source = uuid4()
    raw = [
        RawBlock(
            block_type=" Heading ", content="  Title\r\n", heading_path=[" Title "]
        ),
        RawBlock(block_type="paragraph", content=" \r\n  "),
        RawBlock(block_type="", content="Body\r\nline", provenance={"page": 1}),
    ]
    blocks = normalize_blocks(source, raw)
    assert [block.order_index for block in blocks] == [0, 1]
    assert blocks[0].block_type == "heading"
    assert blocks[0].content == "Title"
    assert blocks[0].heading_path == ["Title"]
    assert blocks[1].block_type == "paragraph"
    assert blocks[1].content == "Body\nline"
    assert blocks[1].provenance == {"page": 1}
    assert all(block.source_id == source for block in blocks)
    assert blocks[0].block_id == stable_block_id(source, 0, "heading", "Title")


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/page",
        "http://example.com:80/path?q=1",
        "https://example.com:443/secure",
        "https://93.184.216.34/resource",
        "http://example.com",
    ],
)
def test_validate_public_url_accepts_public_web_urls(url):
    cleaned, hostname, port = validate_public_url(url)
    assert cleaned == url
    assert hostname
    assert port in {80, 443}


@pytest.mark.parametrize(
    "url, code",
    [
        ("", "invalid_url"),
        ("ftp://example.com/file", "invalid_url"),
        ("javascript:alert(1)", "invalid_url"),
        ("https://user:pass@example.com/", "blocked_url"),
        ("http://example.com:8080/", "blocked_url"),
        ("http://localhost/", "blocked_url"),
        ("http://service.local/", "blocked_url"),
        ("http://printer.internal/", "blocked_url"),
        ("http://intranet/", "blocked_url"),
        ("http://127.0.0.1/", "blocked_url"),
        ("http://10.0.0.5/", "blocked_url"),
        ("http://192.168.1.10/", "blocked_url"),
        ("http://169.254.169.254/latest/meta-data/", "blocked_url"),
        ("http://[::1]/", "blocked_url"),
        ("http://[fe80::1]/", "blocked_url"),
        ("http://0.0.0.0/", "blocked_url"),
        ("https://example.com/has space", "invalid_url"),
        ("https://example.com\\evil", "invalid_url"),
        ("https://example.com:99999/", "invalid_url"),
        ("https://example.com/\nheader", "invalid_url"),
        ("https://" + "a" * 2050 + ".com/", "invalid_url"),
    ],
)
def test_validate_public_url_blocks_ssrf_and_malformed_urls(url, code):
    with pytest.raises(ExtractionError) as exc_info:
        validate_public_url(url)
    assert exc_info.value.code == code


def test_resolve_public_url_checks_dns_results(monkeypatch):
    monkeypatch.setattr(
        security.socket,
        "getaddrinfo",
        lambda host, port, type=None: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
        ],
    )
    cleaned, hostname, port, addresses = resolve_public_url("https://example.com/page")
    assert cleaned == "https://example.com/page"
    assert hostname == "example.com"
    assert port == 443
    assert addresses == ("93.184.216.34",)

    monkeypatch.setattr(
        security.socket,
        "getaddrinfo",
        lambda host, port, type=None: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ],
    )
    with pytest.raises(ExtractionError) as exc_info:
        resolve_public_url("https://example.com/")
    assert exc_info.value.code == "blocked_url"

    def fail_dns(host, port, type=None):
        raise socket.gaierror("not found")

    monkeypatch.setattr(security.socket, "getaddrinfo", fail_dns)
    with pytest.raises(ExtractionError) as exc_info:
        resolve_public_url("https://missing.example.com/")
    assert exc_info.value.code == "network_error"


def test_resolve_public_url_handles_literal_public_ip_without_dns(monkeypatch):
    def fail_dns(host, port, type=None):
        raise AssertionError("DNS should not be queried for literal IP")

    monkeypatch.setattr(security.socket, "getaddrinfo", fail_dns)
    _, _, _, addresses = resolve_public_url("https://93.184.216.34/")
    assert addresses == ("93.184.216.34",)


def _mock_http(monkeypatch, handler):
    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return _REAL_HTTPX_CLIENT(*args, **kwargs)

    monkeypatch.setattr(security.httpx, "Client", factory)
    monkeypatch.setattr(
        security,
        "resolve_public_url",
        lambda url: (url, "example.com", 443, ("93.184.216.34",)),
    )


def test_fetch_public_url_returns_content_and_enforces_content_type(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["agent"] = request.headers.get("user-agent")
        if request.url.path.endswith(".pdf"):
            return httpx.Response(
                200,
                headers={"content-type": "application/pdf"},
                content=b"%PDF-1.7",
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<html>ok</html>",
        )

    _mock_http(monkeypatch, handler)
    fetched = fetch_public_url(
        "https://example.com/page",
        max_bytes=1024,
        max_redirects=2,
        allowed_content_types=("text/html",),
    )
    assert fetched.url == "https://example.com/page"
    assert fetched.content_type == "text/html"
    assert fetched.data == b"<html>ok</html>"
    assert fetched.status_code == 200
    assert seen["url"] == "https://example.com/page"
    assert "DocuMind" in seen["agent"]

    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url(
            "https://example.com/file.pdf",
            max_bytes=1024,
            max_redirects=2,
            allowed_content_types=("text/html",),
        )
    assert exc_info.value.code == "unsupported_format"


def test_fetch_public_url_follows_safe_redirect_and_rejects_unsafe_redirect(
    monkeypatch,
):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/next"})
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"final"
        )

    _mock_http(monkeypatch, handler)
    fetched = fetch_public_url(
        "https://example.com/start", max_bytes=1024, max_redirects=2
    )
    assert fetched.url == "https://example.com/next"
    assert fetched.data == b"final"

    def private_redirect(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    _mock_http(monkeypatch, private_redirect)
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/start", max_bytes=1024, max_redirects=2)
    assert exc_info.value.code == "blocked_url"


def test_fetch_public_url_rejects_redirect_loops_and_http_errors(monkeypatch):
    def loop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/loop"})

    _mock_http(monkeypatch, loop)
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/loop", max_bytes=1024, max_redirects=1)
    assert exc_info.value.code == "network_error"

    def missing_location(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302)

    _mock_http(monkeypatch, missing_location)
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/a", max_bytes=1024, max_redirects=1)
    assert exc_info.value.code == "network_error"

    _mock_http(
        monkeypatch,
        lambda request: httpx.Response(404, headers={"content-type": "text/html"}),
    )
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/404", max_bytes=1024, max_redirects=1)
    assert exc_info.value.code == "network_error"
    assert "404" in exc_info.value.message


def test_fetch_public_url_enforces_size_timeout_and_connection_errors(monkeypatch):
    _mock_http(
        monkeypatch,
        lambda request: httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"x" * 50
        ),
    )
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/big", max_bytes=10, max_redirects=0)
    assert exc_info.value.code == "too_large"

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    _mock_http(monkeypatch, timeout_handler)
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/slow", max_bytes=10, max_redirects=0)
    assert exc_info.value.code == "extraction_timeout"

    def connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    _mock_http(monkeypatch, connect_error)
    with pytest.raises(ExtractionError) as exc_info:
        fetch_public_url("https://example.com/down", max_bytes=10, max_redirects=0)
    assert exc_info.value.code == "network_error"


def test_sanitize_helpers_remove_traversal_and_control_characters():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\temp\..\evil.txt") == "evil.txt"
    assert sanitize_filename("bad\x00name\n.txt") == "badname.txt"
    assert sanitize_filename("..") == ""
    assert sanitize_filename(None) == ""
    assert sanitize_display_name("  Report\x07\nName  ", "fallback") == "ReportName"
    assert sanitize_display_name("   ", "fallback") == "fallback"


def test_archive_path_validation_rejects_unsafe_entries():
    assert validate_archive_path(r"folder\file.txt") == "folder/file.txt"
    with pytest.raises(ExtractionError) as exc_info:
        validate_archive_path("a/b/../c.txt")
    assert exc_info.value.code == "invalid_file"
    for bad in ("../a", "/a", "C:\\a", "a/../b", "a/./b", "./a", "", "a\x00b"):
        with pytest.raises(ExtractionError) as exc_info:
            validate_archive_path(bad)
        assert exc_info.value.code == "invalid_file"
    # Backslashes are normalized to forward slash and safe nested names are accepted.
    assert validate_archive_path(r"folder\file.txt") == "folder/file.txt"


def test_parse_youtube_url_rejects_unsafe_or_invalid_variants():
    assert (
        parse_youtube_url("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0")
        == "dQw4w9WgXcQ"
    )
    assert (
        parse_youtube_url("https://music.youtube.com/watch?v=dQw4w9WgXcQ")
        == "dQw4w9WgXcQ"
    )
    for bad in (
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
        "https://user@youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=short",
        "https://youtube.com/watch",
        "javascript:alert(1)",
    ):
        with pytest.raises(ExtractionError) as exc_info:
            parse_youtube_url(bad)
        assert exc_info.value.code == "invalid_url"


async def test_spool_upload_writes_temp_file_and_cleans_up():
    upload = UploadFile(file=io.BytesIO(b"hello world"), filename="note.txt")
    path = None
    async with spool_upload(upload, max_bytes=100) as spooled:
        path = spooled.path
        assert spooled.size == 11
        assert spooled.head == b"hello world"
        assert spooled.read_bytes() == b"hello world"
        assert path.exists()
    assert path is not None and not path.exists()
    assert not path.parent.exists()


async def test_spool_upload_rejects_empty_and_oversized_files_without_leftovers():
    before = {
        path.name
        for path in Path(tempfile.gettempdir()).glob("documind-ingest-*")
        if path.is_dir()
    }
    with pytest.raises(ExtractionError) as exc_info:
        async with spool_upload(
            UploadFile(file=io.BytesIO(b""), filename="empty.txt"), max_bytes=10
        ):
            pass
    assert exc_info.value.code == "invalid_file"

    with pytest.raises(ExtractionError) as exc_info:
        async with spool_upload(
            UploadFile(file=io.BytesIO(b"x" * 20), filename="big.txt"), max_bytes=10
        ):
            pass
    assert exc_info.value.code == "too_large"

    after = {
        path.name
        for path in Path(tempfile.gettempdir()).glob("documind-ingest-*")
        if path.is_dir()
    }
    assert after == before


def test_ocr_override_and_reset():
    class Provider:
        name = "unit-test"

        def extract_text(self, image_bytes: bytes) -> str:
            return "text"

    provider = Provider()
    ocr.set_ocr_provider_for_tests(provider)
    assert ocr.get_ocr_provider() is provider
    ocr.set_ocr_provider_for_tests(None)
    assert ocr.get_ocr_provider() is None
    ocr.reset_ocr_provider()
    assert not ocr._override_set
