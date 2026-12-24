"""Authentication API routes: register, login, logout, me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.dependencies import _extract_token, get_current_user
from app.auth.models import User
from app.auth.schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from app.auth.security import (
    clear_auth_cookies,
    enforce_rate_limit,
    set_auth_cookies,
    validate_request_origin,
)
from app.core.config import Settings
from app.db import get_session

router = APIRouter(prefix="/auth", tags=["auth"])


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthResponse:
    settings = _settings(request)
    validate_request_origin(request, settings)
    await enforce_rate_limit(
        request, bucket="auth_register", limit=settings.auth_rate_limit_per_minute
    )
    prior_token = request.cookies.get(settings.session_cookie_name)
    user, raw_session, raw_csrf, expires_at = await service.register_user(
        session, payload, settings, prior_session_token=prior_token
    )
    set_auth_cookies(response, session_token=raw_session, csrf_token=raw_csrf, settings=settings)
    return AuthResponse(
        user=service.user_response(user),
        csrf_token=raw_csrf,
        expires_at=expires_at,
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthResponse:
    settings = _settings(request)
    validate_request_origin(request, settings)
    await enforce_rate_limit(
        request, bucket="auth_login", limit=settings.auth_rate_limit_per_minute
    )
    prior_token = request.cookies.get(settings.session_cookie_name)
    user, raw_session, raw_csrf, expires_at = await service.login_user(
        session, payload, settings, prior_session_token=prior_token
    )
    set_auth_cookies(response, session_token=raw_session, csrf_token=raw_csrf, settings=settings)
    return AuthResponse(
        user=service.user_response(user),
        csrf_token=raw_csrf,
        expires_at=expires_at,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> Response:
    settings = _settings(request)
    raw_token, _from_cookie = _extract_token(request, settings)
    await service.logout_session(session, raw_token)
    clear_auth_cookies(response, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return service.user_response(current_user)
