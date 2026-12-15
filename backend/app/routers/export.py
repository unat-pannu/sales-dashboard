from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ..config import settings
from ..db import require_engine
from ..services.filters import (
    SalesFilters,
    build_where,
    get_sales_filters,
    prepare_query,
)
from ..services.rate_limit import limiter

router = APIRouter()

EXPORT_HEADERS = [
    "line_id",
    "bill_no",
    "order_datetime",
    "outlet",
    "order_type",
    "settlement",
    "group",
    "item",
    "price",
    "quantity",
    "line_revenue",
]


def _stream_csv(filters: SalesFilters) -> Iterator[str]:
    engine = require_engine()
    where_sql, params, bindparams = build_where(filters, alias="li")
    sql = (
        "SELECT li.line_id, li.bill_no, li.order_datetime, "
        "  o.outlet_name, ot.name AS order_type, st.name AS settlement, "
        "  g.group_name, i.item_name, li.price, li.quantity, li.line_revenue "
        "FROM line_items li "
        "JOIN dim_outlet o ON o.outlet_id = li.outlet_id "
        "JOIN dim_order_type ot ON ot.order_type_id = li.order_type_id "
        "JOIN dim_settlement st ON st.settlement_id = li.settlement_id "
        "JOIN dim_group g ON g.group_id = li.group_id "
        "JOIN dim_item i ON i.item_id = li.item_id "
        f"WHERE {where_sql} "
        "ORDER BY li.line_id ASC"
    )
    stmt = prepare_query(sql, params, bindparams)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_HEADERS)
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    with engine.connect() as conn:
        stream_conn = conn.execution_options(stream_results=True)
        result = stream_conn.execute(stmt, params)
        for partition in result.partitions(1000):
            for row in partition:
                dt_val = row.order_datetime
                dt_str = (
                    dt_val.strftime("%Y-%m-%d %H:%M:%S")
                    if hasattr(dt_val, "strftime")
                    else str(dt_val)
                )
                writer.writerow(
                    [
                        row.line_id,
                        row.bill_no,
                        dt_str,
                        row.outlet_name,
                        row.order_type,
                        row.settlement,
                        row.group_name,
                        row.item_name,
                        f"{float(row.price):.2f}",
                        row.quantity,
                        f"{float(row.line_revenue):.2f}",
                    ]
                )
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)


@router.get("/export.csv")
@limiter.limit(settings.export_rate_limit)
def export_csv(
    request: Request,
    filters: Annotated[SalesFilters, Depends(get_sales_filters)],
) -> StreamingResponse:
    return StreamingResponse(
        _stream_csv(filters),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sales-export.csv"'},
    )
