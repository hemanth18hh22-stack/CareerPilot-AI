"""Application service layer and HTTP-independent domain exceptions."""

from .exceptions import (
    DuplicateEmailError,
    InactiveAccountError,
    InvalidInputError,
    NotFoundError,
    ServiceError,
    UserNotFoundError,
)

__all__ = [
    "DuplicateEmailError",
    "InactiveAccountError",
    "InvalidInputError",
    "NotFoundError",
    "ServiceError",
    "UserNotFoundError",
]
