"""Pydantic input and output schemas for CareerPilot AI domain modules."""

from .auth import (
    AuthIdentityResponse,
    AuthLoginRequest,
    AuthLogoutResponse,
    AuthRegisterRequest,
    AuthResponse,
    AuthSessionResponse,
)
from .user_profile import (
    UserCreate,
    UserProfileCreate,
    UserProfileResponse,
    UserProfileUpdate,
    UserResponse,
    UserWithProfileResponse,
)

__all__ = [
    "AuthIdentityResponse",
    "AuthLoginRequest",
    "AuthLogoutResponse",
    "AuthRegisterRequest",
    "AuthResponse",
    "AuthSessionResponse",
    "UserCreate",
    "UserProfileCreate",
    "UserProfileResponse",
    "UserProfileUpdate",
    "UserResponse",
    "UserWithProfileResponse",
]
