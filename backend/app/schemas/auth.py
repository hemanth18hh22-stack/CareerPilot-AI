from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..models.auth_identity import AuthProvider
from ..models.user_profile import JobMarket
from .user_profile import (
    UserWithProfileResponse,
    _normalize_job_market,
    _validate_and_normalize_email,
    _validate_full_name,
)

_MIN_PASSWORD_LENGTH = 8
_MAX_PASSWORD_LENGTH = 128


def _validate_login_password_input(value: object) -> str:
    """Validate basic login password input bounds without modifying characters."""
    if not isinstance(value, str):
        raise ValueError("Password must be a string.")
    if "\x00" in value:
        raise ValueError("Password must not contain null bytes.")
    if not value or not value.strip():
        raise ValueError("Password must not be blank.")
    if len(value) > _MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at most {_MAX_PASSWORD_LENGTH} characters."
        )
    return value


def _validate_registration_password_input(value: object) -> str:
    """Validate registration password length and non-blank constraints."""
    password = _validate_login_password_input(value)
    if len(password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {_MIN_PASSWORD_LENGTH} characters."
        )
    return password


class AuthRegisterRequest(BaseModel):
    """Application schema for user registration input."""

    model_config = ConfigDict(extra="forbid")

    email: str
    full_name: str
    password: str = Field(..., repr=False)
    job_market: JobMarket | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _check_email(cls, value: object) -> str:
        return _validate_and_normalize_email(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _check_full_name(cls, value: object) -> str:
        return _validate_full_name(value)

    @field_validator("password", mode="before")
    @classmethod
    def _check_password(cls, value: object) -> str:
        return _validate_registration_password_input(value)

    @field_validator("job_market", mode="before")
    @classmethod
    def _check_job_market(cls, value: object) -> object:
        return _normalize_job_market(value)


class AuthLoginRequest(BaseModel):
    """Application schema for credential login input."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(..., repr=False)

    @field_validator("email", mode="before")
    @classmethod
    def _check_email(cls, value: object) -> str:
        return _validate_and_normalize_email(value)

    @field_validator("password", mode="before")
    @classmethod
    def _check_password(cls, value: object) -> str:
        return _validate_login_password_input(value)


class AuthSessionResponse(BaseModel):
    """Public session metadata excluding token hashes and internal fields."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    expires_at: datetime
    last_seen_at: datetime
    created_at: datetime


class AuthIdentityResponse(BaseModel):
    """Public linked provider summary excluding hashes and provider subjects."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: AuthProvider
    is_primary: bool
    last_login_at: datetime | None = None


class AuthResponse(BaseModel):
    """Public response payload pairing authenticated user/profile with session metadata."""

    model_config = ConfigDict(from_attributes=True)

    user: UserWithProfileResponse
    session: AuthSessionResponse


class AuthLogoutResponse(BaseModel):
    """Public confirmation response returned on logout."""

    status: str = "ok"
    logged_out: bool = True
    revoked_sessions: int = Field(default=1, ge=0)
