from uuid import uuid4

import pytest
from app.auth.dependencies import require_project_owner
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        postgres_user="test",
        postgres_password="secret",
        postgres_host="127.0.0.1",
        environment="test",
        ingestion_max_upload_bytes=32,
    )


@pytest.fixture
def client(settings):
    app = create_app(settings)
    app.dependency_overrides[require_project_owner] = lambda: None
    with TestClient(app) as test_client:
        yield test_client


def _url(project_id, suffix=""):
    return f"/api/v1/projects/{project_id}/sources{suffix}"


def test_upload_validation_errors_happen_before_database_writes(client):
    project_id = uuid4()
    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("big.txt", b"x" * 100, "text/plain")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "http_error"

    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert response.status_code == 415

    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 422
    assert "does not match" in response.json()["error"]["message"]

    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert response.status_code == 422

    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("note.txt", b"ok", "text/plain")},
        headers={"Idempotency-Key": "bad key!"},
    )
    assert response.status_code == 422
    assert "Idempotency-Key" in response.json()["error"]["message"]


def test_url_and_transcript_validation_errors_happen_before_database(client):
    project_id = uuid4()
    for url in (
        "not-a-url",
        "ftp://example.com/file",
        "http://127.0.0.1/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost/",
        "http://example.com:8080/",
        "https://user:password@example.com/",
    ):
        response = client.post(_url(project_id, "/webpage"), json={"url": url})
        assert response.status_code == 422, url
        assert response.json()["error"]["code"] == "http_error"

    for url in (
        "https://example.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=bad",
        "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
    ):
        response = client.post(_url(project_id, "/youtube"), json={"url": url})
        assert response.status_code == 422, url

    response = client.post(
        _url(project_id, "/youtube"),
        json={"url": "https://youtu.be/dQw4w9WgXcQ", "language": "not a language!"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

    response = client.post(_url(project_id, "/transcript"), json={"content": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

    response = client.post(_url(project_id, "/transcript"), json={"content": "   "})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "http_error"

    response = client.post(
        _url(project_id, "/webpage"),
        json={"url": "https://example.com/", "unexpected": True},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_invalid_project_or_source_ids_return_validation_or_not_found(client):
    response = client.get("/api/v1/projects/not-a-uuid/sources")
    assert response.status_code == 422

    response = client.get(f"/api/v1/projects/{uuid4()}/sources/not-a-uuid")
    assert response.status_code == 422


def test_cors_allows_ingestion_methods_and_idempotency_header(client):
    response = client.options(
        _url(uuid4(), "/upload"),
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, idempotency-key",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    allow_methods = response.headers["access-control-allow-methods"]
    assert "POST" in allow_methods
    assert "DELETE" in allow_methods
    allow_headers = response.headers["access-control-allow-headers"].lower()
    assert "idempotency-key" in allow_headers
    assert "content-type" in allow_headers


def test_error_responses_include_request_id_and_security_headers(client):
    project_id = uuid4()
    response = client.post(
        _url(project_id, "/upload"),
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 422
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-request-id"]
    assert response.json()["request_id"] == response.headers["x-request-id"]
