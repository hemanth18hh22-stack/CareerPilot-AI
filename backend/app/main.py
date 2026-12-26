from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .core.config import Settings, get_settings
from .database import get_db, verify_database_connection

settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
)


@app.get("/api/v1/health", tags=["Health"])
def health_check(
    current_settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Return basic application health and API version information."""
    return {
        "application": current_settings.APP_NAME,
        "status": "ok",
        "api_version": current_settings.API_VERSION,
    }


@app.get("/api/v1/health/db", tags=["Health"])
def database_health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    """Verify database connectivity with SELECT 1 without exposing credentials."""
    try:
        connected = verify_database_connection(db)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection check failed.",
        ) from exc

    if not connected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection check failed.",
        )

    return {
        "status": "ok",
        "database": "connected",
    }
