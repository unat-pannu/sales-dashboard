from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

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
