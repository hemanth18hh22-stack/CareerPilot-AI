from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..models.user import AccountStatus
from ..models.user_profile import JobMarket

_LOCAL_PART_RE = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

_MIN_GRADUATION_YEAR = 1950
_MAX_GRADUATION_YEAR = 2100
_MAX_WEEKLY_HOURS = Decimal("168.0")
_MAX_LEARNING_BUDGET = Decimal("9999999999.99")


def _validate_and_normalize_email(value: object) -> str:
    """Validate basic RFC syntax and normalize email to trimmed lowercase."""
    if not isinstance(value, str):
        raise ValueError("Email must be a string.")
    normalized = value.strip().lower()
    if not normalized or len(normalized) > 254:
        raise ValueError("Email must be between 1 and 254 characters.")
    if normalized.count("@") != 1:
        raise ValueError("Email must contain a valid '@' domain separator.")
    local_part, domain_part = normalized.split("@", 1)
    if (
        not local_part
        or len(local_part) > 64
        or local_part.startswith(".")
        or local_part.endswith(".")
        or ".." in local_part
        or not _LOCAL_PART_RE.fullmatch(local_part)
    ):
        raise ValueError("Email local part is invalid.")
    if (
        not domain_part
        or len(domain_part) > 253
        or "." not in domain_part
        or domain_part.startswith(".")
        or domain_part.endswith(".")
    ):
        raise ValueError("Email domain is invalid.")
    labels = domain_part.split(".")
    if len(labels[-1]) < 2 or any(not _DOMAIN_LABEL_RE.fullmatch(lbl) for lbl in labels):
        raise ValueError("Email domain labels are invalid.")
    return normalized


def _validate_full_name(value: object) -> str:
    """Trim full_name and enforce 1..150 character length without control characters."""
    if not isinstance(value, str):
        raise ValueError("Full name must be a string.")
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError("Full name must not contain control characters.")
    normalized = value.strip()
    if not normalized:
        raise ValueError("Full name must not be blank.")
    if len(normalized) > 150:
        raise ValueError("Full name must be at most 150 characters.")
    return normalized


def _normalize_optional_text(value: object, *, max_length: int, field_name: str) -> str | None:
    """Trim optional string fields, rejecting control characters and collapsing blanks to None."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} must not contain control characters.")
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters.")
    return normalized


def _normalize_job_market(value: object) -> object:
    """Normalize string job_market input prior to JobMarket enum coercion."""
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _parse_decimal_input(value: object, *, field_name: str) -> Decimal | None:
    """Parse numeric or numeric-string input into a finite Decimal."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{field_name} must be a numeric value.")
    if isinstance(value, Decimal):
        dec = value
    else:
        try:
            dec = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} must be a valid decimal number.") from exc
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite.")
    return dec


def _validate_weekly_hours(value: object) -> Decimal | None:
    """Validate optional weekly_hours within [0, 168] matching NUMERIC(4, 1)."""
    dec = _parse_decimal_input(value, field_name="weekly_hours")
    if dec is None:
        return None
    if dec < Decimal("0") or dec > _MAX_WEEKLY_HOURS:
        raise ValueError("weekly_hours must be between 0 and 168.")
    if int(dec.normalize().as_tuple().exponent) < -1:
        raise ValueError("weekly_hours supports at most 1 decimal place.")
    return dec


def _validate_learning_budget(value: object) -> Decimal | None:
    """Validate optional non-negative learning_budget matching NUMERIC(12, 2)."""
    dec = _parse_decimal_input(value, field_name="learning_budget")
    if dec is None:
        return None
    if dec < Decimal("0") or dec > _MAX_LEARNING_BUDGET:
        raise ValueError("learning_budget must be non-negative and fit NUMERIC(12,2).")
    if int(dec.normalize().as_tuple().exponent) < -2:
        raise ValueError("learning_budget supports at most 2 decimal places.")
    return dec


def _validate_budget_currency(value: object) -> str | None:
    """Normalize optional ISO 4217 currency code to 3 uppercase ASCII letters."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("budget_currency must be a string.")
    normalized = value.strip().upper()
    if not normalized:
        return None
    if not _CURRENCY_RE.fullmatch(normalized):
        raise ValueError("budget_currency must be a 3-letter uppercase currency code.")
    return normalized


def _validate_graduation_year(value: object) -> int | None:
    """Validate optional graduation_year within 1950..2100."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("graduation_year must be an integer.")
    if value < _MIN_GRADUATION_YEAR or value > _MAX_GRADUATION_YEAR:
        raise ValueError(
            f"graduation_year must be between {_MIN_GRADUATION_YEAR} and {_MAX_GRADUATION_YEAR}."
        )
    return value


class UserCreate(BaseModel):
    """Input schema for creating a User with an initial job-market preference."""

    model_config = ConfigDict(extra="forbid")

    email: str
    full_name: str
    job_market: JobMarket | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _check_email(cls, value: object) -> str:
        return _validate_and_normalize_email(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _check_full_name(cls, value: object) -> str:
        return _validate_full_name(value)

    @field_validator("job_market", mode="before")
    @classmethod
    def _check_job_market(cls, value: object) -> object:
        return _normalize_job_market(value)


class _ProfileFieldsMixin(BaseModel):
    """Shared validated optional profile fields for create and update schemas."""

    country: str | None = None
    city: str | None = None
    qualification: str | None = None
    specialization: str | None = None
    graduation_year: int | None = None
    experience_type: str | None = None
    current_role: str | None = None
    weekly_hours: Decimal | None = None
    learning_budget: Decimal | None = None
    budget_currency: str | None = None
    learning_style: str | None = None

    @field_validator("country", "city", "qualification", mode="before")
    @classmethod
    def _check_text_100(cls, value: object, info) -> str | None:
        return _normalize_optional_text(
            value, max_length=100, field_name=info.field_name
        )

    @field_validator("specialization", "current_role", mode="before")
    @classmethod
    def _check_text_150(cls, value: object, info) -> str | None:
        return _normalize_optional_text(
            value, max_length=150, field_name=info.field_name
        )

    @field_validator("experience_type", "learning_style", mode="before")
    @classmethod
    def _check_text_50(cls, value: object, info) -> str | None:
        return _normalize_optional_text(
            value, max_length=50, field_name=info.field_name
        )

    @field_validator("graduation_year", mode="before")
    @classmethod
    def _check_graduation_year(cls, value: object) -> int | None:
        return _validate_graduation_year(value)

    @field_validator("weekly_hours", mode="before")
    @classmethod
    def _check_weekly_hours(cls, value: object) -> Decimal | None:
        return _validate_weekly_hours(value)

    @field_validator("learning_budget", mode="before")
    @classmethod
    def _check_learning_budget(cls, value: object) -> Decimal | None:
        return _validate_learning_budget(value)

    @field_validator("budget_currency", mode="before")
    @classmethod
    def _check_budget_currency(cls, value: object) -> str | None:
        return _validate_budget_currency(value)


class UserProfileCreate(_ProfileFieldsMixin):
    """Input schema for initializing a 1:1 UserProfile record."""

    model_config = ConfigDict(extra="forbid")

    job_market: JobMarket = JobMarket.BOTH

    @field_validator("job_market", mode="before")
    @classmethod
    def _check_job_market(cls, value: object) -> object:
        if value is None:
            raise ValueError("job_market cannot be null.")
        return _normalize_job_market(value)


class UserProfileUpdate(_ProfileFieldsMixin):
    """Input schema for partial profile updates without clearing omitted fields."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    job_market: JobMarket | None = None

    @field_validator("full_name", mode="before")
    @classmethod
    def _check_full_name(cls, value: object) -> str:
        if value is None:
            raise ValueError("full_name cannot be null.")
        return _validate_full_name(value)

    @field_validator("job_market", mode="before")
    @classmethod
    def _check_job_market(cls, value: object) -> object:
        if value is None:
            raise ValueError("job_market cannot be null.")
        return _normalize_job_market(value)

    def to_update_dict(self) -> dict[str, Any]:
        """Return only fields explicitly provided by the caller."""
        return self.model_dump(exclude_unset=True)


class UserResponse(BaseModel):
    """Serialized public representation of a User record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    email_verified: bool
    account_status: AccountStatus
    created_at: datetime
    updated_at: datetime


class UserProfileResponse(BaseModel):
    """Serialized representation of a UserProfile record."""

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    country: str | None = None
    city: str | None = None
    qualification: str | None = None
    specialization: str | None = None
    graduation_year: int | None = None
    experience_type: str | None = None
    current_role: str | None = None
    job_market: JobMarket
    weekly_hours: Decimal | None = None
    learning_budget: Decimal | None = None
    budget_currency: str | None = None
    learning_style: str | None = None


class UserWithProfileResponse(UserResponse):
    """Combined response schema pairing User identity fields with UserProfile."""

    profile: UserProfileResponse | None = Field(default=None)
