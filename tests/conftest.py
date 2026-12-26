import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Ensure cached settings and DB engine are reset before and after each test."""
    from app.core.config import get_settings
    from app.database.session import get_engine

    get_engine.cache_clear()
    get_settings.cache_clear()
    yield
    get_engine.cache_clear()
    get_settings.cache_clear()
