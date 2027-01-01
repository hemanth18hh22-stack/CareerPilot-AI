"""Internal pre-auth user and profile API routes for isolated testing."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, FastAPI, status
from sqlalchemy.orm import Session

from ...core.exception_handlers import register_exception_handlers
from ...database import get_db
from ...models.user import User
from ...schemas.user_profile import (
    UserCreate,
    UserProfileUpdate,
    UserWithProfileResponse,
)
from ...services.user_service import (
    create_user_with_profile,
    get_user_with_profile,
    update_user_profile,
)

router = APIRouter(
    prefix="/api/v1/users",
    tags=["Users (Internal)"],
)


@router.post(
    "",
    response_model=UserWithProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user_endpoint(
    payload: UserCreate,
    db: Session = Depends(get_db),
) -> User:
    """Create a user and linked 1:1 profile using configured job-market defaults."""
    return create_user_with_profile(
        db,
        email=payload.email,
        full_name=payload.full_name,
        job_market=payload.job_market,
        commit=True,
    )


@router.get(
    "/{user_id}",
    response_model=UserWithProfileResponse,
    status_code=status.HTTP_200_OK,
)
def get_user_endpoint(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> User:
    """Fetch an active user and nested profile by user ID."""
    return get_user_with_profile(
        db,
        user_id=user_id,
        active_only=True,
    )


@router.patch(
    "/{user_id}/profile",
    response_model=UserWithProfileResponse,
    status_code=status.HTTP_200_OK,
)
def update_user_profile_endpoint(
    user_id: uuid.UUID,
    payload: UserProfileUpdate,
    db: Session = Depends(get_db),
) -> User:
    """Apply validated partial updates to an active user's name and profile."""
    return update_user_profile(
        db,
        user_id=user_id,
        updates=payload,
        active_only=True,
        commit=True,
    )


def create_internal_users_app() -> FastAPI:
    """Create an isolated FastAPI app exposing internal user routes for local tests."""
    isolated_app = FastAPI(
        title="CareerPilot AI Internal Users API",
        version="0.1.0",
    )
    register_exception_handlers(isolated_app)
    isolated_app.include_router(router)
    return isolated_app
