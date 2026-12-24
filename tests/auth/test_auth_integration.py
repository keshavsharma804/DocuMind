"""Live PostgreSQL + Redis integration tests for Phase 7 Milestone A auth & isolation."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.db import create_engine
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]


def _client():
    return TestClient(
        create_app(
            get_settings().model_copy(update={"auth_rate_limit_per_minute": 200})
        )
    )


def test_register_login_logout_fixation_csrf_and_cookies():
    email = f"auth-{uuid4().hex[:10]}@example.test"
    password = "StrongPassword!2026"

    with _client() as client:
        # Public health & document-types remain accessible unauthenticated.
        assert client.get("/api/v1/health/live").status_code == 200
        assert client.get("/api/v1/document-types").status_code == 200

        # Protected endpoints return 401 when unauthenticated.
        fake_pid = str(uuid4())
        for method, path in [
            ("GET", "/api/v1/auth/me"),
            ("GET", "/api/v1/projects"),
            ("POST", "/api/v1/projects"),
            ("GET", f"/api/v1/projects/{fake_pid}/sources"),
            ("GET", f"/api/v1/projects/{fake_pid}/plans"),
            ("GET", f"/api/v1/projects/{fake_pid}/generations"),
            ("GET", f"/api/v1/projects/{fake_pid}/documents"),
            ("POST", f"/api/v1/projects/{fake_pid}/retrieval/query"),
            ("GET", f"/api/v1/projects/{fake_pid}/knowledge/entities"),
            ("GET", f"/api/v1/projects/{fake_pid}/traceability"),
            ("GET", f"/api/v1/projects/{fake_pid}/consistency/findings"),
            ("GET", f"/api/v1/projects/{fake_pid}/changes"),
            ("GET", f"/api/v1/projects/{fake_pid}/impact/reports"),
            ("GET", f"/api/v1/projects/{fake_pid}/proposals"),
        ]:
            resp = client.request(method, path)
            assert resp.status_code == 401, (
                f"{method} {path} returned {resp.status_code}"
            )

        # Register user A.
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "display_name": "Alice"},
        )
        assert reg.status_code == 201, reg.text
        set_cookies = reg.headers.get_list("set-cookie")
        assert any(
            "dm_session=" in c
            and "httponly" in c.lower()
            and "samesite=lax" in c.lower()
            for c in set_cookies
        )
        first_session = client.cookies.get("dm_session")
        csrf_1 = reg.json()["csrf_token"]
        assert first_session

        # Duplicate email rejected with 409.
        dup = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "display_name": "Alice2"},
        )
        assert dup.status_code == 409

        # Cookie mutation without CSRF header is blocked with 403.
        no_csrf = client.post("/api/v1/projects", json={"name": "No CSRF"})
        assert no_csrf.status_code == 403

        # Cookie mutation with foreign Origin is blocked with 403.
        bad_origin = client.post(
            "/api/v1/projects",
            json={"name": "Evil Origin"},
            headers={"X-CSRF-Token": csrf_1, "Origin": "https://evil.example"},
        )
        assert bad_origin.status_code == 403

        # Security headers are present.
        assert no_csrf.headers.get("X-Frame-Options") == "DENY"
        assert no_csrf.headers.get("X-Content-Type-Options") == "nosniff"
        assert (
            no_csrf.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        )

        # Session fixation protection: login rotates session token and revokes old one.
        login = client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        assert login.status_code == 200
        second_session = client.cookies.get("dm_session")
        csrf_2 = login.json()["csrf_token"]
        assert second_session != first_session

        # Old session token is revoked (using Bearer header to test exact token).
        old_me = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {first_session}"}
        )
        assert old_me.status_code == 401

        # New session works for /me and creating a project with matching CSRF token.
        assert client.get("/api/v1/auth/me").status_code == 200
        proj = client.post(
            "/api/v1/projects",
            json={"name": "Alice Project"},
            headers={"X-CSRF-Token": csrf_2},
        )
        assert proj.status_code == 201, proj.text

        # Logout revokes current session.
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401


def test_cross_user_project_isolation_returns_404():
    with _client() as client_a, _client() as client_b:
        reg_a = client_a.post(
            "/api/v1/auth/register",
            json={
                "email": f"a-{uuid4().hex[:8]}@example.test",
                "password": "StrongPassword!A",
                "display_name": "Alice",
            },
        )
        reg_b = client_b.post(
            "/api/v1/auth/register",
            json={
                "email": f"b-{uuid4().hex[:8]}@example.test",
                "password": "StrongPassword!B",
                "display_name": "Bob",
            },
        )
        assert reg_a.status_code == 201 and reg_b.status_code == 201
        client_a.headers["X-CSRF-Token"] = reg_a.json()["csrf_token"]
        client_b.headers["X-CSRF-Token"] = reg_b.json()["csrf_token"]

        proj_a = client_a.post(
            "/api/v1/projects", json={"name": "Alice Secret"}
        ).json()["project_id"]

        # Bob cannot read, modify, delete, or access ANY Phase 2-6 sub-resource of Alice's project.
        for method, path in [
            ("GET", f"/api/v1/projects/{proj_a}"),
            ("PATCH", f"/api/v1/projects/{proj_a}"),
            ("DELETE", f"/api/v1/projects/{proj_a}"),
            ("GET", f"/api/v1/projects/{proj_a}/sources"),
            ("GET", f"/api/v1/projects/{proj_a}/plans"),
            ("GET", f"/api/v1/projects/{proj_a}/generations"),
            ("GET", f"/api/v1/projects/{proj_a}/documents"),
            ("GET", f"/api/v1/projects/{proj_a}/knowledge/entities"),
            ("GET", f"/api/v1/projects/{proj_a}/traceability"),
            ("GET", f"/api/v1/projects/{proj_a}/consistency/findings"),
            ("GET", f"/api/v1/projects/{proj_a}/changes"),
            ("GET", f"/api/v1/projects/{proj_a}/impact/reports"),
            ("GET", f"/api/v1/projects/{proj_a}/proposals"),
        ]:
            resp = client_b.request(
                method,
                path,
                json={"name": "Hijack"} if method == "PATCH" else None,
            )
            assert resp.status_code == 404, (
                f"Expected 404 for {method} {path}, got {resp.status_code}"
            )

        # Cleanup Alice's project
        assert client_a.delete(f"/api/v1/projects/{proj_a}").status_code == 204


async def test_legacy_unowned_project_is_preserved_and_inaccessible():
    legacy_id = uuid4()
    engine = create_engine(get_settings())
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO projects (id, owner_id, name, description, is_legacy, archived) "
                    "VALUES (:id, NULL, 'Legacy Preserved', 'Pre-Phase-7', true, false)"
                ),
                {"id": legacy_id},
            )
        with _client() as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"new-{uuid4().hex[:8]}@example.test",
                    "password": "StrongPassword!New",
                    "display_name": "NewUser",
                },
            )
            assert reg.status_code == 201
            # Legacy project must NOT appear in list or be accessible.
            listed = client.get("/api/v1/projects").json()["items"]
            assert all(p["project_id"] != str(legacy_id) for p in listed)
            assert client.get(f"/api/v1/projects/{legacy_id}").status_code == 404
            assert (
                client.get(f"/api/v1/projects/{legacy_id}/sources").status_code == 404
            )
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM projects WHERE id = :id"), {"id": legacy_id}
            )
        await engine.dispose()
