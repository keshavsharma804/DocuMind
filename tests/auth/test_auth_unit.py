"""Offline unit tests for Argon2id password hashing, tokens, CSRF and Origin validation."""

from __future__ import annotations

import pytest
from app.auth.errors import AuthError
from app.auth.security import (
    generate_token,
    hash_password,
    hash_token,
    tokens_match,
    validate_request_origin,
    verify_password,
)
from app.core.config import Settings
from pydantic import SecretStr
from starlette.requests import Request


def _settings(**overrides) -> Settings:
    base = {
        "postgres_user": "documind",
        "postgres_password": SecretStr("test-password"),
        "cors_origins": ["http://localhost:3000", "https://app.documind.test"],
    }
    base.update(overrides)
    return Settings(**base)


def test_argon2id_hashing_and_verification():
    pw = "SuperSecurePassword!123"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password(pw, "not-a-valid-hash") is False


def test_opaque_token_hashing_and_constant_time_match():
    tok = generate_token()
    assert len(tok) >= 32
    digest = hash_token(tok)
    assert digest != tok
    assert len(digest) == 64
    assert tokens_match(digest, tok) is True
    assert tokens_match(digest, "wrong-token") is False


def test_origin_validation_allows_configured_and_blocks_foreign():
    cfg = _settings()

    def _req(method: str, headers: dict[str, str]) -> Request:
        scope = {
            "type": "http",
            "method": method,
            "path": "/api/v1/projects",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        }
        return Request(scope)

    validate_request_origin(_req("POST", {"origin": "http://localhost:3000"}), cfg)
    validate_request_origin(_req("GET", {"origin": "https://evil.example"}), cfg)
    validate_request_origin(
        _req("POST", {}), cfg
    )  # non-browser client; CSRF still enforced

    with pytest.raises(AuthError) as exc:
        validate_request_origin(_req("POST", {"origin": "https://evil.example"}), cfg)
    assert exc.value.code == "invalid_origin"
    assert exc.value.status_code == 403


def test_cookie_secure_auto_enabled_in_production():
    dev = _settings(environment="development")
    prod = _settings(environment="production")
    assert dev.effective_cookie_secure is False
    assert prod.effective_cookie_secure is True
