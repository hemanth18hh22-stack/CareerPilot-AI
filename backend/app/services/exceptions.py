"""HTTP-independent domain exceptions for CareerPilot AI backend services."""


class ServiceError(Exception):
    """Base exception raised by application service operations."""

    default_message = "A service error occurred."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidInputError(ServiceError):
    """Raised when input data fails domain or business validation."""

    default_message = "Invalid input provided."


class DuplicateEmailError(ServiceError):
    """Raised when attempting to register or assign an email that already exists."""

    default_message = "An account with this email already exists."


class NotFoundError(ServiceError):
    """Raised when a requested domain resource cannot be found."""

    default_message = "Requested resource was not found."


class UserNotFoundError(NotFoundError):
    """Raised when a target user record does not exist."""

    default_message = "User was not found."


class InactiveAccountError(ServiceError):
    """Raised when an operation is attempted for an inactive or suspended user."""

    default_message = "User account is not active."
