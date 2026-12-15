from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import trend as trend_report
from ..reports.trend import Grain
from ..services.filters import SalesFilters, get_sales_filters

router = APIRouter()


@router.get("/trend")
def get_trend(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
    grain: Annotated[Grain, Query()] = "day",
) -> Response:
    params = {**filters.normalized_dict(), "grain": grain}
    return cached_json_response(
        request,
        "trend",
        params,
        lambda: trend_report.execute(conn, filters, grain=grain),
    )
