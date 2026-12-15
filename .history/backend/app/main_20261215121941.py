from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .config import settings
from .db import db_ok

app = FastAPI(title="Burger Town Sales Analytics API", version="0.1.0")

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.allowed_origin.split(",") if o.strip()],,
    allow_methods=["GET"],
    allow_headers=["X-Access-Key", "Content-Type"],
)


@app.get("/health")
def health() -> dict:
    """No access key required: hosts and uptime pingers call this."""
    return {"status": "ok", "db": db_ok()}
