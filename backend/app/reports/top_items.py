from __future__ import annotations

from typing import Any, Literal

from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

ItemMetric = Literal["revenue", "qty"]

COLUMNS = [
    {"fieldname": "item_name", "label": "Item", "fieldtype": "Data"},
    {"fieldname": "group_name", "label": "Group", "fieldtype": "Data"},
    {"fieldname": "revenue", "label": "Revenue", "fieldtype": "Currency"},
    {"fieldname": "qty", "label": "Quantity", "fieldtype": "Int"},
    {"fieldname": "lines", "label": "Lines", "fieldtype": "Int"},
]


def execute(
    conn: Connection,
    filters: SalesFilters,
    limit: int = 10,
    metric: ItemMetric = "revenue",
) -> dict[str, Any]:
    """Return top-selling items ranked by revenue or quantity."""
    source = choose_source(filters, "top_items")
    where_sql, params, bindparams = build_where(filters, alias="li")
    params["row_limit"] = limit

    order_col = "revenue" if metric == "revenue" else "qty"
    sql = (
        "SELECT i.item_id, i.item_name, g.group_name, "
        "  COALESCE(SUM(li.line_revenue), 0) AS revenue, "
        "  COALESCE(SUM(li.quantity), 0) AS qty, "
        "  COUNT(*) AS `lines` "
        "FROM line_items li "
        "JOIN dim_item i ON i.item_id = li.item_id "
        "JOIN dim_group g ON g.group_id = li.group_id "
        f"WHERE {where_sql} "
        "GROUP BY i.item_id, i.item_name, g.group_name "
        f"ORDER BY {order_col} DESC, i.item_name ASC "
        "LIMIT :row_limit"
    )
    rows = conn.execute(prepare_query(sql, params, bindparams), params).mappings().all()
    data = [
        {
            "item_id": int(r["item_id"]),
            "item_name": str(r["item_name"]),
            "group_name": str(r["group_name"]),
            "revenue": round(float(r["revenue"]), 2),
            "qty": int(r["qty"]),
            "lines": int(r["lines"]),
        }
        for r in rows
    ]
    return {"columns": COLUMNS, "data": data, "source": source, "metric": metric}
