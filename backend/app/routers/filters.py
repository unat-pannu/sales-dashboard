from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.engine import Connection

from ..cache import cached_json_response
from ..db import get_conn
from ..reports import filters as filters_report

router = APIRouter()


@router.get("/filters")
def get_filters(
    request: Request,
    conn: Annotated[Connection, Depends(get_conn)],
) -> Response:
    return cached_json_response(
        request,
        "filters",
        {},
        lambda: filters_report.execute(conn)["data"][0],
    )
