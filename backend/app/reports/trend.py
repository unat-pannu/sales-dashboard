from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

Grain = Literal["day", "week", "month"]

COLUMNS = [
    {"fieldname": "period", "label": "Period", "fieldtype": "Date"},
    {"fieldname": "revenue", "label": "Revenue", "fieldtype": "Currency"},
    {"fieldname": "orders", "label": "Orders", "fieldtype": "Int"},
    {"fieldname": "partial", "label": "Partial", "fieldtype": "Int"},
]


def _month_end(d: date) -> date:
    last_day = calendar.monthrange(d.year, d.month)[1]
    return date(d.year, d.month, last_day)


def _iter_buckets(start: date, end: date, grain: Grain) -> list[tuple[date, date, date]]:
    """Generate (bucket_start, bucket_end, period_key) tuples covering [start, end]."""
    buckets: list[tuple[date, date, date]] = []
    if grain == "day":
        cur = start
        while cur <= end:
            buckets.append((cur, cur, cur))
            cur += timedelta(days=1)
    elif grain == "week":
        cur = start - timedelta(days=start.weekday())
        while cur <= end:
            buckets.append((cur, cur + timedelta(days=6), cur))
            cur += timedelta(days=7)
    else:
        cur = date(start.year, start.month, 1)
        while cur <= end:
            b_end = _month_end(cur)
            buckets.append((cur, b_end, cur))
            cur = b_end + timedelta(days=1)
    return buckets


def execute(conn: Connection, filters: SalesFilters, grain: Grain = "day") -> dict[str, Any]:
    """Return continuous revenue/orders series with zero-filled gaps and partial flags."""
    source = choose_source(filters, "trend")
    bounds = conn.execute(
        text("SELECT MIN(order_date) AS min_date, MAX(order_date) AS max_date FROM orders")
    ).mappings().one()
    data_min: date | None = bounds["min_date"]
    data_max: date | None = bounds["max_date"]

    if data_min is None or data_max is None:
        return {"columns": COLUMNS, "data": [], "source": source, "grain": grain}

    eff_from = filters.date_from or data_min
    eff_to = filters.date_to or data_max
    if eff_to < data_min or eff_from > data_max:
        return {"columns": COLUMNS, "data": [], "source": source, "grain": grain}

    cov_start = max(eff_from, data_min)
    cov_end = min(eff_to, data_max)

    if grain == "day":
        bucket_expr = "order_date"
    elif grain == "week":
        bucket_expr = "DATE_SUB(order_date, INTERVAL WEEKDAY(order_date) DAY)"
    else:
        bucket_expr = "DATE_FORMAT(order_date, '%Y-%m-01')"

    if source == "agg_daily":
        where_sql, params, bindparams = build_where(
            filters,
            include_group=False,
            include_item=False,
            date_from_override=cov_start,
            date_to_override=cov_end,
            ignore_filter_dates=True,
        )
        sql = (
            f"SELECT {bucket_expr} AS period_key, "
            "  COALESCE(SUM(revenue), 0) AS revenue, "
            "  COALESCE(SUM(orders), 0) AS orders "
            f"FROM agg_daily WHERE {where_sql} "
            "GROUP BY period_key ORDER BY period_key"
        )
    else:
        where_sql, params, bindparams = build_where(
            filters,
            date_from_override=cov_start,
            date_to_override=cov_end,
            ignore_filter_dates=True,
        )
        sql = (
            f"SELECT {bucket_expr} AS period_key, "
            "  COALESCE(SUM(line_revenue), 0) AS revenue, "
            "  COUNT(DISTINCT bill_no) AS orders "
            f"FROM line_items WHERE {where_sql} "
            "GROUP BY period_key ORDER BY period_key"
        )

    rows = conn.execute(prepare_query(sql, params, bindparams), params).mappings().all()
    by_period: dict[date, tuple[float, int]] = {}
    for r in rows:
        raw_key = r["period_key"]
        key_date = raw_key if isinstance(raw_key, date) else date.fromisoformat(str(raw_key))
        by_period[key_date] = (round(float(r["revenue"]), 2), int(r["orders"]))

    series: list[dict[str, Any]] = []
    for b_start, b_end, p_key in _iter_buckets(cov_start, cov_end, grain):
        rev, ords = by_period.get(p_key, (0.0, 0))
        is_partial = (b_start < cov_start) or (b_end > cov_end)
        label = p_key.strftime("%Y-%m") if grain == "month" else p_key.isoformat()
        series.append(
            {
                "period": label,
                "period_start": p_key.isoformat(),
                "revenue": rev,
                "orders": ords,
                "partial": is_partial,
            }
        )

    return {"columns": COLUMNS, "data": series, "source": source, "grain": grain}
