"""Strict Pydantic schemas for Phase 7 auth and projects."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1] or len(cleaned) < 5:
        raise ValueError("Enter a valid email address.")
    return cleaned


class RegisterRequest(StrictModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=10, max_length=200)
    display_name: str = Field(min_length=1, max_length=160)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("display_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Display name cannot be blank.")
        return s


class LoginRequest(StrictModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)


class UserResponse(StrictModel):
    user_id: UUID
    email: str
    display_name: str
    is_active: bool
    created_at: datetime


class AuthResponse(StrictModel):
    user: UserResponse
    csrf_token: str
    expires_at: datetime


class ProjectCreateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Project name cannot be blank.")
        return s


class ProjectUpdateRequest(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    archived: bool | None = None


class ProjectResponse(StrictModel):
    project_id: UUID
    name: str
    description: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(StrictModel):
    items: list[ProjectResponse]
    total: int
