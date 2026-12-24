import html
import logging
import re
from typing import Any

from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)
from app.ingestion.extractors.utils import decode_text
from app.ingestion.security import parse_youtube_url

logger = logging.getLogger(__name__)

_TIMESTAMP_RE = r"(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{1,3}"
_TIMING_RE = re.compile(rf"({_TIMESTAMP_RE})\s*-->\s*({_TIMESTAMP_RE})")
_PLAIN_TS_RE = re.compile(
    r"^\s*[\[(]?((?:\d{1,2}:)?\d{2}:\d{2}(?:[.,]\d{1,3})?)[\])]?\s*[-–—:]?\s*(.*)$"
)
_TAG_RE = re.compile(r"<[^>]+>")


def parse_timestamp(value: str) -> float:
    cleaned = value.strip().replace(",", ".")
    parts = cleaned.split(":")
    if len(parts) == 3:
        hours, minutes, seconds = parts
    elif len(parts) == 2:
        hours, minutes, seconds = "0", parts[0], parts[1]
    else:
        raise ExtractionError("malformed_content", "The transcript contains an invalid timestamp.")
    try:
        return round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)
    except ValueError as exc:
        raise ExtractionError(
            "malformed_content", "The transcript contains an invalid timestamp."
        ) from exc


def format_clock(seconds: float) -> str:
    total = max(0.0, seconds)
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = int(total % 60)
    millis = int(round((total - int(total)) * 1000))
    if millis == 1000:
        secs += 1
        millis = 0
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def _clean_cue_text(text: str) -> str:
    cleaned = _TAG_RE.sub("", text)
    return html.unescape(cleaned).strip()


def _timed_block(
    text: str,
    start: float,
    end: float | None,
    cue_index: int,
    fmt: str,
) -> RawBlock:
    provenance: dict[str, Any] = {
        "format": fmt,
        "cue_index": cue_index,
        "start_seconds": start,
        "start_timestamp": format_clock(start),
    }
    if end is not None:
        provenance["end_seconds"] = end
        provenance["end_timestamp"] = format_clock(end)
    return RawBlock(
        block_type="transcript",
        content=text,
        metadata={"format": fmt, "start_seconds": start, "end_seconds": end},
        provenance=provenance,
    )


def parse_srt(text: str) -> list[RawBlock]:
    blocks: list[RawBlock] = []
    normalized = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    for chunk in re.split(r"\n\s*\n+", normalized.strip()):
        lines = [line.rstrip() for line in chunk.split("\n") if line.strip()]
        if not lines:
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        timing = _TIMING_RE.search(lines[timing_index])
        if not timing:
            continue
        content_lines = lines[timing_index + 1 :]
        content = _clean_cue_text("\n".join(content_lines))
        if not content:
            continue
        start = parse_timestamp(timing.group(1))
        end = parse_timestamp(timing.group(2))
        blocks.append(_timed_block(content, start, end, len(blocks) + 1, "srt"))
    if not blocks:
        raise ExtractionError("malformed_content", "No valid SRT cues were found.")
    return blocks


def parse_vtt(text: str) -> list[RawBlock]:
    blocks: list[RawBlock] = []
    normalized = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.lstrip(" \t\n").upper().startswith("WEBVTT"):
        raise ExtractionError("malformed_content", "The WebVTT file is missing the WEBVTT header.")
    for chunk in re.split(r"\n\s*\n+", normalized.strip()):
        lines = [line.rstrip() for line in chunk.split("\n") if line.strip()]
        if not lines:
            continue
        first = lines[0].strip()
        if first.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            if first.startswith("WEBVTT"):
                lines = lines[1:]
            else:
                continue
        if not lines:
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        timing = _TIMING_RE.search(lines[timing_index])
        if not timing:
            continue
        content = _clean_cue_text("\n".join(lines[timing_index + 1 :]))
        if not content:
            continue
        start = parse_timestamp(timing.group(1))
        end = parse_timestamp(timing.group(2))
        blocks.append(_timed_block(content, start, end, len(blocks) + 1, "vtt"))
    if not blocks:
        raise ExtractionError("malformed_content", "No valid WebVTT cues were found.")
    return blocks


def parse_plain_transcript(text: str) -> list[RawBlock]:
    blocks: list[RawBlock] = []
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    line_cursor = 1
    for paragraph in re.split(r"\n\s*\n+", normalized.strip()):
        if not paragraph.strip():
            line_cursor += 1
            continue
        raw_lines = paragraph.split("\n")
        start_line = line_cursor
        end_line = line_cursor + len(raw_lines) - 1
        line_cursor = end_line + 2
        content = paragraph.strip()
        sub_blocks = [content]
        if (
            all(
                re.match(r"^\s*[\[(]?(?:\d{1,2}:)?\d{2}:\d{2}", line)
                for line in raw_lines
                if line.strip()
            )
            and len([line for line in raw_lines if line.strip()]) > 1
        ):
            sub_blocks = [line.strip() for line in raw_lines if line.strip()]
        for sub in sub_blocks:
            prefix = _PLAIN_TS_RE.match(sub)
            start_seconds: float | None = None
            saved_timestamp: str | None = None
            body = sub
            if prefix and ":" in prefix.group(1):
                try:
                    start_seconds = parse_timestamp(prefix.group(1))
                    saved_timestamp = prefix.group(1)
                    body = prefix.group(2).strip()
                except ExtractionError:
                    start_seconds = None
                    saved_timestamp = None
            if not body:
                continue
            provenance: dict[str, Any] = {
                "format": "text",
                "line_start": start_line,
                "line_end": end_line,
            }
            metadata: dict[str, Any] = {"format": "text"}
            if start_seconds is not None and saved_timestamp:
                provenance["start_seconds"] = start_seconds
                provenance["start_timestamp"] = saved_timestamp
                metadata["timestamp"] = saved_timestamp
            blocks.append(
                RawBlock(
                    block_type="paragraph",
                    content=body,
                    metadata=metadata,
                    provenance=provenance,
                )
            )
    if not blocks:
        raise ExtractionError("malformed_content", "The transcript contains no readable content.")
    return blocks


def detect_transcript_format(text: str) -> str:
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.upper().startswith("WEBVTT"):
        return "vtt"
    if re.search(r"\d{2}:\d{2}[.,]\d{3}\s*-->", stripped):
        return "srt"
    return "text"


def extract_transcript(context: ExtractionContext) -> ExtractionResult:
    text = decode_text(context.data or b"")
    if context.source_type in {"srt", "vtt"}:
        fmt = context.source_type
    else:
        requested = str(context.metadata.get("transcript_format") or "auto").lower()
        fmt = requested if requested in {"srt", "vtt", "text"} else detect_transcript_format(text)
    if fmt == "srt":
        blocks = parse_srt(text)
    elif fmt == "vtt":
        blocks = parse_vtt(text)
    else:
        blocks = parse_plain_transcript(text)
    return ExtractionResult(
        blocks=blocks,
        metadata={"format": fmt, "cue_count": len(blocks), "char_count": len(text)},
    )


def fetch_youtube_transcript(video_id: str, language: str | None = None) -> list[dict[str, Any]]:
    from youtube_transcript_api import NoTranscriptFound, YouTubeTranscriptApi

    api = YouTubeTranscriptApi()
    languages = (language,) if language else ("en",)
    try:
        fetched = api.fetch(video_id, languages=languages)
    except NoTranscriptFound:
        transcript = next(iter(api.list(video_id)), None)
        if transcript is None:
            raise
        fetched = transcript.fetch()
    snippets: list[dict[str, Any]] = []
    for item in fetched:
        if isinstance(item, dict):
            text = item.get("text", "")
            start = item.get("start", 0.0)
            duration = item.get("duration", 0.0)
        else:
            text = getattr(item, "text", "")
            start = getattr(item, "start", 0.0)
            duration = getattr(item, "duration", 0.0)
        snippets.append({"text": str(text), "start": float(start), "duration": float(duration)})
    return snippets


def extract_youtube(context: ExtractionContext) -> ExtractionResult:
    url = context.url or ""
    video_id = str(context.metadata.get("video_id") or "").strip()
    if not video_id:
        video_id = parse_youtube_url(url)
    language = context.metadata.get("language")
    metadata: dict[str, Any] = {"url": url, "video_id": video_id}
    if language:
        metadata["language"] = language
    try:
        snippets = fetch_youtube_transcript(video_id, str(language) if language else None)
    except Exception as exc:  # network/provider errors are reported without leaking details
        logger.warning(
            "youtube_transcript_unavailable",
            extra={"source_id": str(context.source_id), "error_type": type(exc).__name__},
        )
        result = ExtractionResult(metadata=metadata)
        result.add_error(
            "transcript_unavailable",
            "The YouTube transcript could not be retrieved automatically. "
            "Upload the .srt/.vtt file or submit the transcript manually.",
        )
        return result
    blocks: list[RawBlock] = []
    for index, snippet in enumerate(snippets, start=1):
        text = str(snippet.get("text", "")).strip()
        if not text:
            continue
        start = max(0.0, float(snippet.get("start", 0.0)))
        duration = max(0.0, float(snippet.get("duration", 0.0)))
        blocks.append(
            RawBlock(
                block_type="transcript",
                content=text,
                metadata={
                    "format": "youtube",
                    "start_seconds": start,
                    "duration_seconds": duration,
                },
                provenance={
                    "video_id": video_id,
                    "url": url,
                    "cue_index": index,
                    "start_seconds": start,
                    "duration_seconds": duration,
                    "timestamp": format_clock(start),
                },
            )
        )
    metadata["cue_count"] = len(blocks)
    if not blocks:
        result = ExtractionResult(metadata=metadata)
        result.add_error(
            "transcript_unavailable",
            "No transcript text was returned. Submit the transcript manually instead.",
        )
        return result
    return ExtractionResult(blocks=blocks, metadata=metadata)
