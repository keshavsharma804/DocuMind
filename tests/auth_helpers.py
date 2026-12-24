"""Shared authenticated test-user and owned-project helpers for integration tests."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient


def register_and_login(
    client: TestClient,
    *,
    email: str | None = None,
    password: str = "StrongTestPass!2026",
    display_name: str = "Test User",
) -> dict[str, str]:
    """Register a fresh user on ``client`` and attach its CSRF header for mutations."""
    addr = email or f"user-{uuid4().hex[:12]}@example.test"
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": addr, "password": password, "display_name": display_name},
    )
    assert resp.status_code == 201, resp.text
    csrf = resp.json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf
    return {
        "email": addr,
        "password": password,
        "csrf_token": csrf,
        "user_id": resp.json()["user"]["user_id"],
    }


def create_owned_project(client: TestClient, name: str | None = None) -> str:
    """Create a project owned by the currently authenticated user on ``client``."""
    resp = client.post(
        "/api/v1/projects",
        json={
            "name": name or f"Test Project {uuid4().hex[:8]}",
            "description": "Integration test",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["project_id"]
