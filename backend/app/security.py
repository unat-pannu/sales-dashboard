import secrets

from fastapi import Header, HTTPException

from .config import settings


def require_access_key(
    x_access_key: str | None = Header(default=None, alias="X-Access-Key"),
) -> None:
    """Enforce shared access key on all /api/* routes except /health."""
    expected = settings.access_key
    if not expected or not x_access_key or not secrets.compare_digest(x_access_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing access key")
