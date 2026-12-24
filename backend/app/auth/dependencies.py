"""FastAPI authentication and project-ownership authorization dependencies."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.auth.models import AuthSession, Project, User
from app.auth.security import hash_token, tokens_match, validate_request_origin
from app.core.config import Settings
from app.db import get_session

_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _extract_token(request: Request, settings: Settings) -> tuple[str | None, bool]:
    """Return ``(raw_token, from_cookie)``."""
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token, False
    cookie_token = request.cookies.get(settings.session_cookie_name)
    if cookie_token:
        return cookie_token, True
    return None, False


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> User:
    settings: Settings = request.app.state.settings
    raw_token, from_cookie = _extract_token(request, settings)
    if not raw_token:
        raise AuthError("authentication_required", "Authentication required.", 401)

    now = datetime.now(UTC)
    token_digest = hash_token(raw_token)
    row = (
        await session.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == token_digest)
        )
    ).first()
    if row is None:
        raise AuthError("invalid_session", "Session is invalid or expired.", 401)

    auth_session, user = row
    if auth_session.revoked_at is not None or auth_session.expires_at <= now:
        raise AuthError("invalid_session", "Session is invalid or expired.", 401)
    if not user.is_active:
        raise AuthError("account_disabled", "Account is disabled.", 403)

    # Cookie-authenticated mutations must pass Origin + CSRF double-submit verification.
    if from_cookie and request.method.upper() in _STATE_CHANGING_METHODS:
        validate_request_origin(request, settings)
        csrf_header = request.headers.get(settings.csrf_header_name) or ""
        csrf_cookie = request.cookies.get(settings.csrf_cookie_name) or ""
        if (
            not csrf_header
            or not csrf_cookie
            or not tokens_match(auth_session.csrf_token_hash, csrf_header)
            or not tokens_match(auth_session.csrf_token_hash, csrf_cookie)
        ):
            raise AuthError("csrf_validation_failed", "Invalid or missing CSRF token.", 403)

    request.state.user_id = str(user.id)
    request.state.session_id = str(auth_session.id)
    return user


async def require_project_owner(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Project:
    """Enforce authenticated ownership on every project-scoped route.

    Returns 404 for missing, cross-user, OR legacy (``is_legacy=True, owner_id=NULL``)
    projects so callers cannot enumerate other users' or legacy project IDs.
    """
    project = (
        await session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.owner_id == current_user.id,
                Project.is_legacy.is_(False),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise AuthError("project_not_found", "Project not found.", 404)
    return project
