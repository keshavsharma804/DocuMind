import asyncio
import os
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.db import create_engine
from app.ingestion import ocr
from app.ingestion.models import Source, SourceBlock, SourceExtractionJob
from app.ingestion.security import FetchedUrl
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from tests.auth_helpers import create_owned_project, register_and_login

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]


async def _cleanup_projects(project_ids):
    engine = create_engine(get_settings())
    try:
        async with engine.begin() as connection:
            for project_id in project_ids:
                await connection.execute(
                    delete(Source).where(Source.project_id == project_id)
                )
    finally:
        await engine.dispose()


async def _source_counts(source_id: UUID):
    engine = create_engine(get_settings())
    try:
        async with engine.connect() as connection:
            blocks = await connection.scalar(
                select(func.count(SourceBlock.id)).where(
                    SourceBlock.source_id == source_id
                )
            )
            jobs = await connection.scalar(
                select(func.count(SourceExtractionJob.id)).where(
                    SourceExtractionJob.source_id == source_id
                )
            )
            sources = await connection.scalar(
                select(func.count(Source.id)).where(Source.id == source_id)
            )
            return int(sources or 0), int(blocks or 0), int(jobs or 0)
    finally:
        await engine.dispose()


@pytest.fixture
def client():
    with TestClient(create_app()) as test_client:
        register_and_login(test_client)
        yield test_client


@pytest.fixture
def tracked_projects(client):
    project_ids: list[UUID] = []

    def register() -> UUID:
        project_id = UUID(create_owned_project(client))
        project_ids.append(project_id)
        return project_id

    register.project_ids = project_ids  # type: ignore[attr-defined]
    yield register
    if project_ids:
        asyncio.run(_cleanup_projects(project_ids))


def _sources_url(project_id: UUID, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/sources{suffix}"


def test_upload_source_lifecycle_idempotency_and_isolation(
    client, tracked_projects, sample_files
):
    project_a = tracked_projects()
    project_b = tracked_projects()
    key = f"lifecycle-{uuid4()}"

    response = client.post(
        _sources_url(project_a, "/upload"),
        files={"file": ("notes.txt", sample_files.text, "text/plain")},
        data={"display_name": "Team Notes"},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    source = response.json()
    source_id = source["source_id"]
    assert source["project_id"] == str(project_a)
    assert source["source_type"] == "txt"
    assert source["original_filename"] == "notes.txt"
    assert source["display_name"] == "Team Notes"
    assert source["extraction_status"] == "completed"
    assert source["size_bytes"] == len(sample_files.text)
    assert len(source["content_hash"]) == 64
    assert source["extraction_errors"] == []

    replay = client.post(
        _sources_url(project_a, "/upload"),
        files={"file": ("notes.txt", sample_files.text, "text/plain")},
        data={"display_name": "Team Notes"},
        headers={"Idempotency-Key": key},
    )
    assert replay.status_code == 200
    assert replay.json()["source_id"] == source_id

    same_key_other_project = client.post(
        _sources_url(project_b, "/upload"),
        files={"file": ("notes.txt", sample_files.text, "text/plain")},
        headers={"Idempotency-Key": key},
    )
    assert same_key_other_project.status_code == 201
    assert same_key_other_project.json()["source_id"] != source_id

    listing = client.get(_sources_url(project_a))
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1
    assert [item["source_id"] for item in body["items"]] == [source_id]

    detail = client.get(_sources_url(project_a, f"/{source_id}"))
    assert detail.status_code == 200
    assert detail.json()["source_id"] == source_id

    status = client.get(_sources_url(project_a, f"/{source_id}/status"))
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["extraction_status"] == "completed"
    assert len(status_body["jobs"]) == 1
    assert status_body["jobs"][0]["status"] == "completed"
    assert status_body["jobs"][0]["error_code"] is None
    assert status_body["jobs"][0]["duration_ms"] >= 0

    content = client.get(_sources_url(project_a, f"/{source_id}/content"))
    assert content.status_code == 200
    content_body = content.json()
    assert content_body["source"]["source_id"] == source_id
    blocks = content_body["blocks"]
    assert len(blocks) == 2
    assert [block["order_index"] for block in blocks] == [0, 1]
    assert blocks[0]["content"] == (
        "First paragraph line one.\nFirst paragraph line two."
    )
    assert blocks[0]["provenance"]["line_start"] == 1
    assert blocks[1]["provenance"]["line_start"] == 4
    UUID(blocks[0]["block_id"])

    for suffix in ("", "/content", "/status"):
        cross = client.get(_sources_url(project_b, f"/{source_id}{suffix}"))
        assert cross.status_code == 404, suffix
    assert client.delete(_sources_url(project_b, f"/{source_id}")).status_code == 404

    delete_response = client.delete(_sources_url(project_a, f"/{source_id}"))
    assert delete_response.status_code == 204
    assert client.get(_sources_url(project_a, f"/{source_id}")).status_code == 404
    assert client.delete(_sources_url(project_a, f"/{source_id}")).status_code == 404
    assert client.get(_sources_url(project_a)).json()["total"] == 0


def test_multiple_sources_archive_and_delete_cascade(
    client, tracked_projects, sample_files, make_image, make_zip
):
    class FakeOcr:
        name = "integration-fake-ocr"

        def extract_text(self, image_bytes: bytes) -> str:
            return "Invoice 42\n\nApproved"

    ocr.set_ocr_provider_for_tests(FakeOcr())
    project_id = tracked_projects()
    created: dict[str, str] = {}

    uploads = [
        ("people.csv", sample_files.csv, "text/csv"),
        ("guide.md", sample_files.markdown, "text/markdown"),
        ("scan.png", make_image("PNG"), "image/png"),
        (
            "bundle.zip",
            make_zip(
                {
                    "docs/readme.md": sample_files.markdown,
                    "data/people.csv": sample_files.csv,
                }
            ),
            "application/zip",
        ),
    ]
    for filename, data, content_type in uploads:
        response = client.post(
            _sources_url(project_id, "/upload"),
            files={"file": (filename, data, content_type)},
        )
        assert response.status_code == 201, (filename, response.text)
        payload = response.json()
        assert payload["extraction_status"] == "completed", payload
        created[payload["source_type"]] = payload["source_id"]

    transcript = client.post(
        _sources_url(project_id, "/transcript"),
        json={
            "content": sample_files.srt.decode(),
            "format": "auto",
            "display_name": "Recorded Talk",
        },
    )
    assert transcript.status_code == 201, transcript.text
    transcript_payload = transcript.json()
    assert transcript_payload["source_type"] == "transcript"
    assert transcript_payload["extraction_status"] == "completed"
    assert transcript_payload["metadata"]["format"] == "srt"
    created["transcript"] = transcript_payload["source_id"]

    assert set(created) == {
        "csv",
        "markdown",
        "image",
        "archive",
        "transcript",
    }
    listing = client.get(_sources_url(project_id)).json()
    assert listing["total"] == 5
    assert {item["source_id"] for item in listing["items"]} == set(created.values())

    archive_content = client.get(
        _sources_url(project_id, f"/{created['archive']}/content")
    ).json()["blocks"]
    archive_blocks = [
        block for block in archive_content if "archive_path" in block["provenance"]
    ]
    assert archive_blocks
    assert {block["provenance"]["archive_path"] for block in archive_blocks} == {
        "docs/readme.md",
        "data/people.csv",
    }

    image_content = client.get(
        _sources_url(project_id, f"/{created['image']}/content")
    ).json()["blocks"]
    assert [block["content"] for block in image_content] == [
        "Invoice 42",
        "Approved",
    ]
    assert all(block["provenance"]["ocr"] is True for block in image_content)

    transcript_content = client.get(
        _sources_url(project_id, f"/{created['transcript']}/content")
    ).json()["blocks"]
    assert len(transcript_content) == 2
    assert transcript_content[0]["block_type"] == "transcript"

    csv_id = UUID(created["csv"])
    assert asyncio.run(_source_counts(csv_id))[1] > 0
    assert asyncio.run(_source_counts(csv_id))[2] == 1
    assert (
        client.delete(_sources_url(project_id, f"/{created['csv']}")).status_code == 204
    )
    assert asyncio.run(_source_counts(csv_id)) == (0, 0, 0)


def test_failed_extraction_is_persisted_with_classified_error(client, tracked_projects):
    project_id = tracked_projects()
    response = client.post(
        _sources_url(project_id, "/upload"),
        files={"file": ("broken.pdf", b"%PDF-1.7\nnot a real pdf", "application/pdf")},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["source_type"] == "pdf"
    assert payload["extraction_status"] == "failed"
    assert payload["extraction_errors"][0]["code"] == "malformed_content"
    assert payload["extracted_at"] is not None
    source_id = payload["source_id"]

    status = client.get(_sources_url(project_id, f"/{source_id}/status")).json()
    assert status["extraction_status"] == "failed"
    assert status["jobs"][0]["status"] == "failed"
    assert status["jobs"][0]["error_code"] == "malformed_content"
    assert status["jobs"][0]["error_message"]

    content = client.get(_sources_url(project_id, f"/{source_id}/content")).json()
    assert content["blocks"] == []
    listing = client.get(_sources_url(project_id)).json()
    assert listing["total"] == 1
    assert listing["items"][0]["extraction_status"] == "failed"


def test_mocked_webpage_youtube_failure_and_manual_transcript_fallback(
    client, tracked_projects, monkeypatch, sample_files
):
    project_id = tracked_projects()
    html = b"""<html><head><title>Article</title></head><body>
    <main><h1>Heading</h1><p>First paragraph.</p></main></body></html>"""

    def fake_fetch(url, **kwargs):
        return FetchedUrl(
            url="https://example.com/article",
            content_type="text/html",
            data=html,
            status_code=200,
        )

    monkeypatch.setattr("app.ingestion.extractors.webpage.fetch_public_url", fake_fetch)
    webpage = client.post(
        _sources_url(project_id, "/webpage"),
        json={
            "url": "https://example.com/article",
            "display_name": "Example Article",
        },
    )
    assert webpage.status_code == 201, webpage.text
    webpage_payload = webpage.json()
    assert webpage_payload["source_type"] == "webpage"
    assert webpage_payload["extraction_status"] == "completed"
    assert webpage_payload["source_url"] == "https://example.com/article"
    webpage_blocks = client.get(
        _sources_url(project_id, f"/{webpage_payload['source_id']}/content")
    ).json()["blocks"]
    assert [block["block_type"] for block in webpage_blocks] == [
        "heading",
        "paragraph",
    ]
    assert webpage_blocks[0]["provenance"]["url"] == "https://example.com/article"

    youtube_state = {"fail": False}

    def fake_youtube(video_id, language=None):
        if youtube_state["fail"]:
            raise RuntimeError("provider unavailable")
        return [
            {"text": "Intro cue", "start": 0.0, "duration": 2.0},
            {"text": "Second cue", "start": 2.0, "duration": 3.0},
        ]

    monkeypatch.setattr(
        "app.ingestion.extractors.transcript.fetch_youtube_transcript",
        fake_youtube,
    )
    youtube = client.post(
        _sources_url(project_id, "/youtube"),
        json={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "language": "en",
        },
    )
    assert youtube.status_code == 201, youtube.text
    youtube_payload = youtube.json()
    assert youtube_payload["source_type"] == "youtube"
    assert youtube_payload["extraction_status"] == "completed"
    assert youtube_payload["metadata"]["video_id"] == "dQw4w9WgXcQ"
    youtube_blocks = client.get(
        _sources_url(project_id, f"/{youtube_payload['source_id']}/content")
    ).json()["blocks"]
    assert [block["content"] for block in youtube_blocks] == [
        "Intro cue",
        "Second cue",
    ]
    assert youtube_blocks[0]["provenance"]["video_id"] == "dQw4w9WgXcQ"

    youtube_state["fail"] = True
    failed_youtube = client.post(
        _sources_url(project_id, "/youtube"),
        json={"url": "https://youtu.be/abcdefghijk"},
    )
    assert failed_youtube.status_code == 201, failed_youtube.text
    failed_payload = failed_youtube.json()
    assert failed_payload["extraction_status"] == "failed"
    assert failed_payload["extraction_errors"][0]["code"] == "transcript_unavailable"
    assert "manually" in failed_payload["extraction_errors"][0]["message"]

    manual = client.post(
        _sources_url(project_id, "/transcript"),
        json={"content": sample_files.srt.decode(), "format": "srt"},
    )
    assert manual.status_code == 201, manual.text
    manual_payload = manual.json()
    assert manual_payload["source_type"] == "transcript"
    assert manual_payload["extraction_status"] == "completed"
    assert manual_payload["metadata"]["format"] == "srt"
