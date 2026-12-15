from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

COLUMNS = [
    {"fieldname": "period", "label": "Period", "fieldtype": "Data"},
    {"fieldname": "records", "label": "Records", "fieldtype": "Int"},
    {"fieldname": "revenue", "label": "Revenue", "fieldtype": "Currency"},
    {"fieldname": "orders", "label": "Orders", "fieldtype": "Int"},
    {"fieldname": "aov", "label": "AOV", "fieldtype": "Currency"},
    {
        "fieldname": "aov_excl_free_only_bills",
        "label": "AOV (Excl. Free-Only Bills)",
        "fieldtype": "Currency",
    },
    {"fieldname": "items_per_order", "label": "Items per Order", "fieldtype": "Float"},
]


def _empty_metrics() -> dict[str, Any]:
    return {
        "records": 0,
        "revenue": 0.0,
        "orders": 0,
        "aov": 0.0,
        "aov_excl_free_only_bills": 0.0,
        "items_per_order": 0.0,
    }


def _query_period_kpis(
    conn: Connection,
    filters: SalesFilters,
    source: str,
    date_from: date | None,
    date_to: date | None,
) -> dict[str, Any]:
    if source == "agg_daily":
        where_sql, params, bindparams = build_where(
            filters,
            include_group=False,
            include_item=False,
            date_from_override=date_from,
            date_to_override=date_to,
            ignore_filter_dates=True,
        )
        sql = (
            "SELECT "
            "  COALESCE(SUM(`lines`), 0) AS records, "
            "  COALESCE(SUM(revenue), 0) AS revenue, "
            "  COALESCE(SUM(orders), 0) AS orders, "
            "  COALESCE(SUM(qty), 0) AS qty "
            f"FROM agg_daily WHERE {where_sql}"
        )
        row = conn.execute(prepare_query(sql, params, bindparams), params).mappings().one()
        orders = int(row["orders"])
        revenue = float(row["revenue"])
        records = int(row["records"])
        qty = int(row["qty"])

        if orders > 0:
            free_sql = (
                "SELECT COUNT(*) AS free_only_orders "
                f"FROM orders WHERE bill_total = 0 AND {where_sql}"
            )
            free_only = int(
                conn.execute(prepare_query(free_sql, params, bindparams), params).scalar_one()
            )
            paid_orders = max(orders - free_only, 0)
        else:
            paid_orders = 0
    else:
        where_sql, params, bindparams = build_where(
            filters,
            date_from_override=date_from,
            date_to_override=date_to,
            ignore_filter_dates=True,
        )
        sql = (
            "SELECT "
            "  COUNT(*) AS records, "
            "  COALESCE(SUM(line_revenue), 0) AS revenue, "
            "  COUNT(DISTINCT bill_no) AS orders, "
            "  COALESCE(SUM(quantity), 0) AS qty "
            f"FROM line_items WHERE {where_sql}"
        )
        row = conn.execute(prepare_query(sql, params, bindparams), params).mappings().one()
        orders = int(row["orders"])
        revenue = float(row["revenue"])
        records = int(row["records"])
        qty = int(row["qty"])

        if orders > 0:
            paid_sql = (
                "SELECT COUNT(*) FROM ("
                f"  SELECT bill_no FROM line_items WHERE {where_sql} "
                "  GROUP BY bill_no HAVING SUM(line_revenue) > 0"
                ") paid_bills"
            )
            paid_orders = int(
                conn.execute(prepare_query(paid_sql, params, bindparams), params).scalar_one()
            )
        else:
            paid_orders = 0

    if orders == 0 and records == 0:
        return _empty_metrics()

    aov = round(revenue / orders, 2) if orders else 0.0
    aov_excl = round(revenue / paid_orders, 2) if paid_orders else 0.0
    items_per_order = round(qty / orders, 2) if orders else 0.0
    return {
        "records": records,
        "revenue": round(revenue, 2),
        "orders": orders,
        "aov": aov,
        "aov_excl_free_only_bills": aov_excl,
        "items_per_order": items_per_order,
    }


def _pct_delta(curr: float, prev: float) -> float | None:
    if prev == 0:
        return None
    return round(((curr - prev) / prev) * 100.0, 2)


def execute(conn: Connection, filters: SalesFilters) -> dict[str, Any]:
    """Compute current KPIs and equal-length previous-period KPIs."""
    source = choose_source(filters, "kpis")
    bounds = conn.execute(
        text("SELECT MIN(order_date) AS min_date, MAX(order_date) AS max_date FROM orders")
    ).mappings().one()
    min_date: date | None = bounds["min_date"]
    max_date: date | None = bounds["max_date"]

    eff_from = filters.date_from or min_date
    eff_to = filters.date_to or max_date

    if eff_from is None or eff_to is None:
        current = _empty_metrics()
        previous = _empty_metrics()
    else:
        current = _query_period_kpis(conn, filters, source, eff_from, eff_to)
        span_days = (eff_to - eff_from).days + 1
        prev_to = eff_from - timedelta(days=1)
        prev_from = prev_to - timedelta(days=span_days - 1)
        previous = _query_period_kpis(conn, filters, source, prev_from, prev_to)

    deltas = {
        key: _pct_delta(current[key], previous[key])
        for key in (
            "records",
            "revenue",
            "orders",
            "aov",
            "aov_excl_free_only_bills",
            "items_per_order",
        )
    }
    return {
        "columns": COLUMNS,
        "data": [
            {"period": "current", **current},
            {"period": "previous", **previous},
        ],
        "source": source,
        "current": current,
        "previous": previous,
        "deltas": deltas,
    }
