from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import top_items as top_items_report
from ..reports.top_items import ItemMetric
from ..services.filters import SalesFilters, get_sales_filters

router = APIRouter()


@router.get("/top-items")
def get_top_items(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    metric: Annotated[ItemMetric, Query()] = "revenue",
) -> Response:
    params = {**filters.normalized_dict(), "limit": limit, "metric": metric}
    return cached_json_response(
        request,
        "top-items",
        params,
        lambda: top_items_report.execute(conn, filters, limit=limit, metric=metric),
    )
