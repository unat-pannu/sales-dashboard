from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

DOW_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

COLUMNS = [
    {"fieldname": "dow_label", "label": "Day", "fieldtype": "Data"},
    {"fieldname": "hour", "label": "Hour", "fieldtype": "Int"},
    {"fieldname": "orders", "label": "Orders", "fieldtype": "Int"},
    {"fieldname": "revenue", "label": "Revenue", "fieldtype": "Currency"},
]


def execute(conn: Connection, filters: SalesFilters) -> dict[str, Any]:
    """Return 7x24 weekday x hour order counts and revenue."""
    source = choose_source(filters, "heatmap")

    if source == "orders":
        where_sql, params, bindparams = build_where(
            filters, include_group=False, include_item=False
        )
        sql = (
            "SELECT order_dow AS dow, order_hour AS hour, "
            "  COUNT(*) AS orders, "
            "  COALESCE(SUM(bill_total), 0) AS revenue "
            f"FROM orders WHERE {where_sql} "
            "GROUP BY order_dow, order_hour"
        )
    else:
        where_sql, params, bindparams = build_where(filters)
        sql = (
            "SELECT WEEKDAY(order_datetime) AS dow, HOUR(order_datetime) AS hour, "
            "  COUNT(DISTINCT bill_no) AS orders, "
            "  COALESCE(SUM(line_revenue), 0) AS revenue "
            f"FROM line_items WHERE {where_sql} "
            "GROUP BY WEEKDAY(order_datetime), HOUR(order_datetime)"
        )

    rows = conn.execute(prepare_query(sql, params, bindparams), params).mappings().all()
    lookup = {
        (int(r["dow"]), int(r["hour"])): (int(r["orders"]), round(float(r["revenue"]), 2))
        for r in rows
    }

    grid: list[dict[str, Any]] = []
    for dow in range(7):
        for hour in range(24):
            orders, revenue = lookup.get((dow, hour), (0, 0.0))
            grid.append(
                {
                    "dow": dow,
                    "dow_label": DOW_LABELS[dow],
                    "hour": hour,
                    "orders": orders,
                    "revenue": revenue,
                }
            )

    return {"columns": COLUMNS, "data": grid, "source": source}
