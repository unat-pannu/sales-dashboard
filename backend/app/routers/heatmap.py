from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import heatmap as heatmap_report
from ..services.filters import SalesFilters, get_sales_filters

router = APIRouter()


@router.get("/heatmap")
def get_heatmap(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> Response:
    return cached_json_response(
        request,
        "heatmap",
        filters.normalized_dict(),
        lambda: heatmap_report.execute(conn, filters),
    )
