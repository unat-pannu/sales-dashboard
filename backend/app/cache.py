from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from cachetools import TTLCache
from fastapi import Request, Response

from .config import settings

_report_cache: TTLCache[str, bytes] = TTLCache(
    maxsize=settings.cache_maxsize,
    ttl=settings.cache_ttl_seconds,
)
_insights_cache: TTLCache[str, bytes] = TTLCache(
    maxsize=settings.cache_maxsize,
    ttl=settings.insights_cache_ttl_seconds,
)


def make_cache_key(endpoint: str, params: dict[str, Any]) -> str:
    """Return deterministic SHA-256 cache key for an endpoint and normalized params."""
    payload = json.dumps(
        {"endpoint": endpoint, "params": params},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def make_etag(body: bytes) -> str:
    """Compute weak/strong ETag from serialized JSON bytes."""
    return f'"{hashlib.sha256(body).hexdigest()[:16]}"'


def clear_caches() -> None:
    """Clear in-process TTL caches (used in tests or after reload)."""
    _report_cache.clear()
    _insights_cache.clear()


def cached_json_response(
    request: Request,
    endpoint: str,
    params: dict[str, Any],
    compute_fn: Callable[[], Any],
    *,
    use_insights_cache: bool = False,
) -> Response:
    """Serve cached JSON with ETag + Cache-Control headers and 304 support."""
    cache = _insights_cache if use_insights_cache else _report_cache
    key = make_cache_key(endpoint, params)
    body = cache.get(key)
    cache_status = "HIT"

    if body is None:
        cache_status = "MISS"
        payload = compute_fn()
        body = json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8")
        cache[key] = body

    etag = make_etag(body)
    headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=300",
        "X-Cache": cache_status,
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)
