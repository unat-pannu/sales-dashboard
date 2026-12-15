"""Tests for the ELT pipeline (staging_sales + SQL transforms + idempotent reload)."""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from etl.load import (
    INDEXES_SQL,
    SCHEMA_SQL,
    STAGING_COLUMNS,
    TRANSFORM_SQL,
    create_etl_engine,
    load_csv,
    parse_sql_statements,
)


def _sample_20_rows() -> list[dict[str, object]]:
    """Build a deterministic 20-row sample covering 6 bills and all edge cases."""
    rows = [
        # Bill 1001: 5 lines (including 1 free-dip line), Monday 2025-07-14 14:35:10 (dow=0, hour=14)
        (1001, "Koramangala", "2025-07-14 14:35:10", "Burgers", "Dine-In", "Classic Burger", 179, 2, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-07-14 14:35:10", "Sides", "Dine-In", "Loaded Fries", 129, 1, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-07-14 14:35:10", "Drinks", "Dine-In", "Coke", 59, 2, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-07-14 14:35:10", "Desserts", "Dine-In", "Choco Brownie", 99, 1, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-07-14 14:35:10", "Extras", "Dine-In", "Dip - BBQ", 0, 2, "Cash/Card/Coupon", "Burger Town"),
        # Bill 1002: 2 free-dip-only lines, Tuesday 2025-07-15 09:10:00 (dow=1, hour=9)
        (1002, "Indiranagar", "2025-07-15 09:10:00", "Extras", "Takeaway", "Dip - BBQ", 0, 1, "Dineout", "Burger Town"),
        (1002, "Indiranagar", "2025-07-15 09:10:00", "Extras", "Takeaway", "Dip - Mayo", 0, 2, "Dineout", "Burger Town"),
        # Bill 1003: 4 lines, Wednesday 2025-09-03 11:05:00 (dow=2, hour=11)
        (1003, "HSR Layout", "2025-09-03 11:05:00", "Combos", "Delivery", "Burger + Fries + Coke Combo", 249, 1, "ZomatoPay", "Burger Town"),
        (1003, "HSR Layout", "2025-09-03 11:05:00", "Wraps", "Delivery", "Falafel Wrap", 159, 2, "ZomatoPay", "Burger Town"),
        (1003, "HSR Layout", "2025-09-03 11:05:00", "Drinks", "Delivery", "Sprite", 59, 1, "ZomatoPay", "Burger Town"),
        (1003, "HSR Layout", "2025-09-03 11:05:00", "Extras", "Delivery", "Dip - Mayo", 0, 1, "ZomatoPay", "Burger Town"),
        # Bill 1004: 4 lines, Friday 2025-10-10 19:45:00 (dow=4, hour=19)
        (1004, "Whitefield", "2025-10-10 19:45:00", "Burgers", "Delivery", "Spicy Zinger Burger", 189, 2, "SwiggyPay", "Burger Town"),
        (1004, "Whitefield", "2025-10-10 19:45:00", "Sides", "Delivery", "Chicken Nuggets (6 pc)", 149, 1, "SwiggyPay", "Burger Town"),
        (1004, "Whitefield", "2025-10-10 19:45:00", "Drinks", "Delivery", "Coke", 59, 1, "SwiggyPay", "Burger Town"),
        (1004, "Whitefield", "2025-10-10 19:45:00", "Desserts", "Delivery", "Choco Brownie", 99, 1, "SwiggyPay", "Burger Town"),
        # Bill 1005: 3 lines, Saturday 2025-11-15 12:00:00 (dow=5, hour=12)
        (1005, "JP Nagar", "2025-11-15 12:00:00", "Burgers", "Takeaway", "Classic Burger", 179, 1, "Cash/Card/Coupon", "Burger Town"),
        (1005, "JP Nagar", "2025-11-15 12:00:00", "Wraps", "Takeaway", "Falafel Wrap", 159, 1, "Cash/Card/Coupon", "Burger Town"),
        (1005, "JP Nagar", "2025-11-15 12:00:00", "Drinks", "Takeaway", "Sprite", 59, 2, "Cash/Card/Coupon", "Burger Town"),
        # Bill 1006: 2 lines, Sunday 2025-08-17 23:10:00 (dow=6, hour=23)
        (1006, "MG Road", "2025-08-17 23:10:00", "Combos", "Dine-In", "Burger + Fries + Coke Combo", 249, 2, "Dineout", "Burger Town"),
        (1006, "MG Road", "2025-08-17 23:10:00", "Sides", "Dine-In", "Loaded Fries", 129, 1, "Dineout", "Burger Town"),
    ]
    assert len(rows) == 20
    return [dict(zip(STAGING_COLUMNS, r, strict=True)) for r in rows]


EXPECTED_TOTAL_REVENUE = Decimal("3098.00")


def test_sql_scripts_parse_cleanly() -> None:
    schema_stmts = parse_sql_statements(SCHEMA_SQL.read_text(encoding="utf-8"))
    transform_stmts = parse_sql_statements(TRANSFORM_SQL.read_text(encoding="utf-8"))
    index_stmts = parse_sql_statements(INDEXES_SQL.read_text(encoding="utf-8"))

    assert len(schema_stmts) == 20  # 10 DROP + 10 CREATE
    assert len(transform_stmts) == 7  # 5 dims + orders + line_items
    assert len(index_stmts) == 6


def test_elt_20_row_transforms_and_idempotency(tmp_path: Path) -> None:
    db_url = os.environ.get("ETL_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("Set ETL_TEST_DATABASE_URL to run live MariaDB ELT tests")

    csv_path = tmp_path / "sample_20.csv"
    pd.DataFrame(_sample_20_rows()).to_csv(csv_path, index=False)

    engine = create_etl_engine(db_url, local_infile=True)

    # Run 1 (LOAD DATA LOCAL INFILE) and Run 2 (batched executemany fallback)
    summary1 = load_csv(csv_path, engine, allow_local_infile=True)
    summary2 = load_csv(csv_path, engine, allow_local_infile=False)

    assert summary1["staging_rows"] == 20
    assert summary2["staging_rows"] == 20
    assert summary2["orders"] == 6
    assert summary2["line_items"] == 20
    assert summary2["staging_kept"] is True
    assert "executemany" in summary2["load_path"]

    with engine.connect() as conn:
        staging_count = conn.execute(text("SELECT COUNT(*) FROM staging_sales")).scalar_one()
        orders_count = conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
        lines_count = conn.execute(text("SELECT COUNT(*) FROM line_items")).scalar_one()
        total_rev = Decimal(
            conn.execute(text("SELECT SUM(line_revenue) FROM line_items")).scalar_one()
        )
        agg_rev = Decimal(conn.execute(text("SELECT SUM(revenue) FROM agg_daily")).scalar_one())
        agg_orders = conn.execute(text("SELECT SUM(orders) FROM agg_daily")).scalar_one()

        # Check bill-level metrics & hour/dow calculations from SQL transform
        orders_rows = conn.execute(
            text(
                "SELECT bill_no, order_hour, order_dow, line_count, total_qty, bill_total "
                "FROM orders ORDER BY bill_no"
            )
        ).mappings().all()
        dip_lines = conn.execute(
            text("SELECT COUNT(*), SUM(line_revenue) FROM line_items WHERE price = 0")
        ).one()

    assert staging_count == 20
    assert orders_count == 6
    assert lines_count == 20
    assert total_rev == EXPECTED_TOTAL_REVENUE
    assert agg_rev == EXPECTED_TOTAL_REVENUE
    assert agg_orders == 6
    assert dip_lines[0] == 4
    assert Decimal(dip_lines[1]) == Decimal("0.00")

    by_bill = {row["bill_no"]: row for row in orders_rows}
    # Bill 1001: 5 lines -> 1 order, total_qty=8, bill_total=704, Monday 14:35 -> hour=14, dow=0
    assert by_bill[1001]["line_count"] == 5
    assert by_bill[1001]["total_qty"] == 8
    assert Decimal(by_bill[1001]["bill_total"]) == Decimal("704.00")
    assert (by_bill[1001]["order_hour"], by_bill[1001]["order_dow"]) == (14, 0)

    # Bill 1002: dip-only bill counts as 1 order with bill_total=0, Tuesday 09:10 -> hour=9, dow=1
    assert by_bill[1002]["line_count"] == 2
    assert by_bill[1002]["total_qty"] == 3
    assert Decimal(by_bill[1002]["bill_total"]) == Decimal("0.00")
    assert (by_bill[1002]["order_hour"], by_bill[1002]["order_dow"]) == (9, 1)

    # Remaining hour / weekday checks (0=Mon .. 6=Sun)
    assert (by_bill[1003]["order_hour"], by_bill[1003]["order_dow"]) == (11, 2)  # Wed
    assert (by_bill[1004]["order_hour"], by_bill[1004]["order_dow"]) == (19, 4)  # Fri
    assert (by_bill[1005]["order_hour"], by_bill[1005]["order_dow"]) == (12, 5)  # Sat
    assert (by_bill[1006]["order_hour"], by_bill[1006]["order_dow"]) == (23, 6)  # Sun


def test_drop_staging_flag_removes_staging_table(tmp_path: Path) -> None:
    db_url = os.environ.get("ETL_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("Set ETL_TEST_DATABASE_URL to run live MariaDB ELT tests")

    csv_path = tmp_path / "sample_20.csv"
    pd.DataFrame(_sample_20_rows()).to_csv(csv_path, index=False)

    engine = create_etl_engine(db_url, local_infile=True)
    summary = load_csv(csv_path, engine, allow_local_infile=True, drop_staging=True)
    assert summary["staging_kept"] is False

    with engine.connect() as conn:
        exists = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name = 'staging_sales'"
            )
        ).scalar_one()
        orders_count = conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()

    assert exists == 0
    assert orders_count == 6
