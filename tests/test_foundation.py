import json
import logging
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.main import create_app
from fastapi import Query
from fastapi.testclient import TestClient
from pydantic import ValidationError


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        postgres_user="test",
        postgres_password="secret:@/%value",
        postgres_host="127.0.0.1",
        environment="test",
    )


@pytest.fixture
def client(settings):
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_liveness_is_independent_of_dependencies(client):
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "documind-backend"}
    UUID(response.headers["x-request-id"])
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "database_ok,redis_ok", [(True, True), (False, True), (True, False), (False, False)]
)
def test_readiness_reports_each_dependency(client, monkeypatch, database_ok, redis_ok):
    db = AsyncMock(
        side_effect=None if database_ok else ConnectionError("private-db-secret")
    )
    redis = AsyncMock(
        side_effect=None if redis_ok else TimeoutError("private-redis-secret")
    )
    monkeypatch.setattr("app.api.health.check_database", db)
    monkeypatch.setattr("app.api.health.check_redis", redis)
    response = client.get("/api/v1/health/ready")
    healthy = database_ok and redis_ok
    assert response.status_code == (200 if healthy else 503)
    assert response.json() == {
        "status": "ok" if healthy else "degraded",
        "checks": {
            "postgres": "ok" if database_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    }
    assert response.headers["cache-control"] == "no-store"
    assert "secret" not in response.text
    db.assert_awaited_once()
    redis.assert_awaited_once()


def test_not_found_has_consistent_error_and_request_id(client):
    response = client.get("/api/v1/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_error"
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_internal_error_does_not_expose_details(settings):
    app = create_app(settings)

    @app.get("/failure")
    async def failure():
        raise RuntimeError("database-password-and-sensitive-details")

    with TestClient(app) as client:
        response = client.get("/failure")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "sensitive" not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_validation_does_not_echo_sensitive_input(settings):
    app = create_app(settings)

    @app.get("/validate")
    async def validate(count: int = Query()):
        return {"count": count}

    with TestClient(app) as client:
        response = client.get("/validate?count=private-input")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "private-input" not in response.text


def test_cors_only_allows_configured_origins(client):
    allowed = client.options(
        "/api/v1/health/live",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    denied = client.options(
        "/api/v1/health/live",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


def test_settings_preserve_and_redact_special_characters(settings):
    assert settings.database_url.password == "secret:@/%value"
    assert settings.database_url.database == "documind"
    assert "secret:@/%value" not in repr(settings)
    assert "secret" not in str(settings.database_url)


def test_settings_require_credentials_and_valid_ports(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, postgres_user="test")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, postgres_user="test", postgres_password="")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            postgres_user="test",
            postgres_password="test",
            postgres_port=0,
        )


def test_structured_logs_omit_raw_exceptions():
    record = logging.LogRecord(
        "documind", logging.ERROR, "", 0, "request_failed", (), None
    )
    record.request_id = "test-id"
    record.error_type = "ConnectionError"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "request_failed"
    assert payload["request_id"] == "test-id"
    assert payload["error_type"] == "ConnectionError"
    assert payload["timestamp"].endswith("+00:00")


def test_lifespan_disposes_resources(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app):
        engine = app.state.engine
        dispose = AsyncMock(wraps=engine.dispose)
        close = AsyncMock(wraps=app.state.redis.aclose)
        monkeypatch.setattr(type(engine), "dispose", dispose)
        app.state.redis.aclose = close
    dispose.assert_awaited_once()
    close.assert_awaited_once()
