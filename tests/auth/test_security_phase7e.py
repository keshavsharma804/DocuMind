"""Phase 7E security tests: CSP header and general API rate limiting."""

from __future__ import annotations

from typing import Any

import pytest
from app.auth.errors import AuthError
from app.auth.security import enforce_rate_limit
from app.core.config import get_settings
from app.main import create_app
from starlette.requests import Request
from starlette.testclient import TestClient


class _FakeRedis:
    """In-memory fixed-window Redis stand-in for rate-limit tests."""

    def __init__(self) -> None:
        self._store: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self._store[key] = self._store.get(key, 0) + 1
        return self._store[key]

    async def expire(self, key: str, seconds: int) -> None:
        return None

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None


def _make_request(app: Any, path: str, method: str = "GET") -> Request:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [],
        "query_string": b"",
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "app": app,
    }
    return Request(scope)


def _app_with_state(*, rate_limit: int = 120):
    settings = get_settings().model_copy(
        update={"general_api_rate_limit_per_minute": rate_limit}
    )
    app = create_app(settings)
    app.state.settings = settings  # type: ignore[attr-defined]
    app.state.redis = _FakeRedis()  # type: ignore[attr-defined]
    return app


def test_csp_header_present_on_api_response():
    app = _app_with_state()
    with TestClient(app) as client:
        resp = client.get("/api/v1/health/live")
        assert resp.status_code == 200
        csp = resp.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "base-uri 'self'" in csp
        assert "https://fonts.googleapis.com" in csp
        assert "https://fonts.gstatic.com" in csp
        assert "unsafe-eval" not in csp


def test_csp_security_headers_present():
    app = _app_with_state()
    with TestClient(app) as client:
        resp = client.get("/api/v1/health/live")
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert resp.headers.get("permissions-policy") is not None


async def test_enforce_rate_limit_blocks_excess_requests():
    app = _app_with_state(rate_limit=3)
    req = _make_request(app, "/api/v1/document-types")

    # First 3 requests should pass
    for _ in range(3):
        await enforce_rate_limit(req, bucket="general_api", limit=3)

    # 4th should raise rate_limited
    with pytest.raises(AuthError) as exc:
        await enforce_rate_limit(req, bucket="general_api", limit=3)
    assert exc.value.code == "rate_limited"
    assert exc.value.status_code == 429


async def test_enforce_rate_limit_degrades_when_redis_unavailable():
    """Rate limiter must not block all traffic when Redis is down."""
    app = _app_with_state(rate_limit=1)
    req = _make_request(app, "/api/v1/document-types")
    app.state.redis = None  # type: ignore[assignment]
    # Passing None for redis should not raise (graceful degradation).
    await enforce_rate_limit(req, bucket="general_api", limit=1)


def test_general_api_rate_limit_excludes_auth_and_health():
    app = _app_with_state(rate_limit=1)
    with TestClient(app) as client:
        # Health endpoints are excluded from general rate limiting
        for _ in range(5):
            resp = client.get("/api/v1/health/live")
            assert resp.status_code == 200, resp.text


def test_unauthenticated_protected_endpoint_returns_401():
    app = _app_with_state()
    with TestClient(app) as client:
        resp = client.get("/api/v1/auth/me")
        assert resp.status_code == 401
