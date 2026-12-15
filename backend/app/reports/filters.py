from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection


def execute(conn: Connection) -> dict[str, Any]:
    """Return dropdown options, date bounds, and valid order_type -> settlement pairs."""
    outlets = [
        {"id": r["outlet_id"], "name": r["outlet_name"]}
        for r in conn.execute(
            text("SELECT outlet_id, outlet_name FROM dim_outlet ORDER BY outlet_name")
        ).mappings()
    ]
    groups = [
        {"id": r["group_id"], "name": r["group_name"]}
        for r in conn.execute(
            text("SELECT group_id, group_name FROM dim_group ORDER BY group_name")
        ).mappings()
    ]
    items = [
        {
            "id": r["item_id"],
            "name": r["item_name"],
            "group_id": r["group_id"],
            "list_price": float(r["list_price"]),
        }
        for r in conn.execute(
            text("SELECT item_id, item_name, group_id, list_price FROM dim_item ORDER BY item_name")
        ).mappings()
    ]
    order_types = [
        {"id": r["order_type_id"], "name": r["name"]}
        for r in conn.execute(
            text("SELECT order_type_id, name FROM dim_order_type ORDER BY name")
        ).mappings()
    ]
    settlements = [
        {"id": r["settlement_id"], "name": r["name"]}
        for r in conn.execute(
            text("SELECT settlement_id, name FROM dim_settlement ORDER BY name")
        ).mappings()
    ]

    bounds = conn.execute(
        text("SELECT MIN(order_date) AS min_date, MAX(order_date) AS max_date FROM orders")
    ).mappings().one()

    combos = [
        {
            "order_type_id": r["order_type_id"],
            "settlement_id": r["settlement_id"],
        }
        for r in conn.execute(
            text(
                "SELECT DISTINCT order_type_id, settlement_id "
                "FROM agg_daily "
                "ORDER BY order_type_id, settlement_id"
            )
        ).mappings()
    ]

    payload = {
        "brand": "Burger Town",
        "min_date": bounds["min_date"].isoformat() if bounds["min_date"] else None,
        "max_date": bounds["max_date"].isoformat() if bounds["max_date"] else None,
        "outlets": outlets,
        "groups": groups,
        "items": items,
        "order_types": order_types,
        "settlements": settlements,
        "order_type_settlements": combos,
    }
    return {
        "columns": [
            {"fieldname": "brand", "label": "Brand", "fieldtype": "Data"},
            {"fieldname": "min_date", "label": "Min Date", "fieldtype": "Date"},
            {"fieldname": "max_date", "label": "Max Date", "fieldtype": "Date"},
        ],
        "data": [payload],
    }
