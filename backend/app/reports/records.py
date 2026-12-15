from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy.engine import Connection

from ..services.filters import SalesFilters, build_where, prepare_query
from ..services.source_router import choose_source

RecordSort = Literal[
    "line_id_asc",
    "line_id_desc",
    "datetime_desc",
    "datetime_asc",
    "revenue_desc",
    "revenue_asc",
]

COLUMNS = [
    {"fieldname": "line_id", "label": "Line ID", "fieldtype": "Int"},
    {"fieldname": "bill_no", "label": "Bill No", "fieldtype": "Int"},
    {"fieldname": "order_datetime", "label": "Order Datetime", "fieldtype": "Data"},
    {"fieldname": "outlet_name", "label": "Outlet", "fieldtype": "Data"},
    {"fieldname": "order_type", "label": "Order Type", "fieldtype": "Data"},
    {"fieldname": "settlement", "label": "Settlement", "fieldtype": "Data"},
    {"fieldname": "group_name", "label": "Group", "fieldtype": "Data"},
    {"fieldname": "item_name", "label": "Item", "fieldtype": "Data"},
    {"fieldname": "price", "label": "Price", "fieldtype": "Currency"},
    {"fieldname": "quantity", "label": "Qty", "fieldtype": "Int"},
    {"fieldname": "line_revenue", "label": "Revenue", "fieldtype": "Currency"},
]

_SORT_CONFIG: dict[RecordSort, tuple[str, str, str]] = {
    "line_id_asc": ("li.line_id", ">", "ASC"),
    "line_id_desc": ("li.line_id", "<", "DESC"),
    "datetime_desc": ("li.order_datetime", "<", "DESC"),
    "datetime_asc": ("li.order_datetime", ">", "ASC"),
    "revenue_desc": ("li.line_revenue", "<", "DESC"),
    "revenue_asc": ("li.line_revenue", ">", "ASC"),
}


def _parse_cursor(cursor: str | None, sort: RecordSort) -> tuple[Any, int] | None:
    if not cursor:
        return None
    if sort in ("line_id_asc", "line_id_desc"):
        try:
            return (None, int(cursor))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid cursor") from exc

    if "|" not in cursor:
        raise HTTPException(status_code=422, detail="Invalid cursor")
    raw_val, raw_id = cursor.rsplit("|", 1)
    try:
        line_id = int(raw_id)
        if sort in ("datetime_desc", "datetime_asc"):
            val: Any = datetime.strptime(raw_val, "%Y-%m-%d %H:%M:%S")
        else:
            val = Decimal(raw_val)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(status_code=422, detail="Invalid cursor") from exc
    return (val, line_id)


def _encode_cursor(row: dict[str, Any], sort: RecordSort) -> str:
    if sort in ("line_id_asc", "line_id_desc"):
        return str(row["line_id"])
    if sort in ("datetime_desc", "datetime_asc"):
        return f"{row['order_datetime']}|{row['line_id']}"
    return f"{row['line_revenue']:.2f}|{row['line_id']}"


def execute(
    conn: Connection,
    filters: SalesFilters,
    *,
    cursor: str | None = None,
    size: int = 50,
    sort: RecordSort = "line_id_asc",
) -> dict[str, Any]:
    """Return keyset-paginated line_items records."""
    source = choose_source(filters, "records")
    where_sql, params, bindparams = build_where(filters, alias="li")
    col, op, direction = _SORT_CONFIG[sort]

    parsed = _parse_cursor(cursor, sort)
    cursor_clause = ""
    if parsed is not None:
        c_val, c_id = parsed
        params["cursor_id"] = c_id
        if sort in ("line_id_asc", "line_id_desc"):
            cursor_clause = f" AND li.line_id {op} :cursor_id"
        else:
            params["cursor_val"] = c_val
            cursor_clause = (
                f" AND ({col} {op} :cursor_val "
                f"OR ({col} = :cursor_val AND li.line_id {op} :cursor_id))"
            )

    order_by = (
        f"li.line_id {direction}"
        if sort in ("line_id_asc", "line_id_desc")
        else f"{col} {direction}, li.line_id {direction}"
    )
    params["limit_plus_1"] = size + 1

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
        f"WHERE {where_sql}{cursor_clause} "
        f"ORDER BY {order_by} "
        "LIMIT :limit_plus_1"
    )

    rows = conn.execute(prepare_query(sql, params, bindparams), params).mappings().all()
    has_more = len(rows) > size
    page_rows = rows[:size]

    data = [
        {
            "line_id": int(r["line_id"]),
            "bill_no": int(r["bill_no"]),
            "order_datetime": (
                r["order_datetime"].strftime("%Y-%m-%d %H:%M:%S")
                if hasattr(r["order_datetime"], "strftime")
                else str(r["order_datetime"])
            ),
            "outlet_name": str(r["outlet_name"]),
            "order_type": str(r["order_type"]),
            "settlement": str(r["settlement"]),
            "group_name": str(r["group_name"]),
            "item_name": str(r["item_name"]),
            "price": round(float(r["price"]), 2),
            "quantity": int(r["quantity"]),
            "line_revenue": round(float(r["line_revenue"]), 2),
        }
        for r in page_rows
    ]
    next_cursor = _encode_cursor(data[-1], sort) if has_more and data else None
    return {
        "columns": COLUMNS,
        "data": data,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "size": size,
        "sort": sort,
        "source": source,
    }
