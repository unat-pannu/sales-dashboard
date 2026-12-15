from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import breakdown as breakdown_report
from ..reports.breakdown import BreakdownBy
from ..services.filters import SalesFilters, get_sales_filters

router = APIRouter()


@router.get("/breakdown")
def get_breakdown(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
    by: Annotated[BreakdownBy, Query()] = "group",
) -> Response:
    params = {**filters.normalized_dict(), "by": by}
    return cached_json_response(
        request,
        "breakdown",
        params,
        lambda: breakdown_report.execute(conn, filters, by=by),
    )
