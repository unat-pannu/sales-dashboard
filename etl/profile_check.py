"""Verify every ground-truth profiling assertion in PLAN.md §1 against data/sales_clean.csv."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = REPO_ROOT / "data" / "sales_clean.csv"

EXPECTED_OUTLETS = {
    "Koramangala",
    "Indiranagar",
    "HSR Layout",
    "Whitefield",
    "JP Nagar",
    "MG Road",
}
EXPECTED_GROUPS = {"Burgers", "Sides", "Drinks", "Combos", "Extras", "Wraps", "Desserts"}
EXPECTED_ORDER_TYPES = {"Dine-In", "Delivery", "Takeaway"}
EXPECTED_SETTLEMENTS = {"Cash/Card/Coupon", "ZomatoPay", "SwiggyPay", "Dineout"}


def run_checks(csv_path: Path = DEFAULT_CSV) -> bool:
    """Run all PLAN.md §1 profiling assertions and return True if every check passes."""
    df = pd.read_csv(
        csv_path,
        dtype={
            "BillNo": "int64",
            "Outlet_Name": "string",
            "Order_Datetime": "string",
            "Group": "string",
            "Order_Type": "string",
            "Item": "string",
            "Price": "int64",
            "Quantity": "int64",
            "Settlement": "string",
            "Brand": "string",
        },
    )

    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, bool(ok), detail))

    row_count = len(df)
    check("Row count == 300,000", row_count == 300_000, f"actual={row_count:,}")

    distinct_bills = int(df["BillNo"].nunique())
    check("Distinct bills == 110,478", distinct_bills == 110_478, f"actual={distinct_bills:,}")

    revenue = int((df["Price"] * df["Quantity"]).sum())
    check("Total revenue == 69,480,952", revenue == 69_480_952, f"actual={revenue:,}")

    min_dt = str(df["Order_Datetime"].min())
    max_dt = str(df["Order_Datetime"].max())
    check(
        "Date min == 2025-06-17 11:02:40",
        min_dt == "2025-06-17 11:02:40",
        f"actual={min_dt}",
    )
    check(
        "Date max == 2026-06-16 23:48:34",
        max_dt == "2026-06-16 23:48:34",
        f"actual={max_dt}",
    )

    outlets = set(df["Outlet_Name"].dropna().unique())
    check(
        "Outlets == 6 expected",
        len(outlets) == 6 and outlets == EXPECTED_OUTLETS,
        f"count={len(outlets)}, values={sorted(outlets)}",
    )

    groups = set(df["Group"].dropna().unique())
    check(
        "Groups == 7 expected",
        len(groups) == 7 and groups == EXPECTED_GROUPS,
        f"count={len(groups)}, values={sorted(groups)}",
    )

    items_count = int(df["Item"].nunique())
    item_group_max = int(df.groupby("Item")["Group"].nunique().max())
    item_price_max = int(df.groupby("Item")["Price"].nunique().max())
    check(
        "Items == 45 (1 group & 1 price each)",
        items_count == 45 and item_group_max == 1 and item_price_max == 1,
        f"items={items_count}, max_groups_per_item={item_group_max}, max_prices_per_item={item_price_max}",
    )

    order_types = set(df["Order_Type"].dropna().unique())
    check(
        "Order types == 3 expected",
        len(order_types) == 3 and order_types == EXPECTED_ORDER_TYPES,
        f"count={len(order_types)}, values={sorted(order_types)}",
    )

    settlements = set(df["Settlement"].dropna().unique())
    check(
        "Settlements == 4 expected",
        len(settlements) == 4 and settlements == EXPECTED_SETTLEMENTS,
        f"count={len(settlements)}, values={sorted(settlements)}",
    )

    brands = set(df["Brand"].dropna().unique())
    check(
        "Brand == 1 value ('Burger Town')",
        brands == {"Burger Town"},
        f"values={sorted(brands)}",
    )

    nulls = int(df.isna().sum().sum())
    check("Null count == 0", nulls == 0, f"actual={nulls}")

    exact_dups = int(df.duplicated().sum())
    check("Exact duplicates == 0", exact_dups == 0, f"actual={exact_dups}")

    qty_min, qty_max = int(df["Quantity"].min()), int(df["Quantity"].max())
    price_min, price_max = int(df["Price"].min()), int(df["Price"].max())
    check(
        "Quantity in [1, 4] and Price in [0, 599]",
        qty_min >= 1 and qty_max <= 4 and price_min >= 0 and price_max <= 599,
        f"qty=[{qty_min}, {qty_max}], price=[{price_min}, {price_max}]",
    )

    zero_price = df[df["Price"] == 0]
    zero_items = set(zero_price["Item"].unique())
    check(
        "Zero-price rows == 8,611 (only Dip - BBQ & Dip - Mayo)",
        len(zero_price) == 8_611 and zero_items == {"Dip - BBQ", "Dip - Mayo"},
        f"count={len(zero_price):,}, items={sorted(zero_items)}",
    )

    bill_max_price = df.groupby("BillNo")["Price"].max()
    free_only_bills = int((bill_max_price == 0).sum())
    check("Free-only bills == 591", free_only_bills == 591, f"actual={free_only_bills}")

    bill_nunique = df.groupby("BillNo")[
        ["Outlet_Name", "Order_Datetime", "Order_Type", "Settlement"]
    ].nunique()
    max_per_bill = bill_nunique.max().to_dict()
    integrity_ok = all(v == 1 for v in max_per_bill.values())
    check(
        "No bill spans >1 outlet, timestamp, order type, or settlement",
        integrity_ok,
        f"max_distinct_per_bill={max_per_bill}",
    )

    repeated_items = int(df.duplicated(subset=["BillNo", "Item"]).sum())
    check("Repeated item inside one bill == 0", repeated_items == 0, f"actual={repeated_items}")

    all_ok = True
    for name, ok, detail in results:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name} ({detail})")
        if not ok:
            all_ok = False
    return all_ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate sales_clean.csv against PLAN.md §1")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    ok = run_checks(args.csv)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
