"""Centralized FastAPI exception handlers for domain and database errors."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from ..services.exceptions import (
    DuplicateEmailError,
    InactiveAccountError,
    InvalidInputError,
    NotFoundError,
    ServiceError,
)

_HTTP_422_STATUS = getattr(
    status,
    "HTTP_422_UNPROCESSABLE_CONTENT",
    422,
)


def _make_error_handler(status_code: int, *, fixed_detail: str | None = None):
    """Return a FastAPI exception handler producing sanitized JSON errors."""

    def _handler(_request: Request, exc: Exception) -> JSONResponse:
        detail = (
            fixed_detail
            if fixed_detail is not None
            else getattr(exc, "message", None) or "Request failed."
        )
        return JSONResponse(status_code=status_code, content={"detail": detail})

    return _handler


_EXCEPTION_HANDLERS: tuple[tuple[type[Exception], int, str | None], ...] = (
    (InvalidInputError, _HTTP_422_STATUS, None),
    (DuplicateEmailError, status.HTTP_409_CONFLICT, None),
    (NotFoundError, status.HTTP_404_NOT_FOUND, None),
    (InactiveAccountError, status.HTTP_403_FORBIDDEN, None),
    (
        ServiceError,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "An internal service error occurred.",
    ),
    (
        SQLAlchemyError,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "An internal database error occurred.",
    ),
)


def register_exception_handlers(app: FastAPI) -> None:
    """Register sanitized domain and database exception handlers on a FastAPI app."""
    for exc_type, status_code, fixed_detail in _EXCEPTION_HANDLERS:
        app.add_exception_handler(
            exc_type,
            _make_error_handler(status_code, fixed_detail=fixed_detail),
        )
