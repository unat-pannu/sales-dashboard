from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..config import settings
from ..db import get_conn
from ..services.filters import SalesFilters, get_sales_filters
from ..services.insights import generate_insights
from ..services.rate_limit import limiter

router = APIRouter()


@router.get("/insights")
@limiter.limit(settings.insights_rate_limit)
def get_insights(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> Response:
    return cached_json_response(
        request,
        "insights",
        filters.normalized_dict(),
        lambda: generate_insights(conn, filters),
        use_insights_cache=True,
    )
