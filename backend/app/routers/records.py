from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import records as records_report
from ..reports.records import RecordSort
from ..services.filters import SalesFilters, get_sales_filters

router = APIRouter()


@router.get("/records")
def get_records(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
    cursor: Annotated[str | None, Query()] = None,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
    sort: Annotated[RecordSort, Query()] = "line_id_asc",
) -> Response:
    norm_cursor = cursor or None
    params = {**filters.normalized_dict(), "cursor": norm_cursor, "size": size, "sort": sort}
    return cached_json_response(
        request,
        "records",
        params,
        lambda: records_report.execute(conn, filters, cursor=norm_cursor, size=size, sort=sort),
    )
