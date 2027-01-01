from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from ..core.config import get_settings
from ..models.user import AccountStatus, User
from ..models.user_profile import JobMarket, UserProfile
from ..schemas.user_profile import UserCreate, UserProfileCreate, UserProfileUpdate
from .exceptions import (
    DuplicateEmailError,
    InactiveAccountError,
    InvalidInputError,
    UserNotFoundError,
)

_ALLOWED_JOB_MARKETS = {member.value for member in JobMarket}


def _is_duplicate_email_integrity_error(exc: IntegrityError) -> bool:
    """Return True when a DB IntegrityError comes from the unique users.email index."""
    detail = str(getattr(exc, "orig", exc)).lower()
    return "uq_users_email" in detail or "users.email" in detail


def _format_validation_error(exc: ValidationError) -> str:
    """Extract concise human-readable messages from Pydantic ValidationError."""
    messages = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ()))
        msg = err.get("msg", "Invalid value")
        messages.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(messages) or "Invalid input provided."


def resolve_job_market(job_market: JobMarket | str | None = None) -> str:
    """Normalize and resolve a job-market preference, falling back to app config."""
    if job_market is None:
        return get_settings().DEFAULT_JOB_MARKET_PREFERENCE
    if isinstance(job_market, JobMarket):
        return job_market.value
    if isinstance(job_market, str):
        normalized = job_market.strip().lower()
        if normalized in _ALLOWED_JOB_MARKETS:
            return normalized
        raise InvalidInputError(
            f"Unsupported job_market {job_market!r}; expected one of: india, global, both."
        )
    raise InvalidInputError("job_market must be a string or JobMarket value.")


def create_user_with_profile(
    db: Session,
    *,
    email: str,
    full_name: str,
    job_market: JobMarket | str | None = None,
    profile: UserProfileCreate | None = None,
    commit: bool = False,
) -> User:
    """Create a User and linked 1:1 UserProfile atomically.

    When ``commit=False`` (default), changes are flushed so the caller retains
    transaction ownership (e.g., to attach AuthIdentity/AuthSession atomically).
    When ``commit=True``, this function commits on success and rolls back on failure.
    """
    try:
        user_payload = UserCreate(
            email=email,
            full_name=full_name,
            job_market=resolve_job_market(job_market)
            if job_market is not None
            else None,
        )
    except ValidationError as exc:
        raise InvalidInputError(_format_validation_error(exc)) from exc

    if user_payload.job_market is not None:
        resolved_market = user_payload.job_market.value
    elif profile is not None and "job_market" in profile.model_fields_set:
        resolved_market = profile.job_market.value
    else:
        resolved_market = resolve_job_market(None)

    existing_id = db.scalar(
        select(User.id).where(func.lower(User.email) == user_payload.email)
    )
    if existing_id is not None:
        raise DuplicateEmailError()

    user = User(
        email=user_payload.email,
        full_name=user_payload.full_name,
        email_verified=False,
        account_status=AccountStatus.ACTIVE.value,
    )
    profile_kwargs: dict[str, Any] = {}
    if profile is not None:
        profile_kwargs = profile.model_dump(exclude={"job_market"})
    user_profile = UserProfile(
        user=user,
        job_market=resolved_market,
        **profile_kwargs,
    )
    db.add_all([user, user_profile])

    try:
        db.flush()
        if commit:
            db.commit()
    except IntegrityError as exc:
        if commit:
            db.rollback()
        if _is_duplicate_email_integrity_error(exc):
            raise DuplicateEmailError() from exc
        raise
    except SQLAlchemyError:
        if commit:
            db.rollback()
        raise

    return user


def get_user_with_profile(
    db: Session,
    *,
    user_id: uuid.UUID,
    active_only: bool = True,
) -> User:
    """Fetch a User with its UserProfile, optionally requiring an active account."""
    user = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.id == user_id)
    )
    if user is None:
        raise UserNotFoundError()
    if active_only and user.account_status != AccountStatus.ACTIVE.value:
        raise InactiveAccountError()
    return user


def update_user_profile(
    db: Session,
    *,
    user_id: uuid.UUID,
    updates: UserProfileUpdate | dict[str, Any],
    active_only: bool = True,
    commit: bool = True,
) -> User:
    """Apply validated partial updates to User.full_name and UserProfile fields.

    Omitted fields are preserved unchanged. Updating ``job_market`` never alters
    historical recommendations, skill gap analyses, or learning paths.
    """
    if isinstance(updates, UserProfileUpdate):
        validated_updates = updates
    elif isinstance(updates, dict):
        try:
            validated_updates = UserProfileUpdate(**updates)
        except ValidationError as exc:
            raise InvalidInputError(_format_validation_error(exc)) from exc
    else:
        raise InvalidInputError("updates must be a UserProfileUpdate or dict.")

    user = get_user_with_profile(db, user_id=user_id, active_only=active_only)
    update_fields = validated_updates.to_update_dict()

    if "full_name" in update_fields:
        user.full_name = update_fields.pop("full_name")

    if update_fields:
        if user.profile is None:
            user.profile = UserProfile(
                user=user,
                job_market=resolve_job_market(None),
            )
        for field_name, field_value in update_fields.items():
            if field_name == "job_market" and isinstance(field_value, JobMarket):
                setattr(user.profile, field_name, field_value.value)
            else:
                setattr(user.profile, field_name, field_value)

    try:
        db.flush()
        if commit:
            db.commit()
    except SQLAlchemyError:
        if commit:
            db.rollback()
        raise

    return user
