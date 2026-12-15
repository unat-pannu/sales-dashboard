from __future__ import annotations

from typing import Any, Literal

from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

BreakdownBy = Literal["group", "outlet", "order_type", "settlement"]

_DIM_SPECS: dict[BreakdownBy, tuple[str, str, str, str]] = {
    "group": ("dim_group", "group_id", "group_name", "group_id"),
    "outlet": ("dim_outlet", "outlet_id", "outlet_name", "outlet_id"),
    "order_type": ("dim_order_type", "order_type_id", "name", "order_type_id"),
    "settlement": ("dim_settlement", "settlement_id", "name", "settlement_id"),
}


def execute(
    conn: Connection,
    filters: SalesFilters,
    by: BreakdownBy = "group",
) -> dict[str, Any]:
    """Return revenue, quantity, lines (and orders when valid) grouped by dimension."""
    source = choose_source(filters, "breakdown", by=by)
    dim_table, id_col, name_col, fact_col = _DIM_SPECS[by]
    show_orders = by != "group"

    columns = [
        {"fieldname": "name", "label": by.replace("_", " ").title(), "fieldtype": "Data"},
        {"fieldname": "revenue", "label": "Revenue", "fieldtype": "Currency"},
        {"fieldname": "qty", "label": "Quantity", "fieldtype": "Int"},
        {"fieldname": "lines", "label": "Lines", "fieldtype": "Int"},
    ]
    if show_orders:
        columns.append({"fieldname": "orders", "label": "Orders", "fieldtype": "Int"})

    if source == "line_items":
        where_sql, params, bindparams = build_where(filters, alias="f")
        orders_expr = "COUNT(DISTINCT f.bill_no) AS orders" if show_orders else "NULL AS orders"
        sql = (
            f"SELECT d.{id_col} AS id, d.{name_col} AS name, "
            "  COALESCE(SUM(f.line_revenue), 0) AS revenue, "
            "  COALESCE(SUM(f.quantity), 0) AS qty, "
            "  COUNT(*) AS `lines`, "
            f"  {orders_expr} "
            f"FROM line_items f "
            f"JOIN {dim_table} d ON d.{id_col} = f.{fact_col} "
            f"WHERE {where_sql} "
            f"GROUP BY d.{id_col}, d.{name_col} "
            "ORDER BY revenue DESC, d.name ASC"
            if name_col == "name"
            else f"SELECT d.{id_col} AS id, d.{name_col} AS name, "
            "  COALESCE(SUM(f.line_revenue), 0) AS revenue, "
            "  COALESCE(SUM(f.quantity), 0) AS qty, "
            "  COUNT(*) AS `lines`, "
            f"  {orders_expr} "
            f"FROM line_items f "
            f"JOIN {dim_table} d ON d.{id_col} = f.{fact_col} "
            f"WHERE {where_sql} "
            f"GROUP BY d.{id_col}, d.{name_col} "
            f"ORDER BY revenue DESC, d.{name_col} ASC"
        )
    else:
        include_group = source == "agg_daily_group"
        where_sql, params, bindparams = build_where(
            filters,
            alias="f",
            include_group=include_group,
            include_item=False,
        )
        orders_expr = "COALESCE(SUM(f.orders), 0) AS orders" if show_orders else "NULL AS orders"
        sql = (
            f"SELECT d.{id_col} AS id, d.{name_col} AS name, "
            "  COALESCE(SUM(f.revenue), 0) AS revenue, "
            "  COALESCE(SUM(f.qty), 0) AS qty, "
            "  COALESCE(SUM(f.`lines`), 0) AS `lines`, "
            f"  {orders_expr} "
            f"FROM {source} f "
            f"JOIN {dim_table} d ON d.{id_col} = f.{fact_col} "
            f"WHERE {where_sql} "
            f"GROUP BY d.{id_col}, d.{name_col} "
            f"ORDER BY revenue DESC, d.{name_col} ASC"
        )

    rows = conn.execute(prepare_query(sql, params, bindparams), params).mappings().all()
    data = []
    for r in rows:
        item: dict[str, Any] = {
            "id": int(r["id"]),
            "name": str(r["name"]),
            "revenue": round(float(r["revenue"]), 2),
            "qty": int(r["qty"]),
            "lines": int(r["lines"]),
        }
        if show_orders:
            item["orders"] = int(r["orders"])
        data.append(item)

    return {"columns": columns, "data": data, "source": source, "by": by}
