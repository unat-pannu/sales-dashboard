from collections.abc import Iterator

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import settings

_engine: Engine | None = None


def get_engine() -> Engine | None:
    """Create the engine lazily so the API can start (and /health can answer) even if the DB is down."""
    global _engine
    if _engine is None and settings.database_url:
        connect_args: dict = {}
        if settings.db_ssl:
            connect_args["ssl"] = {"ca": settings.db_ssl_ca} if settings.db_ssl_ca else {}
        _engine = create_engine(
            settings.database_url,
            pool_size=3,
            max_overflow=2,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args=connect_args,
        )
    return _engine


def set_engine(engine: Engine | None) -> None:
    """Override the module engine (primarily for tests)."""
    global _engine
    _engine = engine


def require_engine() -> Engine:
    """Return the configured engine or raise 503 if DATABASE_URL is unset."""
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return engine


def get_conn() -> Iterator[Connection]:
    """FastAPI dependency yielding a SQLAlchemy connection."""
    engine = require_engine()
    with engine.connect() as conn:
        yield conn


def db_ok() -> str:
    engine = get_engine()
    if engine is None:
        return "not_configured"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception:  # noqa: BLE001  (health must never raise)
        return "error"
