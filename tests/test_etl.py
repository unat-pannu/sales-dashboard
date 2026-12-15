"""Unit and integration tests for ETL transforms and idempotent loading."""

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
    REQUIRED_COLUMNS,
    accumulate_bills,
    build_dimensions,
    build_line_items_records,
    build_orders_records,
    clean_chunk,
    create_etl_engine,
    load_csv,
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
    return [dict(zip(REQUIRED_COLUMNS, r, strict=True)) for r in rows]


EXPECTED_TOTAL_REVENUE = (
    (179 * 2 + 129 * 1 + 59 * 2 + 99 * 1 + 0 * 2)  # 1001 = 704
    + (0 * 1 + 0 * 2)  # 1002 = 0
    + (249 * 1 + 159 * 2 + 59 * 1 + 0 * 1)  # 1003 = 626
    + (189 * 2 + 149 * 1 + 59 * 1 + 99 * 1)  # 1004 = 685
    + (179 * 1 + 159 * 1 + 59 * 2)  # 1005 = 456
    + (249 * 2 + 129 * 1)  # 1006 = 627
)  # 3098


def test_hand_built_20_row_transforms() -> None:
    raw_df = pd.DataFrame(_sample_20_rows())
    seen_bills: dict[int, tuple[str, str, str, str]] = {}
    seen_items: dict[str, tuple[str, int]] = {}

    valid_df, rejects_df = clean_chunk(raw_df, seen_bills=seen_bills, seen_items=seen_items)
    assert len(valid_df) == 20
    assert rejects_df.empty

    bill_acc: dict[int, dict] = {}
    accumulate_bills(valid_df, bill_acc)

    dims = build_dimensions(
        set(valid_df["Outlet_Name"].unique()),
        set(valid_df["Group"].unique()),
        set(valid_df["Order_Type"].unique()),
        set(valid_df["Settlement"].unique()),
        seen_items,
    )
    orders = {o["bill_no"]: o for o in build_orders_records(bill_acc, dims)}
    line_items = build_line_items_records(valid_df, dims)

    # 6 distinct bills from 20 lines
    assert len(orders) == 6
    assert len(line_items) == 20

    # Bill 1001 has 5 lines -> counts as ONE order, free dip adds 0 revenue but counts as line & qty
    bill_1001 = orders[1001]
    assert bill_1001["line_count"] == 5
    assert bill_1001["total_qty"] == 8  # 2 + 1 + 2 + 1 + 2
    assert bill_1001["bill_total"] == 704
    assert bill_1001["order_hour"] == 14
    assert bill_1001["order_dow"] == 0  # Monday

    # Free-dip-only Bill 1002 has revenue 0, 2 lines, counts as 1 order
    bill_1002 = orders[1002]
    assert bill_1002["line_count"] == 2
    assert bill_1002["total_qty"] == 3
    assert bill_1002["bill_total"] == 0
    assert bill_1002["order_hour"] == 9
    assert bill_1002["order_dow"] == 1  # Tuesday

    # Verify remaining hour and weekday mappings (0=Mon .. 6=Sun)
    assert (orders[1003]["order_hour"], orders[1003]["order_dow"]) == (11, 2)  # Wed
    assert (orders[1004]["order_hour"], orders[1004]["order_dow"]) == (19, 4)  # Fri
    assert (orders[1005]["order_hour"], orders[1005]["order_dow"]) == (12, 5)  # Sat
    assert (orders[1006]["order_hour"], orders[1006]["order_dow"]) == (23, 6)  # Sun

    # Free-dip lines in line_items have revenue 0 but are still present
    dip_lines = [li for li in line_items if li["price"] == 0]
    assert len(dip_lines) == 4
    assert all(li["line_revenue"] == 0 for li in dip_lines)
    assert sum(li["line_revenue"] for li in line_items) == EXPECTED_TOTAL_REVENUE


def test_chunked_boundary_preserves_orders(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    pd.DataFrame(_sample_20_rows()).to_csv(csv_path, index=False)

    seen_bills: dict[int, tuple[str, str, str, str]] = {}
    seen_items: dict[str, tuple[str, int]] = {}
    bill_acc: dict[int, dict] = {}
    outlets, groups, order_types, settlements = set(), set(), set(), set()

    # Chunk size 3 splits Bill 1001 across two chunks
    for chunk in pd.read_csv(csv_path, chunksize=3, dtype=str):
        valid_df, rejects_df = clean_chunk(chunk, seen_bills=seen_bills, seen_items=seen_items)
        assert rejects_df.empty
        outlets.update(valid_df["Outlet_Name"].unique())
        groups.update(valid_df["Group"].unique())
        order_types.update(valid_df["Order_Type"].unique())
        settlements.update(valid_df["Settlement"].unique())
        accumulate_bills(valid_df, bill_acc)

    dims = build_dimensions(outlets, groups, order_types, settlements, seen_items)
    orders = {o["bill_no"]: o for o in build_orders_records(bill_acc, dims)}
    assert len(orders) == 6
    assert orders[1001]["line_count"] == 5
    assert orders[1001]["bill_total"] == 704


def test_rejected_rows_are_captured() -> None:
    rows = _sample_20_rows()[:2]
    # Corrupt second row of Bill 1001 with conflicting Outlet_Name
    rows[1]["Outlet_Name"] = "MG Road"
    valid_df, rejects_df = clean_chunk(pd.DataFrame(rows))
    assert len(valid_df) == 1
    assert len(rejects_df) == 1
    assert rejects_df.iloc[0]["reject_reason"] == "inconsistent_bill_header"


def test_loader_twice_does_not_duplicate_rows(tmp_path: Path) -> None:
    db_url = os.environ.get("ETL_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("Set ETL_TEST_DATABASE_URL to run live MariaDB idempotency test")

    csv_path = tmp_path / "sample_20.csv"
    rejects_path = tmp_path / "rejects.csv"
    pd.DataFrame(_sample_20_rows()).to_csv(csv_path, index=False)

    engine = create_etl_engine(db_url, local_infile=True)

    # Run 1 (LOAD DATA LOCAL INFILE if supported) and Run 2 (batched executemany fallback)
    load_csv(
        csv_path,
        engine,
        rejects_path=rejects_path,
        chunk_size=7,
        allow_local_infile=True,
    )
    summary = load_csv(
        csv_path,
        engine,
        rejects_path=rejects_path,
        chunk_size=7,
        allow_local_infile=False,
    )
    assert summary["orders"] == 6
    assert summary["line_items"] == 20
    assert summary["rejects"] == 0

    with engine.connect() as conn:
        orders_count = conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
        lines_count = conn.execute(text("SELECT COUNT(*) FROM line_items")).scalar_one()
        total_rev = conn.execute(text("SELECT SUM(line_revenue) FROM line_items")).scalar_one()
        agg_rev = conn.execute(text("SELECT SUM(revenue) FROM agg_daily")).scalar_one()
        agg_orders = conn.execute(text("SELECT SUM(orders) FROM agg_daily")).scalar_one()
        bill_1001_lines = conn.execute(
            text("SELECT line_count FROM orders WHERE bill_no = :b"), {"b": 1001}
        ).scalar_one()

    assert orders_count == 6
    assert lines_count == 20
    assert Decimal(total_rev) == Decimal(EXPECTED_TOTAL_REVENUE)
    assert Decimal(agg_rev) == Decimal(EXPECTED_TOTAL_REVENUE)
    assert agg_orders == 6
    assert bill_1001_lines == 5
