"""Pydantic input and output schemas for CareerPilot AI domain modules."""

from .auth import (
    AuthIdentityResponse,
    AuthLoginRequest,
    AuthLogoutResponse,
    AuthRegisterRequest,
    AuthResponse,
    AuthSessionResponse,
)
from .skills_roles import (
    CareerRoleDetailResponse,
    CareerRoleSkillResponse,
    CareerRoleSummaryResponse,
    SkillResponse,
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
    "CareerRoleDetailResponse",
    "CareerRoleSkillResponse",
    "CareerRoleSummaryResponse",
    "SkillResponse",
    "UserCreate",
    "UserProfileCreate",
    "UserProfileResponse",
    "UserProfileUpdate",
    "UserResponse",
    "UserWithProfileResponse",
]
