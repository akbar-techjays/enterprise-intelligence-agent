from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def index_ready() -> bool:
    """True when Postgres is reachable and has indexed chunks."""
    try:
        with get_engine().connect() as conn:
            return bool(conn.execute(text("SELECT EXISTS (SELECT 1 FROM document_chunks)")).scalar())
    except Exception:
        return False
