"""Reconciliation validation against PLAN.md §1 ground truth and staging_sales."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from etl.load import create_etl_engine

EXPECTED_MIN_DT = "2025-06-17 11:02:40"
EXPECTED_MAX_DT = "2026-06-16 23:48:34"


def run_validation(engine: Engine | None = None) -> tuple[bool, list[tuple[str, str, str, str]]]:
    """Run all database and staging reconciliation checks and return (all_passed, rows)."""
    if engine is None:
        engine = create_etl_engine(local_infile=False)

    with engine.connect() as conn:
        line_count = int(conn.execute(text("SELECT COUNT(*) FROM line_items")).scalar_one())
        order_count = int(conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one())
        line_revenue = Decimal(
            conn.execute(text("SELECT COALESCE(SUM(line_revenue), 0) FROM line_items")).scalar_one()
        )
        agg_revenue = Decimal(
            conn.execute(text("SELECT COALESCE(SUM(revenue), 0) FROM agg_daily")).scalar_one()
        )
        agg_group_revenue = Decimal(
            conn.execute(
                text("SELECT COALESCE(SUM(revenue), 0) FROM agg_daily_group")
            ).scalar_one()
        )
        agg_orders = int(
            conn.execute(text("SELECT COALESCE(SUM(orders), 0) FROM agg_daily")).scalar_one()
        )

        min_dt_raw = conn.execute(text("SELECT MIN(order_datetime) FROM orders")).scalar_one()
        max_dt_raw = conn.execute(text("SELECT MAX(order_datetime) FROM orders")).scalar_one()
        min_dt = min_dt_raw.strftime("%Y-%m-%d %H:%M:%S") if min_dt_raw is not None else "NULL"
        max_dt = max_dt_raw.strftime("%Y-%m-%d %H:%M:%S") if max_dt_raw is not None else "NULL"

        dim_outlet = int(conn.execute(text("SELECT COUNT(*) FROM dim_outlet")).scalar_one())
        dim_group = int(conn.execute(text("SELECT COUNT(*) FROM dim_group")).scalar_one())
        dim_item = int(conn.execute(text("SELECT COUNT(*) FROM dim_item")).scalar_one())
        dim_order_type = int(
            conn.execute(text("SELECT COUNT(*) FROM dim_order_type")).scalar_one()
        )
        dim_settlement = int(
            conn.execute(text("SELECT COUNT(*) FROM dim_settlement")).scalar_one()
        )

        orphan_lines = int(
            conn.execute(
                text(
                    "SELECT COUNT(*) FROM line_items li "
                    "LEFT JOIN orders o ON li.bill_no = o.bill_no "
                    "WHERE o.bill_no IS NULL"
                )
            ).scalar_one()
        )

        mismatched_line_counts = int(
            conn.execute(
                text(
                    "SELECT COUNT(*) FROM orders o "
                    "LEFT JOIN ("
                    "  SELECT bill_no, COUNT(*) AS actual_lines FROM line_items GROUP BY bill_no"
                    ") li ON o.bill_no = li.bill_no "
                    "WHERE o.line_count <> COALESCE(li.actual_lines, 0)"
                )
            ).scalar_one()
        )

        # Staging reconciliation checks
        staging_count = int(conn.execute(text("SELECT COUNT(*) FROM staging_sales")).scalar_one())
        staging_revenue = Decimal(
            conn.execute(
                text("SELECT COALESCE(SUM(CAST(Price AS DECIMAL(14,2)) * Quantity), 0) FROM staging_sales")
            ).scalar_one()
        )
        staging_bills = int(
            conn.execute(text("SELECT COUNT(DISTINCT BillNo) FROM staging_sales")).scalar_one()
        )
        unmatched_staging = int(
            conn.execute(
                text(
                    "SELECT COUNT(*) FROM staging_sales s "
                    "WHERE NOT EXISTS ("
                    "  SELECT 1 FROM line_items li "
                    "  JOIN dim_item i ON i.item_id = li.item_id "
                    "  WHERE li.bill_no = s.BillNo "
                    "    AND i.item_name = TRIM(s.Item) "
                    "    AND li.price = CAST(s.Price AS DECIMAL(8,2)) "
                    "    AND li.quantity = s.Quantity"
                    ")"
                )
            ).scalar_one()
        )

    checks: list[tuple[str, str, str, bool]] = [
        ("line_items rows", "300000", str(line_count), line_count == 300_000),
        ("orders rows", "110478", str(order_count), order_count == 110_478),
        (
            "SUM(line_items.line_revenue)",
            "69480952.00",
            f"{line_revenue:.2f}",
            line_revenue == Decimal("69480952.00"),
        ),
        (
            "SUM(agg_daily.revenue) == SUM(line_items.line_revenue)",
            f"{line_revenue:.2f}",
            f"{agg_revenue:.2f}",
            agg_revenue == line_revenue,
        ),
        (
            "SUM(agg_daily_group.revenue) == SUM(line_items.line_revenue)",
            f"{line_revenue:.2f}",
            f"{agg_group_revenue:.2f}",
            agg_group_revenue == line_revenue,
        ),
        ("SUM(agg_daily.orders)", "110478", str(agg_orders), agg_orders == 110_478),
        ("MIN(orders.order_datetime)", EXPECTED_MIN_DT, min_dt, min_dt == EXPECTED_MIN_DT),
        ("MAX(orders.order_datetime)", EXPECTED_MAX_DT, max_dt, max_dt == EXPECTED_MAX_DT),
        ("dim_outlet count", "6", str(dim_outlet), dim_outlet == 6),
        ("dim_group count", "7", str(dim_group), dim_group == 7),
        ("dim_item count", "45", str(dim_item), dim_item == 45),
        ("dim_order_type count", "3", str(dim_order_type), dim_order_type == 3),
        ("dim_settlement count", "4", str(dim_settlement), dim_settlement == 4),
        ("Orphan line_items (missing bill_no in orders)", "0", str(orphan_lines), orphan_lines == 0),
        (
            "orders.line_count mismatch vs line_items",
            "0",
            str(mismatched_line_counts),
            mismatched_line_counts == 0,
        ),
        (
            "staging_sales rows == line_items rows",
            str(line_count),
            str(staging_count),
            staging_count == line_count,
        ),
        (
            "staging_sales SUM(Price*Quantity) == SUM(line_revenue)",
            f"{line_revenue:.2f}",
            f"{staging_revenue:.2f}",
            staging_revenue == line_revenue,
        ),
        (
            "staging_sales COUNT(DISTINCT BillNo) == orders rows",
            str(order_count),
            str(staging_bills),
            staging_bills == order_count,
        ),
        (
            "staging_sales rows missing in line_items",
            "0",
            str(unmatched_staging),
            unmatched_staging == 0,
        ),
    ]

    table_rows = [
        (name, expected, actual, "PASS" if ok else "FAIL")
        for name, expected, actual, ok in checks
    ]
    all_passed = all(ok for _, _, _, ok in checks)
    return all_passed, table_rows


def print_reconciliation_table(rows: list[tuple[str, str, str, str]]) -> None:
    """Format and print the reconciliation table."""
    headers = ("Check", "Expected", "Actual", "Status")
    widths = [
        max(len(headers[i]), *(len(r[i]) for r in rows))
        for i in range(4)
    ]
    fmt = f"{{:<{widths[0]}}}  {{:>{widths[1]}}}  {{:>{widths[2]}}}  {{:<{widths[3]}}}"
    sep = "  ".join("-" * w for w in widths)
    print(fmt.format(*headers))
    print(sep)
    for row in rows:
        print(fmt.format(*row))


def main() -> None:
    all_passed, rows = run_validation()
    print_reconciliation_table(rows)
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
