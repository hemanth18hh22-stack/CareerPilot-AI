from fastapi import Depends, FastAPI

from .core.config import Settings, get_settings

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
