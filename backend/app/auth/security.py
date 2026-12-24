"""Argon2id password hashing, opaque token hashing, CSRF/Origin checks, and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request, Response

from app.auth.errors import AuthError
from app.core.config import Settings

_HASHER = PasswordHasher()
_DUMMY_HASH = _HASHER.hash("documind-constant-time-dummy-password-never-used")
_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bool(_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify(password: str) -> None:
    """Equalize timing when email does not exist during login."""
    try:
        _HASHER.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


def needs_rehash(password_hash: str) -> bool:
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except Exception:
        return False


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def tokens_match(expected_hash: str, raw_token: str) -> bool:
    actual_hash = hash_token(raw_token)
    return hmac.compare_digest(expected_hash, actual_hash)


def _normalize_origin(value: str) -> str:
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def validate_request_origin(request: Request, settings: Settings) -> None:
    """Validate Origin/Referer against configured CORS origins on cookie mutations."""
    if request.method.upper() not in _STATE_CHANGING_METHODS:
        return
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate = origin or (referer if referer else None)
    if not candidate:
        # Same-origin non-browser clients (e.g. curl/TestClient) may omit Origin;
        # CSRF double-submit header still protects cookie-based mutations.
        return
    allowed = {_normalize_origin(o) for o in settings.cors_origins if o}
    if not allowed:
        return
    normalized = _normalize_origin(candidate)
    if normalized not in allowed:
        raise AuthError("invalid_origin", "Request origin is not allowed.", 403)


def set_auth_cookies(
    response: Response,
    *,
    session_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    max_age = settings.session_ttl_hours * 3600
    secure = settings.effective_cookie_secure
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")


async def enforce_rate_limit(
    request: Request,
    *,
    bucket: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    """Redis-backed fixed-window rate limiter; degrades gracefully if Redis is unavailable."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return
    client_host = request.client.host if request.client else "unknown"
    key = f"dm:rl:{bucket}:{client_host}"
    try:
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > limit:
            raise AuthError(
                "rate_limited",
                "Too many requests. Please wait before trying again.",
                429,
            )
    except AuthError:
        raise
    except Exception:
        # Never lock out all users if Redis momentarily blips.
        return
