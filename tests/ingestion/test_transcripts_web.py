import pytest
from app.ingestion.extractors import transcript as transcript_module
from app.ingestion.extractors.base import ExtractionError
from app.ingestion.extractors.text import extract_txt
from app.ingestion.registry import default_registry
from app.ingestion.security import FetchedUrl
from youtube_transcript_api import NoTranscriptFound


def test_srt_parses_cues_timestamps_and_markup(make_context, sample_files):
    result = default_registry.extract(
        make_context("srt", sample_files.srt, filename="talk.srt")
    )
    assert result.status == "completed"
    assert [block.content for block in result.blocks] == [
        "Hello world.",
        "Second line one\nSecond line two",
    ]
    assert result.blocks[0].provenance == {
        "format": "srt",
        "cue_index": 1,
        "start_seconds": 1.0,
        "start_timestamp": "00:00:01.000",
        "end_seconds": 3.5,
        "end_timestamp": "00:00:03.500",
    }
    assert result.blocks[1].provenance["cue_index"] == 2
    assert result.metadata["format"] == "srt"
    assert result.metadata["cue_count"] == 2


def test_vtt_parses_header_note_cue_identifiers_and_alignments(
    make_context, sample_files
):
    result = default_registry.extract(
        make_context("vtt", sample_files.vtt, filename="talk.vtt")
    )
    assert result.status == "completed"
    assert [block.content for block in result.blocks] == ["First cue", "Second cue"]
    second = result.blocks[1]
    assert second.provenance["start_seconds"] == 62.0
    assert second.provenance["end_seconds"] == 63.25
    assert second.provenance["start_timestamp"] == "00:01:02.000"
    assert result.metadata["format"] == "vtt"


def test_vtt_requires_webvtt_header(make_context, sample_files):
    with pytest.raises(ExtractionError) as exc_info:
        default_registry.extract(
            make_context("vtt", sample_files.srt, filename="wrong.vtt")
        )
    assert exc_info.value.code == "malformed_content"
    assert "WEBVTT" in exc_info.value.message


def test_plain_transcript_with_explicit_format_and_timestamps(
    make_context, sample_files
):
    result = default_registry.extract(
        make_context(
            "transcript",
            sample_files.plain_transcript,
            metadata={"transcript_format": "text"},
        )
    )
    assert result.status == "completed"
    assert [block.content for block in result.blocks] == [
        "Hello and welcome.",
        "Today we discuss ingestion.",
        "This is a written transcript paragraph.",
    ]
    assert result.blocks[0].provenance["start_seconds"] == 5.0
    assert result.blocks[0].provenance["start_timestamp"] == "00:00:05"
    assert result.blocks[2].provenance["line_start"] == 4
    assert result.blocks[2].provenance["format"] == "text"


def test_plain_transcript_auto_detection_and_line_provenance(
    make_context, sample_files
):
    result = default_registry.extract(
        make_context(
            "transcript",
            sample_files.plain_transcript,
            metadata={"transcript_format": "auto"},
        )
    )
    assert result.status == "completed"
    assert result.metadata["format"] == "text"
    assert "start_seconds" not in result.blocks[2].provenance


def test_empty_manual_transcript_is_rejected(make_context):
    with pytest.raises(ExtractionError) as exc_info:
        default_registry.extract(
            make_context(
                "transcript",
                b"   \n",
                metadata={"transcript_format": "text"},
            )
        )
    assert exc_info.value.code == "malformed_content"


def test_youtube_url_variants_parse_video_id():
    from app.ingestion.security import parse_youtube_url

    assert (
        parse_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        == "dQw4w9WgXcQ"
    )
    assert parse_youtube_url("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_url("https://youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert (
        parse_youtube_url("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    )
    assert parse_youtube_url("https://m.youtube.com/live/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    with pytest.raises(ExtractionError) as exc_info:
        parse_youtube_url("https://example.com/watch?v=dQw4w9WgXcQ")
    assert exc_info.value.code == "invalid_url"


def test_youtube_extraction_uses_injected_transcript(monkeypatch, make_context):
    snippets = [
        {"text": " Welcome ", "start": 0.0, "duration": 2.5},
        {"text": "", "start": 2.5, "duration": 1.0},
        {"text": "Second cue", "start": 3.5, "duration": 2.0},
    ]
    calls = {}

    def fake_fetch(video_id, language=None):
        calls["args"] = (video_id, language)
        return snippets

    monkeypatch.setattr(transcript_module, "fetch_youtube_transcript", fake_fetch)
    result = default_registry.extract(
        make_context(
            "youtube",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            metadata={"video_id": "dQw4w9WgXcQ", "language": "en"},
        )
    )
    assert result.status == "completed"
    assert calls["args"] == ("dQw4w9WgXcQ", "en")
    assert [block.content for block in result.blocks] == ["Welcome", "Second cue"]
    assert result.blocks[0].provenance == {
        "video_id": "dQw4w9WgXcQ",
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "cue_index": 1,
        "start_seconds": 0.0,
        "duration_seconds": 2.5,
        "timestamp": "00:00:00.000",
    }
    assert result.metadata["cue_count"] == 2


def test_youtube_failure_returns_classified_error(monkeypatch, make_context):
    def failing_fetch(video_id, language=None):
        raise RuntimeError("network unavailable")

    monkeypatch.setattr(transcript_module, "fetch_youtube_transcript", failing_fetch)
    result = default_registry.extract(
        make_context(
            "youtube",
            url="https://youtu.be/dQw4w9WgXcQ",
            metadata={"video_id": "dQw4w9WgXcQ"},
        )
    )
    assert result.status == "failed"
    assert result.blocks == []
    assert result.errors[0]["code"] == "transcript_unavailable"
    assert "manually" in result.errors[0]["message"]


def test_youtube_language_fallback_uses_first_available_transcript(monkeypatch):
    class FakeFetchedItem:
        def __init__(self, text, start, duration):
            self.text = text
            self.start = start
            self.duration = duration

    class FakeTranscript:
        def fetch(self):
            return [FakeFetchedItem("fallback line", 1.0, 2.0)]

    class FakeApi:
        def fetch(self, video_id, languages=("en",)):
            raise NoTranscriptFound(video_id, languages, object())

        def list(self, video_id):
            return [FakeTranscript()]

    monkeypatch.setattr("youtube_transcript_api.YouTubeTranscriptApi", FakeApi)
    snippets = transcript_module.fetch_youtube_transcript("dQw4w9WgXcQ", "de")
    assert snippets == [{"text": "fallback line", "start": 1.0, "duration": 2.0}]


def test_webpage_extracts_structured_content_with_provenance(monkeypatch, make_context):
    html = b"""<!doctype html>
<html>
  <head>
    <title>DocuMind Web Guide</title>
    <meta name="description" content="Guide description">
  </head>
  <body>
    <nav>Skip navigation</nav>
    <main>
      <h1>Web Guide</h1>
      <p>Intro paragraph with <b>bold</b> text.</p>
      <h2>Details</h2>
      <ul><li>One</li><li>Two</li></ul>
      <table>
        <tr><th>Key</th><th>Value</th></tr>
        <tr><td>a</td><td>1</td></tr>
      </table>
      <pre><code class="language-python">print("hi")</code></pre>
      <blockquote>Quoted note</blockquote>
      <script>alert("ignored")</script>
    </main>
    <footer>Skip footer</footer>
  </body>
</html>"""
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append((url, kwargs))
        return FetchedUrl(
            url="https://example.com/guide",
            content_type="text/html",
            data=html,
            status_code=200,
        )

    monkeypatch.setattr("app.ingestion.extractors.webpage.fetch_public_url", fake_fetch)
    result = default_registry.extract(
        make_context("webpage", url="https://example.com/guide")
    )
    assert result.status == "completed"
    assert calls[0][0] == "https://example.com/guide"
    assert calls[0][1]["allowed_content_types"] == (
        "text/html",
        "application/xhtml+xml",
    )
    assert calls[0][1]["timeout"] == 10.0
    assert result.metadata["title"] == "DocuMind Web Guide"
    assert result.metadata["description"] == "Guide description"
    assert result.metadata["bytes"] == len(html)
    blocks = result.blocks
    assert [block.block_type for block in blocks] == [
        "heading",
        "paragraph",
        "heading",
        "list",
        "table",
        "code",
        "quote",
    ]
    assert blocks[0].heading_path == ["Web Guide"]
    assert blocks[1].content == "Intro paragraph with bold text."
    assert blocks[1].provenance == {
        "format": "webpage",
        "url": "https://example.com/guide",
        "section": "Web Guide",
        "tag": "p",
    }
    assert blocks[2].heading_path == ["Web Guide", "Details"]
    assert blocks[3].content == "- One\n- Two"
    assert blocks[3].metadata["ordered"] is False
    assert blocks[4].metadata["headers"] == ["Key", "Value"]
    assert blocks[5].metadata["language"] == "python"
    assert blocks[5].content == 'print("hi")'
    assert blocks[6].content == "Quoted note"
    assert all("ignored" not in block.content for block in blocks)


def test_webpage_without_content_fails(monkeypatch, make_context):
    def fake_fetch(url, **kwargs):
        return FetchedUrl(
            url="https://example.com/empty",
            content_type="text/html",
            data=b"<html><body><script>no content</script></body></html>",
            status_code=200,
        )

    monkeypatch.setattr("app.ingestion.extractors.webpage.fetch_public_url", fake_fetch)
    result = default_registry.extract(
        make_context("webpage", url="https://example.com/empty")
    )
    assert result.status == "failed"
    assert result.errors[0]["code"] == "malformed_content"


def test_text_detection_does_not_trust_binary_content(make_context):
    with pytest.raises(ExtractionError) as exc_info:
        default_registry.detect("notes.txt", b"%PDF-1.7 binary")
    assert exc_info.value.code == "invalid_file"


def test_txt_extractor_handles_empty_content(make_context):
    with pytest.raises(ExtractionError) as exc_info:
        extract_txt(make_context("txt", b"\n\n", filename="empty.txt"))
    assert exc_info.value.code == "malformed_content"
