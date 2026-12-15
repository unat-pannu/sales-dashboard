from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .cache import _report_cache, make_cache_key
from .config import settings
from .db import db_ok, get_engine
from .reports import breakdown as breakdown_report
from .reports import filters as filters_report
from .reports import kpis as kpis_report
from .reports import trend as trend_report
from .routers import (
    breakdown,
    export,
    filters,
    heatmap,
    insights,
    kpis,
    records,
    top_items,
    trend,
)
from .security import require_access_key
from .services.filters import SalesFilters
from .services.rate_limit import limiter

logger = logging.getLogger("sales_api")


def warm_default_caches() -> None:
    """Pre-warm default unfiltered aggregate queries on startup."""
    engine = get_engine()
    if engine is None:
        return
    try:
        empty = SalesFilters()
        with engine.connect() as conn:
            defaults = [
                ("filters", {}, lambda: filters_report.execute(conn)["data"][0]),
                ("kpis", empty.normalized_dict(), lambda: kpis_report.execute(conn, empty)),
                (
                    "trend",
                    {**empty.normalized_dict(), "grain": "day"},
                    lambda: trend_report.execute(conn, empty, grain="day"),
                ),
                (
                    "breakdown",
                    {**empty.normalized_dict(), "by": "group"},
                    lambda: breakdown_report.execute(conn, empty, by="group"),
                ),
            ]
            for endpoint, params, fn in defaults:
                key = make_cache_key(endpoint, params)
                if key not in _report_cache:
                    payload = fn()
                    _report_cache[key] = json.dumps(
                        payload, separators=(",", ":"), default=str
                    ).encode("utf-8")
        logger.info("Default API caches warmed")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cache warm-up skipped (%s)", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    warm_default_caches()
    yield


app = FastAPI(
    title="Burger Town Sales Analytics API",
    version="0.2.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.allowed_origin.split(",") if o.strip()],
    allow_methods=["GET"],
    allow_headers=["X-Access-Key", "Content-Type"],
    expose_headers=["ETag", "X-Cache"],
)


@app.middleware("http")
async def timing_middleware(request: Request, call_next) -> Response:
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
    logger.info(
        "%s %s -> %s (%.1f ms)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


@app.get("/health")
def health() -> dict[str, str]:
    """No access key required: hosts and uptime pingers call this."""
    return {"status": "ok", "db": db_ok()}


api_router = APIRouter(prefix="/api", dependencies=[Depends(require_access_key)])
api_router.include_router(filters.router)
api_router.include_router(kpis.router)
api_router.include_router(trend.router)
api_router.include_router(breakdown.router)
api_router.include_router(top_items.router)
api_router.include_router(heatmap.router)
api_router.include_router(records.router)
api_router.include_router(export.router)
api_router.include_router(insights.router)

app.include_router(api_router)
