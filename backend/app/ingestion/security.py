import ipaddress
import re
import socket
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from fastapi import UploadFile

from app.ingestion.extractors.base import ExtractionError

_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".intranet",
    ".lan",
    ".home.arpa",
)


class UploadTooLargeError(ExtractionError):
    def __init__(self) -> None:
        super().__init__("too_large", "The uploaded file exceeds the configured size limit.")


def sanitize_filename(filename: str | None) -> str:
    if not filename:
        return ""
    cleaned = PurePosixPath(filename.replace("\\", "/")).name
    cleaned = _CONTROL_RE.sub("", cleaned).strip()
    if cleaned in {"", ".", ".."}:
        return ""
    return cleaned[:500]


def sanitize_display_name(display_name: str | None, fallback: str) -> str:
    value = (display_name or "").strip()
    if not value:
        value = fallback
    return _CONTROL_RE.sub("", value)[:500]


def parse_youtube_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() not in {"http", "https"} or host not in _YOUTUBE_HOSTS:
        raise ExtractionError("invalid_url", "Provide a valid public YouTube URL.")
    if parsed.username or parsed.password:
        raise ExtractionError("invalid_url", "YouTube URLs cannot include credentials.")
    candidate: str | None = None
    if host.endswith("youtu.be"):
        parts = [part for part in parsed.path.split("/") if part]
        candidate = parts[0] if parts else None
    else:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            candidate = parts[1]
        else:
            params = parse_qs(parsed.query)
            values = params.get("v")
            candidate = values[0] if values else None
    if not candidate or not _VIDEO_ID_RE.fullmatch(candidate):
        raise ExtractionError("invalid_url", "The YouTube URL does not contain a valid video id.")
    return candidate


def _is_public_ip(raw: str) -> bool:
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return False
    return bool(address.is_global) and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def validate_public_url(url: str) -> tuple[str, str, int]:
    """Syntax + literal-host SSRF validation. DNS addresses are checked again at fetch time."""
    if not isinstance(url, str):
        raise ExtractionError("invalid_url", "URL must be a string.")
    cleaned = url.strip()
    if not cleaned or len(cleaned) > 2048 or _CONTROL_RE.search(cleaned):
        raise ExtractionError("invalid_url", "Provide a valid URL.")
    if any(char.isspace() for char in cleaned) or "\\" in cleaned:
        raise ExtractionError("invalid_url", "Provide a valid URL.")
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ExtractionError("invalid_url", "Only http and https URLs are supported.")
    if parsed.username or parsed.password:
        raise ExtractionError("blocked_url", "URLs containing credentials are not allowed.")
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise ExtractionError("invalid_url", "The URL must include a hostname.")
    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise ExtractionError("invalid_url", "The URL contains an invalid port.") from exc
    if port not in {80, 443}:
        raise ExtractionError("blocked_url", "Only standard web ports 80 and 443 are allowed.")
    if hostname == "localhost" or hostname.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ExtractionError("blocked_url", "Local and internal hosts are not allowed.")
    try:
        address = ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        address = None
    if address is not None and not _is_public_ip(str(address)):
        raise ExtractionError(
            "blocked_url", "Private, loopback, and reserved addresses are not allowed."
        )
    if address is None and "." not in hostname:
        raise ExtractionError("blocked_url", "Only fully qualified public hostnames are allowed.")
    return cleaned, hostname, port


def resolve_public_url(url: str) -> tuple[str, str, int, tuple[str, ...]]:
    cleaned, hostname, port = validate_public_url(url)
    try:
        literal = ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        return cleaned, hostname, port, (str(literal),)
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ExtractionError("network_error", "The URL host could not be resolved.") from exc
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        raw = str(sockaddr[0])
        if not _is_public_ip(raw):
            raise ExtractionError("blocked_url", "The URL resolves to a non-public address.")
        if raw not in addresses:
            addresses.append(raw)
    if not addresses:
        raise ExtractionError("network_error", "The URL host could not be resolved.")
    return cleaned, hostname, port, tuple(addresses)


@dataclass(slots=True)
class FetchedUrl:
    url: str
    content_type: str
    data: bytes
    status_code: int


def fetch_public_url(
    url: str,
    *,
    max_bytes: int,
    max_redirects: int,
    timeout: float = 10.0,
    allowed_content_types: tuple[str, ...] | None = None,
) -> FetchedUrl:
    current = url
    client = httpx.Client(
        timeout=httpx.Timeout(timeout),
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "DocuMind/0.2 (source-ingestion)"},
    )
    try:
        for _ in range(max_redirects + 1):
            cleaned, _, _, _ = resolve_public_url(current)
            try:
                with client.stream("GET", cleaned) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise ExtractionError(
                                "network_error", "Redirect response had no location."
                            )
                        next_url = urljoin(cleaned, location)
                        validate_public_url(next_url)
                        current = next_url
                        continue
                    if response.status_code >= 400:
                        raise ExtractionError(
                            "network_error", f"The URL returned HTTP {response.status_code}."
                        )
                    content_type = (
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                    )
                    if allowed_content_types and content_type not in allowed_content_types:
                        raise ExtractionError(
                            "unsupported_format",
                            f"Unsupported URL content type: {content_type or 'unknown'}.",
                        )
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise ExtractionError(
                                "too_large",
                                "The URL response exceeds the configured size limit.",
                            )
                        chunks.append(chunk)
                    return FetchedUrl(
                        url=cleaned,
                        content_type=content_type,
                        data=b"".join(chunks),
                        status_code=response.status_code,
                    )
            except httpx.TimeoutException as exc:
                raise ExtractionError(
                    "extraction_timeout", "Timed out while fetching the URL."
                ) from exc
            except httpx.RequestError as exc:
                raise ExtractionError("network_error", "The URL could not be reached.") from exc
        raise ExtractionError("network_error", "The URL redirected too many times.")
    finally:
        client.close()


def validate_archive_path(name: str) -> str:
    normalized = name.replace("\\", "/")
    if "\x00" in normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ExtractionError("invalid_file", "Archive contains an unsafe absolute path.")
    raw_parts = normalized.split("/")
    if any(part in {"..", "."} for part in raw_parts if part != ""):
        raise ExtractionError("invalid_file", "Archive contains an unsafe path traversal entry.")
    parts = [part for part in raw_parts if part not in {"", "."}]
    if not parts:
        raise ExtractionError("invalid_file", "Archive contains an empty entry path.")
    return str(PurePosixPath(*parts))


@dataclass(slots=True)
class SpooledUpload:
    path: Path
    size: int
    head: bytes

    def read_bytes(self) -> bytes:
        return self.path.read_bytes()


@asynccontextmanager
async def spool_upload(upload: UploadFile, max_bytes: int) -> AsyncIterator[SpooledUpload]:
    with tempfile.TemporaryDirectory(prefix="documind-ingest-") as directory:
        path = Path(directory) / "upload.bin"
        size = 0
        head = bytearray()
        with path.open("wb") as handle:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise UploadTooLargeError()
                if len(head) < 8192:
                    head.extend(chunk[: 8192 - len(head)])
                handle.write(chunk)
        if size == 0:
            raise ExtractionError("invalid_file", "The uploaded file is empty.")
        yield SpooledUpload(path=path, size=size, head=bytes(head))
