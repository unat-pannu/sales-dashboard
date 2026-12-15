"""Idempotent ELT loader: CSV -> staging_sales -> SQL transforms -> star schema + rollups."""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = REPO_ROOT / "data" / "sales_clean.csv"
SCHEMA_SQL = Path(__file__).resolve().parent / "schema.sql"
TRANSFORM_SQL = Path(__file__).resolve().parent / "transform.sql"
INDEXES_SQL = Path(__file__).resolve().parent / "indexes.sql"

EXECUTEMANY_BATCH_SIZE = 5_000

STAGING_COLUMNS = (
    "BillNo",
    "Outlet_Name",
    "Order_Datetime",
    "Group",
    "Order_Type",
    "Item",
    "Price",
    "Quantity",
    "Settlement",
    "Brand",
)
ALL_TABLES = (
    "staging_sales",
    "dim_outlet",
    "dim_group",
    "dim_order_type",
    "dim_settlement",
    "dim_item",
    "orders",
    "line_items",
    "agg_daily",
    "agg_daily_group",
)


class ETLSettings(BaseSettings):
    """Database connection settings matching backend/app/config.py."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    db_ssl: bool = False
    db_ssl_ca: str = ""


def create_etl_engine(
    database_url: str | None = None,
    *,
    db_ssl: bool | None = None,
    db_ssl_ca: str | None = None,
    local_infile: bool = True,
) -> Engine:
    """Build SQLAlchemy engine using DATABASE_URL / DB_SSL / DB_SSL_CA."""
    settings = ETLSettings()
    url = database_url if database_url is not None else settings.database_url
    if not url:
        raise ValueError("DATABASE_URL must be set in environment or .env")

    use_ssl = settings.db_ssl if db_ssl is None else db_ssl
    ca_path = settings.db_ssl_ca if db_ssl_ca is None else db_ssl_ca

    connect_args: dict[str, Any] = {}
    if url.startswith("mysql"):
        connect_args["local_infile"] = local_infile
        if use_ssl:
            connect_args["ssl"] = {"ca": ca_path} if ca_path else {}

    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def parse_sql_statements(sql_text: str) -> list[str]:
    """Strip SQL line comments and split into executable statements."""
    cleaned_lines = [
        line for line in sql_text.splitlines() if not line.lstrip().startswith("--")
    ]
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def execute_sql_file(conn: Connection, sql_path: Path) -> None:
    """Execute all statements in a .sql file in order."""
    for stmt in parse_sql_statements(sql_path.read_text(encoding="utf-8")):
        conn.execute(text(stmt))


def _load_staging(
    conn: Connection,
    csv_path: Path,
    *,
    allow_local_infile: bool,
) -> tuple[str, int]:
    """Load sales_clean.csv into staging_sales via LOAD DATA LOCAL INFILE or executemany."""
    if allow_local_infile:
        try:
            load_sql = (
                "LOAD DATA LOCAL INFILE :path INTO TABLE staging_sales "
                "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' "
                "LINES TERMINATED BY '\\n' IGNORE 1 LINES "
                "(BillNo, Outlet_Name, Order_Datetime, `Group`, Order_Type, "
                "Item, Price, Quantity, Settlement, Brand)"
            )
            conn.execute(text(load_sql), {"path": str(csv_path.resolve())})
            count = int(conn.execute(text("SELECT COUNT(*) FROM staging_sales")).scalar_one())
            return "LOAD DATA LOCAL INFILE", count
        except Exception as exc:  # noqa: BLE001
            print(
                f"  [fallback] LOAD DATA LOCAL INFILE failed ({exc}); "
                f"falling back to batched executemany (batch_size={EXECUTEMANY_BATCH_SIZE})",
                flush=True,
            )
            conn.execute(text("TRUNCATE TABLE staging_sales"))

    insert_sql = text(
        "INSERT INTO staging_sales "
        "(BillNo, Outlet_Name, Order_Datetime, `Group`, Order_Type, "
        "Item, Price, Quantity, Settlement, Brand) "
        "VALUES (:BillNo, :Outlet_Name, :Order_Datetime, :Group, :Order_Type, "
        ":Item, :Price, :Quantity, :Settlement, :Brand)"
    )

    total = 0
    batch: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            batch.append(
                {
                    "BillNo": int(row["BillNo"]),
                    "Outlet_Name": row["Outlet_Name"].strip(),
                    "Order_Datetime": row["Order_Datetime"].strip(),
                    "Group": row["Group"].strip(),
                    "Order_Type": row["Order_Type"].strip(),
                    "Item": row["Item"].strip(),
                    "Price": int(row["Price"]),
                    "Quantity": int(row["Quantity"]),
                    "Settlement": row["Settlement"].strip(),
                    "Brand": row["Brand"].strip(),
                }
            )
            if len(batch) >= EXECUTEMANY_BATCH_SIZE:
                conn.execute(insert_sql, batch)
                total += len(batch)
                batch.clear()
        if batch:
            conn.execute(insert_sql, batch)
            total += len(batch)

    return f"batched executemany (batch_size={EXECUTEMANY_BATCH_SIZE})", total


def _build_rollups(conn: Connection) -> None:
    conn.execute(
        text(
            "INSERT INTO agg_daily "
            "(order_date, outlet_id, order_type_id, settlement_id, orders, revenue, qty, `lines`) "
            "SELECT order_date, outlet_id, order_type_id, settlement_id, "
            "COUNT(*) AS orders, SUM(bill_total) AS revenue, "
            "SUM(total_qty) AS qty, SUM(line_count) AS `lines` "
            "FROM orders "
            "GROUP BY order_date, outlet_id, order_type_id, settlement_id"
        )
    )
    conn.execute(
        text(
            "INSERT INTO agg_daily_group "
            "(order_date, outlet_id, order_type_id, settlement_id, group_id, revenue, qty, `lines`) "
            "SELECT order_date, outlet_id, order_type_id, settlement_id, group_id, "
            "SUM(line_revenue) AS revenue, SUM(quantity) AS qty, COUNT(*) AS `lines` "
            "FROM line_items "
            "GROUP BY order_date, outlet_id, order_type_id, settlement_id, group_id"
        )
    )


def _analyze_tables(conn: Connection, *, include_staging: bool) -> None:
    tables = ALL_TABLES if include_staging else tuple(t for t in ALL_TABLES if t != "staging_sales")
    conn.execute(text(f"ANALYZE TABLE {', '.join(tables)}"))


def load_csv(
    csv_path: Path = DEFAULT_CSV,
    engine: Engine | None = None,
    *,
    allow_local_infile: bool = True,
    drop_staging: bool = False,
) -> dict[str, Any]:
    """Run the idempotent ELT pipeline from sales_clean.csv into MariaDB."""
    t_start = time.perf_counter()
    if engine is None:
        engine = create_etl_engine(local_infile=allow_local_infile)

    print("[1/5] Dropping and recreating all tables from etl/schema.sql...", flush=True)
    with engine.begin() as conn:
        execute_sql_file(conn, SCHEMA_SQL)

    print(f"[2/5] Loading {csv_path} into staging_sales...", flush=True)
    t_stage = time.perf_counter()
    with engine.begin() as conn:
        load_path, staging_rows = _load_staging(
            conn, csv_path, allow_local_infile=allow_local_infile
        )
    stage_elapsed = time.perf_counter() - t_stage
    print(
        f"  Loaded {staging_rows:,} staging rows via {load_path} in {stage_elapsed:.2f} s.",
        flush=True,
    )

    print("[3/5] Running SQL transforms from etl/transform.sql...", flush=True)
    t_tx = time.perf_counter()
    with engine.begin() as conn:
        execute_sql_file(conn, TRANSFORM_SQL)
        orders_count = int(conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one())
        line_items_count = int(conn.execute(text("SELECT COUNT(*) FROM line_items")).scalar_one())
    tx_elapsed = time.perf_counter() - t_tx
    print(
        f"  Transformed {orders_count:,} orders and {line_items_count:,} line_items "
        f"in {tx_elapsed:.2f} s.",
        flush=True,
    )

    print("[4/5] Applying indexes, building rollups, and running ANALYZE TABLE...", flush=True)
    with engine.begin() as conn:
        execute_sql_file(conn, INDEXES_SQL)
        _build_rollups(conn)
        if drop_staging:
            conn.execute(text("DROP TABLE IF EXISTS staging_sales"))
        _analyze_tables(conn, include_staging=not drop_staging)

    total_elapsed = time.perf_counter() - t_start
    staging_state = "dropped (--drop-staging)" if drop_staging else "kept (audit trail)"
    print(
        f"[5/5] ELT complete in {total_elapsed:.2f} s — "
        f"staging={staging_rows:,} ({staging_state}), orders={orders_count:,}, "
        f"line_items={line_items_count:,}, load_path={load_path}",
        flush=True,
    )
    return {
        "staging_rows": staging_rows,
        "orders": orders_count,
        "line_items": line_items_count,
        "load_path": load_path,
        "load_seconds": stage_elapsed,
        "transform_seconds": tx_elapsed,
        "elapsed_seconds": total_elapsed,
        "staging_kept": not drop_staging,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Idempotent ELT loader for Burger Town sales data")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument(
        "--no-local-infile",
        action="store_true",
        help="Disable LOAD DATA LOCAL INFILE and use batched executemany directly",
    )
    parser.add_argument(
        "--drop-staging",
        action="store_true",
        help="Drop staging_sales after transform and rollups complete",
    )
    args = parser.parse_args()
    load_csv(
        csv_path=args.csv,
        allow_local_infile=not args.no_local_infile,
        drop_staging=args.drop_staging,
    )


if __name__ == "__main__":
    main()
