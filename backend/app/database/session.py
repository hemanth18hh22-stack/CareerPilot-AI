from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import get_settings


def normalize_database_url(database_url: str) -> str:
    """Normalize PostgreSQL URLs to use the psycopg v3 SQLAlchemy driver."""
    normalized = database_url.strip()
    if not normalized:
        raise ValueError("DATABASE_URL must not be empty.")
    if normalized.startswith("postgres://"):
        return "postgresql+psycopg://" + normalized.removeprefix("postgres://")
    if normalized.startswith("postgresql://"):
        return "postgresql+psycopg://" + normalized.removeprefix("postgresql://")
    return normalized


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine from explicit or configured DATABASE_URL."""
    raw_url = database_url if database_url is not None else get_settings().DATABASE_URL
    if not raw_url or not raw_url.strip():
        raise ValueError("DATABASE_URL is not configured.")
    return create_engine(
        normalize_database_url(raw_url),
        pool_pre_ping=True,
    )


@lru_cache
def get_engine() -> Engine:
    """Return the cached application SQLAlchemy engine."""
    return create_db_engine()


def get_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    """Return a SQLAlchemy sessionmaker bound to the provided or default engine."""
    target_engine = engine if engine is not None else get_engine()
    return sessionmaker(
        bind=target_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and ensure it is always closed after use."""
    session_local = get_session_factory()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


def verify_database_connection(db: Session | None = None) -> bool:
    """Verify database connectivity by executing SELECT 1."""
    if db is not None:
        result = db.execute(text("SELECT 1")).scalar_one()
        return result == 1

    session_local = get_session_factory()
    session = session_local()
    try:
        result = session.execute(text("SELECT 1")).scalar_one()
        return result == 1
    finally:
        session.close()
