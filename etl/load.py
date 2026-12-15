"""Idempotent chunked ETL loader for Burger Town sales data."""

from __future__ import annotations

import argparse
import csv
import tempfile
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = REPO_ROOT / "data" / "sales_clean.csv"
DEFAULT_REJECTS = REPO_ROOT / "data" / "rejects.csv"
SCHEMA_SQL = Path(__file__).resolve().parent / "schema.sql"
INDEXES_SQL = Path(__file__).resolve().parent / "indexes.sql"

CHUNK_SIZE = 50_000
EXECUTEMANY_BATCH_SIZE = 5_000

REQUIRED_COLUMNS = (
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
TEXT_COLUMNS = ("Outlet_Name", "Group", "Order_Type", "Item", "Settlement", "Brand")
ALL_TABLES = (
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


@dataclass(frozen=True)
class Dimensions:
    outlets: dict[str, int]
    groups: dict[str, int]
    order_types: dict[str, int]
    settlements: dict[str, int]
    items: dict[str, tuple[int, int, Decimal]]  # item_name -> (item_id, group_id, list_price)


def create_etl_engine(
    database_url: str | None = None,
    *,
    db_ssl: bool | None = None,
    db_ssl_ca: str | None = None,
    local_infile: bool = True,
) -> Engine:
    """Build SQLAlchemy engine using the same env vars as backend/app/config.py."""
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
    """Execute all statements in a .sql file inside the given connection."""
    statements = parse_sql_statements(sql_path.read_text(encoding="utf-8"))
    for stmt in statements:
        conn.execute(text(stmt))


def clean_chunk(
    chunk: pd.DataFrame,
    seen_bills: dict[int, tuple[str, str, str, str]] | None = None,
    seen_items: dict[str, tuple[str, int]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate and clean a raw CSV chunk, returning (valid_df, rejects_df)."""
    df = chunk.copy()
    bill_headers = seen_bills if seen_bills is not None else {}
    item_defs = seen_items if seen_items is not None else {}

    for col in TEXT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else v)

    valid_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for row in df.to_dict(orient="records"):
        reason = _validate_row(row, bill_headers, item_defs)
        if reason is not None:
            rejected = dict(row)
            rejected["reject_reason"] = reason
            reject_rows.append(rejected)
        else:
            valid_rows.append(row)

    valid_df = pd.DataFrame(valid_rows, columns=list(REQUIRED_COLUMNS))
    rejects_df = pd.DataFrame(reject_rows, columns=[*REQUIRED_COLUMNS, "reject_reason"])
    return valid_df, rejects_df


def _validate_row(
    row: dict[str, Any],
    bill_headers: dict[int, tuple[str, str, str, str]],
    item_defs: dict[str, tuple[str, int]],
) -> str | None:
    for col in REQUIRED_COLUMNS:
        val = row.get(col)
        if val is None or pd.isna(val) or (isinstance(val, str) and val == ""):
            return f"missing_{col}"

    try:
        bill_no = int(str(row["BillNo"]).strip())
        price = int(str(row["Price"]).strip())
        quantity = int(str(row["Quantity"]).strip())
    except (ValueError, TypeError):
        return "invalid_integer"

    if bill_no <= 0 or price < 0 or quantity <= 0:
        return "out_of_range_numeric"

    dt = pd.to_datetime(str(row["Order_Datetime"]).strip(), format="%Y-%m-%d %H:%M:%S", errors="coerce")
    if pd.isna(dt):
        return "invalid_datetime"

    dt_str = dt.strftime("%Y-%m-%d %H:%M:%S")
    outlet = str(row["Outlet_Name"])
    group = str(row["Group"])
    order_type = str(row["Order_Type"])
    item = str(row["Item"])
    settlement = str(row["Settlement"])

    header = (outlet, dt_str, order_type, settlement)
    prev_header = bill_headers.get(bill_no)
    if prev_header is not None and prev_header != header:
        return "inconsistent_bill_header"
    bill_headers[bill_no] = header

    item_def = (group, price)
    prev_item = item_defs.get(item)
    if prev_item is not None and prev_item != item_def:
        return "inconsistent_item_definition"
    item_defs[item] = item_def

    row["BillNo"] = bill_no
    row["Price"] = price
    row["Quantity"] = quantity
    row["Order_Datetime"] = dt_str
    return None


def accumulate_bills(valid_df: pd.DataFrame, bill_acc: dict[int, dict[str, Any]]) -> None:
    """Aggregate valid line rows into per-BillNo order accumulators."""
    if valid_df.empty:
        return
    for row in valid_df.itertuples(index=False):
        bill_no = int(row.BillNo)
        price = int(row.Price)
        qty = int(row.Quantity)
        entry = bill_acc.get(bill_no)
        if entry is None:
            dt = pd.Timestamp(row.Order_Datetime)
            bill_acc[bill_no] = {
                "bill_no": bill_no,
                "outlet_name": row.Outlet_Name,
                "order_datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
                "order_date": dt.strftime("%Y-%m-%d"),
                "order_hour": int(dt.hour),
                "order_dow": int(dt.day_of_week),
                "order_type_name": row.Order_Type,
                "settlement_name": row.Settlement,
                "line_count": 1,
                "total_qty": qty,
                "bill_total": price * qty,
            }
        else:
            entry["line_count"] += 1
            entry["total_qty"] += qty
            entry["bill_total"] += price * qty


def build_dimensions(
    outlets: set[str],
    groups: set[str],
    order_types: set[str],
    settlements: set[str],
    item_defs: dict[str, tuple[str, int]],
) -> Dimensions:
    """Assign deterministic sorted 1-based integer IDs to all dimensions."""
    outlet_map = {name: idx for idx, name in enumerate(sorted(outlets), start=1)}
    group_map = {name: idx for idx, name in enumerate(sorted(groups), start=1)}
    order_type_map = {name: idx for idx, name in enumerate(sorted(order_types), start=1)}
    settlement_map = {name: idx for idx, name in enumerate(sorted(settlements), start=1)}
    item_map = {
        name: (idx, group_map[item_defs[name][0]], Decimal(item_defs[name][1]))
        for idx, name in enumerate(sorted(item_defs), start=1)
    }
    return Dimensions(
        outlets=outlet_map,
        groups=group_map,
        order_types=order_type_map,
        settlements=settlement_map,
        items=item_map,
    )


def build_orders_records(
    bill_acc: dict[int, dict[str, Any]],
    dims: Dimensions,
) -> list[dict[str, Any]]:
    """Convert bill accumulators into records ready for the orders table."""
    records: list[dict[str, Any]] = []
    for bill_no in sorted(bill_acc):
        entry = bill_acc[bill_no]
        records.append(
            {
                "bill_no": entry["bill_no"],
                "outlet_id": dims.outlets[entry["outlet_name"]],
                "order_datetime": entry["order_datetime"],
                "order_date": entry["order_date"],
                "order_hour": entry["order_hour"],
                "order_dow": entry["order_dow"],
                "order_type_id": dims.order_types[entry["order_type_name"]],
                "settlement_id": dims.settlements[entry["settlement_name"]],
                "line_count": entry["line_count"],
                "total_qty": entry["total_qty"],
                "bill_total": entry["bill_total"],
            }
        )
    return records


def build_line_items_records(valid_df: pd.DataFrame, dims: Dimensions) -> list[dict[str, Any]]:
    """Transform valid rows into denormalized records ready for the line_items table."""
    if valid_df.empty:
        return []
    records: list[dict[str, Any]] = []
    for row in valid_df.itertuples(index=False):
        item_id, group_id, _ = dims.items[row.Item]
        dt_str = str(row.Order_Datetime)
        price = int(row.Price)
        qty = int(row.Quantity)
        records.append(
            {
                "bill_no": int(row.BillNo),
                "order_datetime": dt_str,
                "order_date": dt_str[:10],
                "outlet_id": dims.outlets[row.Outlet_Name],
                "order_type_id": dims.order_types[row.Order_Type],
                "settlement_id": dims.settlements[row.Settlement],
                "group_id": group_id,
                "item_id": item_id,
                "price": price,
                "quantity": qty,
                "line_revenue": price * qty,
            }
        )
    return records


def _insert_dimensions(conn: Connection, dims: Dimensions) -> None:
    conn.execute(
        text("INSERT INTO dim_outlet (outlet_id, outlet_name) VALUES (:id, :name)"),
        [{"id": idx, "name": name} for name, idx in dims.outlets.items()],
    )
    conn.execute(
        text("INSERT INTO dim_group (group_id, group_name) VALUES (:id, :name)"),
        [{"id": idx, "name": name} for name, idx in dims.groups.items()],
    )
    conn.execute(
        text("INSERT INTO dim_order_type (order_type_id, name) VALUES (:id, :name)"),
        [{"id": idx, "name": name} for name, idx in dims.order_types.items()],
    )
    conn.execute(
        text("INSERT INTO dim_settlement (settlement_id, name) VALUES (:id, :name)"),
        [{"id": idx, "name": name} for name, idx in dims.settlements.items()],
    )
    conn.execute(
        text(
            "INSERT INTO dim_item (item_id, item_name, group_id, list_price) "
            "VALUES (:item_id, :item_name, :group_id, :list_price)"
        ),
        [
            {
                "item_id": item_id,
                "item_name": item_name,
                "group_id": group_id,
                "list_price": list_price,
            }
            for item_name, (item_id, group_id, list_price) in dims.items.items()
        ],
    )


def _bulk_insert_rows(
    conn: Connection,
    table_name: str,
    columns: tuple[str, ...],
    rows: list[dict[str, Any]],
    *,
    try_local_infile: bool,
    truncate_on_fallback: bool = True,
) -> str:
    """Bulk load rows into table_name, trying LOAD DATA LOCAL INFILE then executemany."""
    if not rows:
        return "empty"

    col_list = ", ".join(columns)
    if try_local_infile:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".csv",
                delete=False,
                newline="",
                encoding="utf-8",
            ) as tmp:
                tmp_path = Path(tmp.name)
                writer = csv.writer(tmp, lineterminator="\n")
                for row in rows:
                    writer.writerow([row[c] for c in columns])

            load_sql = (
                f"LOAD DATA LOCAL INFILE :path INTO TABLE {table_name} "
                f"FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' ({col_list})"
            )
            conn.execute(text(load_sql), {"path": str(tmp_path)})
            return "LOAD DATA LOCAL INFILE"
        except Exception as exc:  # noqa: BLE001
            print(
                f"  [fallback] {table_name}: LOAD DATA LOCAL INFILE failed ({exc}); "
                f"using batched executemany (batch_size={EXECUTEMANY_BATCH_SIZE})",
                flush=True,
            )
            if truncate_on_fallback:
                conn.execute(text(f"TRUNCATE TABLE {table_name}"))
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    placeholders = ", ".join(f":{c}" for c in columns)
    insert_sql = text(f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders})")
    for start in range(0, len(rows), EXECUTEMANY_BATCH_SIZE):
        conn.execute(insert_sql, rows[start : start + EXECUTEMANY_BATCH_SIZE])
    return f"batched executemany (batch_size={EXECUTEMANY_BATCH_SIZE})"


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


def _analyze_tables(conn: Connection) -> None:
    table_list = ", ".join(ALL_TABLES)
    conn.execute(text(f"ANALYZE TABLE {table_list}"))


def load_csv(
    csv_path: Path = DEFAULT_CSV,
    engine: Engine | None = None,
    *,
    rejects_path: Path = DEFAULT_REJECTS,
    chunk_size: int = CHUNK_SIZE,
    allow_local_infile: bool = True,
) -> dict[str, Any]:
    """Run the full idempotent ETL load from CSV into MariaDB."""
    t_start = time.perf_counter()
    if engine is None:
        engine = create_etl_engine(local_infile=allow_local_infile)

    print("[1/7] Dropping and recreating tables from etl/schema.sql...", flush=True)
    with engine.begin() as conn:
        execute_sql_file(conn, SCHEMA_SQL)

    print(f"[2/7] Scanning {csv_path} in chunks of {chunk_size:,} rows...", flush=True)
    seen_bills: dict[int, tuple[str, str, str, str]] = {}
    seen_items: dict[str, tuple[str, int]] = {}
    bill_acc: dict[int, dict[str, Any]] = {}
    outlets: set[str] = set()
    groups: set[str] = set()
    order_types: set[str] = set()
    settlements: set[str] = set()
    all_rejects: list[pd.DataFrame] = []
    valid_row_count = 0

    csv_dtypes = {col: "string" for col in REQUIRED_COLUMNS}
    for chunk in pd.read_csv(csv_path, chunksize=chunk_size, dtype=csv_dtypes, keep_default_na=True):
        valid_df, rejects_df = clean_chunk(chunk, seen_bills=seen_bills, seen_items=seen_items)
        if not rejects_df.empty:
            all_rejects.append(rejects_df)
        if not valid_df.empty:
            valid_row_count += len(valid_df)
            outlets.update(valid_df["Outlet_Name"].unique())
            groups.update(valid_df["Group"].unique())
            order_types.update(valid_df["Order_Type"].unique())
            settlements.update(valid_df["Settlement"].unique())
            accumulate_bills(valid_df, bill_acc)

    rejects_df_all = (
        pd.concat(all_rejects, ignore_index=True)
        if all_rejects
        else pd.DataFrame(columns=[*REQUIRED_COLUMNS, "reject_reason"])
    )
    rejects_path.parent.mkdir(parents=True, exist_ok=True)
    rejects_df_all.to_csv(rejects_path, index=False)

    dims = build_dimensions(outlets, groups, order_types, settlements, seen_items)
    orders_rows = build_orders_records(bill_acc, dims)

    print(
        f"[3/7] Inserting dimensions (outlets={len(dims.outlets)}, groups={len(dims.groups)}, "
        f"items={len(dims.items)}, order_types={len(dims.order_types)}, "
        f"settlements={len(dims.settlements)})...",
        flush=True,
    )
    with engine.begin() as conn:
        _insert_dimensions(conn, dims)

    orders_cols = (
        "bill_no",
        "outlet_id",
        "order_datetime",
        "order_date",
        "order_hour",
        "order_dow",
        "order_type_id",
        "settlement_id",
        "line_count",
        "total_qty",
        "bill_total",
    )
    t_orders = time.perf_counter()
    with engine.begin() as conn:
        orders_path = _bulk_insert_rows(
            conn,
            "orders",
            orders_cols,
            orders_rows,
            try_local_infile=allow_local_infile,
        )
    orders_elapsed = time.perf_counter() - t_orders
    print(
        f"[4/7] Loaded {len(orders_rows):,} orders via {orders_path} in {orders_elapsed:.2f} s.",
        flush=True,
    )

    line_cols = (
        "bill_no",
        "order_datetime",
        "order_date",
        "outlet_id",
        "order_type_id",
        "settlement_id",
        "group_id",
        "item_id",
        "price",
        "quantity",
        "line_revenue",
    )
    t_lines = time.perf_counter()
    line_load_paths: set[str] = set()
    use_local_for_lines = allow_local_infile and orders_path == "LOAD DATA LOCAL INFILE"
    seen_bills_pass2: dict[int, tuple[str, str, str, str]] = {}
    seen_items_pass2: dict[str, tuple[str, int]] = {}

    with engine.begin() as conn:
        for chunk in pd.read_csv(
            csv_path, chunksize=chunk_size, dtype=csv_dtypes, keep_default_na=True
        ):
            valid_df, _ = clean_chunk(
                chunk, seen_bills=seen_bills_pass2, seen_items=seen_items_pass2
            )
            if valid_df.empty:
                continue
            line_rows = build_line_items_records(valid_df, dims)
            path_used = _bulk_insert_rows(
                conn,
                "line_items",
                line_cols,
                line_rows,
                try_local_infile=use_local_for_lines,
                truncate_on_fallback=False,
            )
            if path_used != "LOAD DATA LOCAL INFILE" and use_local_for_lines:
                # Restart line_items cleanly if mid-load fallback triggered
                conn.execute(text("TRUNCATE TABLE line_items"))
                use_local_for_lines = False
                line_load_paths.clear()
                break
            line_load_paths.add(path_used)

        if not use_local_for_lines and not line_load_paths:
            seen_bills_retry: dict[int, tuple[str, str, str, str]] = {}
            seen_items_retry: dict[str, tuple[str, int]] = {}
            for chunk in pd.read_csv(
                csv_path, chunksize=chunk_size, dtype=csv_dtypes, keep_default_na=True
            ):
                valid_df, _ = clean_chunk(
                    chunk, seen_bills=seen_bills_retry, seen_items=seen_items_retry
                )
                if valid_df.empty:
                    continue
                line_rows = build_line_items_records(valid_df, dims)
                path_used = _bulk_insert_rows(
                    conn,
                    "line_items",
                    line_cols,
                    line_rows,
                    try_local_infile=False,
                    truncate_on_fallback=False,
                )
                line_load_paths.add(path_used)

    lines_elapsed = time.perf_counter() - t_lines
    lines_method = ", ".join(sorted(line_load_paths)) or "empty"
    print(
        f"[5/7] Loaded {valid_row_count:,} line_items via {lines_method} in {lines_elapsed:.2f} s.",
        flush=True,
    )

    print("[6/7] Creating secondary indexes and building daily rollups...", flush=True)
    with engine.begin() as conn:
        execute_sql_file(conn, INDEXES_SQL)
        _build_rollups(conn)

    print("[7/7] Running ANALYZE TABLE on all tables...", flush=True)
    with engine.begin() as conn:
        _analyze_tables(conn)

    total_elapsed = time.perf_counter() - t_start
    reject_count = len(rejects_df_all)
    print(
        f"ETL complete in {total_elapsed:.2f} s — "
        f"orders={len(orders_rows):,}, line_items={valid_row_count:,}, "
        f"rejects={reject_count:,}, load_path={lines_method}",
        flush=True,
    )
    return {
        "orders": len(orders_rows),
        "line_items": valid_row_count,
        "rejects": reject_count,
        "orders_method": orders_path,
        "line_items_method": lines_method,
        "elapsed_seconds": total_elapsed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Idempotent ETL loader for Burger Town sales data")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--rejects", type=Path, default=DEFAULT_REJECTS)
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE)
    parser.add_argument(
        "--no-local-infile",
        action="store_true",
        help="Disable LOAD DATA LOCAL INFILE and use batched executemany directly",
    )
    args = parser.parse_args()
    load_csv(
        csv_path=args.csv,
        rejects_path=args.rejects,
        chunk_size=args.chunk_size,
        allow_local_infile=not args.no_local_infile,
    )


if __name__ == "__main__":
    main()
