"""Database-backed auth, session lifecycle, and user-owned project services."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.auth.models import AuthSession, Project, User
from app.auth.schemas import (
    LoginRequest,
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
    RegisterRequest,
    UserResponse,
)
from app.auth.security import (
    dummy_verify,
    generate_token,
    hash_password,
    hash_token,
    needs_rehash,
    verify_password,
)
from app.core.config import Settings


def _now() -> datetime:
    return datetime.now(UTC)


def user_response(user: User) -> UserResponse:
    return UserResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        created_at=user.created_at,
    )


def project_response(project: Project) -> ProjectResponse:
    return ProjectResponse(
        project_id=project.id,
        name=project.name,
        description=project.description,
        archived=project.archived,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def _revoke_token_if_present(session: AsyncSession, raw_token: str | None) -> None:
    if not raw_token:
        return
    digest = hash_token(raw_token)
    existing = (
        await session.execute(select(AuthSession).where(AuthSession.token_hash == digest))
    ).scalar_one_or_none()
    if existing is not None and existing.revoked_at is None:
        existing.revoked_at = _now()


async def _create_session(
    session: AsyncSession, user: User, settings: Settings
) -> tuple[str, str, datetime]:
    raw_session = generate_token()
    raw_csrf = generate_token()
    now = _now()
    expires_at = now + timedelta(hours=settings.session_ttl_hours)
    session.add(
        AuthSession(
            id=uuid4(),
            user_id=user.id,
            token_hash=hash_token(raw_session),
            csrf_token_hash=hash_token(raw_csrf),
            expires_at=expires_at,
            last_seen_at=now,
            created_at=now,
        )
    )
    return raw_session, raw_csrf, expires_at


async def register_user(
    session: AsyncSession,
    request: RegisterRequest,
    settings: Settings,
    *,
    prior_session_token: str | None = None,
) -> tuple[User, str, str, datetime]:
    await _revoke_token_if_present(session, prior_session_token)
    user = User(
        id=uuid4(),
        email=request.email,
        password_hash=hash_password(request.password),
        display_name=request.display_name,
        is_active=True,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise AuthError("email_already_registered", "Email is already registered.", 409) from exc

    raw_session, raw_csrf, expires_at = await _create_session(session, user, settings)
    await session.commit()
    await session.refresh(user)
    return user, raw_session, raw_csrf, expires_at


async def login_user(
    session: AsyncSession,
    request: LoginRequest,
    settings: Settings,
    *,
    prior_session_token: str | None = None,
) -> tuple[User, str, str, datetime]:
    user = (
        await session.execute(select(User).where(User.email == request.email))
    ).scalar_one_or_none()
    if user is None:
        dummy_verify(request.password)
        raise AuthError("invalid_credentials", "Invalid email or password.", 401)
    if not verify_password(request.password, user.password_hash):
        raise AuthError("invalid_credentials", "Invalid email or password.", 401)
    if not user.is_active:
        raise AuthError("account_disabled", "Account is disabled.", 403)

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(request.password)

    # Session fixation protection: always revoke prior token and issue fresh session + CSRF.
    await _revoke_token_if_present(session, prior_session_token)
    raw_session, raw_csrf, expires_at = await _create_session(session, user, settings)
    await session.commit()
    await session.refresh(user)
    return user, raw_session, raw_csrf, expires_at


async def logout_session(session: AsyncSession, raw_token: str | None) -> None:
    await _revoke_token_if_present(session, raw_token)
    await session.commit()


# --- Project CRUD (strictly user-owned, never exposes legacy rows) ---


async def create_project(
    session: AsyncSession, owner: User, request: ProjectCreateRequest
) -> ProjectResponse:
    now = _now()
    project = Project(
        id=uuid4(),
        owner_id=owner.id,
        name=request.name,
        description=request.description,
        is_legacy=False,
        archived=False,
        created_at=now,
        updated_at=now,
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project_response(project)


async def list_projects(
    session: AsyncSession,
    owner: User,
    *,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ProjectListResponse:
    filters = [
        Project.owner_id == owner.id,
        Project.is_legacy.is_(False),
    ]
    if not include_archived:
        filters.append(Project.archived.is_(False))
    total = int((await session.scalar(select(func.count(Project.id)).where(*filters))) or 0)
    rows = (
        (
            await session.execute(
                select(Project)
                .where(*filters)
                .order_by(Project.updated_at.desc(), Project.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return ProjectListResponse(items=[project_response(r) for r in rows], total=total)


async def get_owned_project(
    session: AsyncSession, owner: User, project_id: UUID
) -> ProjectResponse:
    row = (
        await session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.owner_id == owner.id,
                Project.is_legacy.is_(False),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("project_not_found", "Project not found.", 404)
    return project_response(row)


async def update_owned_project(
    session: AsyncSession, owner: User, project_id: UUID, request: ProjectUpdateRequest
) -> ProjectResponse:
    row = (
        await session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.owner_id == owner.id,
                Project.is_legacy.is_(False),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("project_not_found", "Project not found.", 404)
    if request.name is not None:
        row.name = request.name.strip()
    if request.description is not None:
        row.description = request.description
    if request.archived is not None:
        row.archived = request.archived
    row.updated_at = _now()
    await session.commit()
    await session.refresh(row)
    return project_response(row)


async def delete_owned_project(session: AsyncSession, owner: User, project_id: UUID) -> None:
    row = (
        await session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.owner_id == owner.id,
                Project.is_legacy.is_(False),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("project_not_found", "Project not found.", 404)
    await session.delete(row)
    await session.commit()
