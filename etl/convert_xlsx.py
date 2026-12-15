"""Convert raw data/data.xlsx into clean ISO-formatted data/sales_clean.csv."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = REPO_ROOT / "data" / "data.xlsx"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "sales_clean.csv"

INT_COLUMNS = ("BillNo", "Price", "Quantity")
TEXT_COLUMNS = ("Outlet_Name", "Group", "Order_Type", "Item", "Settlement", "Brand")


def convert_xlsx(input_path: Path = DEFAULT_INPUT, output_path: Path = DEFAULT_OUTPUT) -> pd.DataFrame:
    """Read Excel source, clean types and whitespace, and write sales_clean.csv."""
    t0 = time.perf_counter()
    print(f"[1/4] Reading {input_path} (this typically takes ~40 s)...", flush=True)
    df = pd.read_excel(input_path, engine="openpyxl")
    print(f"[2/4] Loaded {len(df):,} rows in {time.perf_counter() - t0:.1f} s. Cleaning columns...", flush=True)

    for col in TEXT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else v)

    for col in INT_COLUMNS:
        numeric = pd.to_numeric(df[col], errors="raise")
        if not ((numeric.dropna() % 1) == 0).all():
            raise ValueError(f"Column {col} contains non-integer values")
        df[col] = numeric.astype("Int64")

    dt = pd.to_datetime(df["Order_Datetime"], errors="raise")
    df["Order_Datetime"] = dt.dt.strftime("%Y-%m-%d %H:%M:%S")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[3/4] Writing {output_path}...", flush=True)
    df.to_csv(output_path, index=False)

    distinct_bills = int(df["BillNo"].nunique(dropna=True))
    min_dt = dt.min().strftime("%Y-%m-%d %H:%M:%S")
    max_dt = dt.max().strftime("%Y-%m-%d %H:%M:%S")
    print(
        f"[4/4] Done in {time.perf_counter() - t0:.1f} s — "
        f"rows: {len(df):,}, distinct bills: {distinct_bills:,}, "
        f"date range: {min_dt} -> {max_dt}",
        flush=True,
    )
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert data.xlsx to sales_clean.csv")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    convert_xlsx(args.input, args.output)


if __name__ == "__main__":
    main()
