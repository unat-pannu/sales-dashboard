"""Benchmark API endpoints (cold, warm, cached) and capture EXPLAIN plans."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.cache import clear_caches  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import get_engine, set_engine  # noqa: E402
from app.main import app  # noqa: E402
from etl.load import create_etl_engine  # noqa: E402

ENDPOINTS = [
    "/api/filters",
    "/api/kpis",
    "/api/trend?grain=day",
    "/api/trend?grain=month",
    "/api/breakdown?by=group",
    "/api/breakdown?by=outlet",
    "/api/top-items?limit=10&metric=revenue",
    "/api/heatmap",
    "/api/records?size=50",
    "/api/insights",
]

EXPLAIN_QUERIES = [
    (
        "orders_kpi_filtered",
        "EXPLAIN SELECT COUNT(*), SUM(bill_total) FROM orders "
        "WHERE order_date >= '2026-01-01' AND order_date <= '2026-03-31' AND outlet_id IN (1, 2)",
    ),
    (
        "orders_heatmap",
        "EXPLAIN SELECT order_dow, order_hour, COUNT(*) FROM orders "
        "WHERE order_date >= '2026-01-01' AND order_date <= '2026-03-31' "
        "GROUP BY order_dow, order_hour",
    ),
    (
        "line_items_group_filtered",
        "EXPLAIN SELECT COUNT(DISTINCT bill_no), SUM(line_revenue) FROM line_items "
        "WHERE order_date >= '2026-01-01' AND order_date <= '2026-03-31' AND group_id IN (1)",
    ),
    (
        "line_items_top_items",
        "EXPLAIN SELECT i.item_id, i.item_name, SUM(li.line_revenue) AS revenue "
        "FROM line_items li JOIN dim_item i ON i.item_id = li.item_id "
        "WHERE li.order_date >= '2026-01-01' AND li.order_date <= '2026-03-31' "
        "GROUP BY i.item_id, i.item_name ORDER BY revenue DESC LIMIT 10",
    ),
    (
        "line_items_records_keyset",
        "EXPLAIN SELECT li.line_id, li.bill_no, li.line_revenue "
        "FROM line_items li WHERE li.line_id > 1000 ORDER BY li.line_id ASC LIMIT 51",
    ),
]


def run_benchmarks(db_url: str) -> tuple[list[dict], list[tuple[str, list[dict]]], float, float]:
    engine = create_etl_engine(db_url, local_infile=False)
    set_engine(engine)
    settings.access_key = os.environ.get("ACCESS_KEY", "bench-key")
    headers = {"X-Access-Key": settings.access_key}

    timings: list[dict] = []
    with TestClient(app) as client:
        for ep in ENDPOINTS:
            clear_caches()
            t0 = time.perf_counter()
            r_cold = client.get(ep, headers=headers)
            cold_ms = (time.perf_counter() - t0) * 1000.0
            assert r_cold.status_code == 200, (ep, r_cold.text)

            clear_caches()
            t1 = time.perf_counter()
            r_warm = client.get(ep, headers=headers)
            warm_ms = (time.perf_counter() - t1) * 1000.0
            assert r_warm.status_code == 200

            t2 = time.perf_counter()
            r_cached = client.get(ep, headers=headers)
            cached_ms = (time.perf_counter() - t2) * 1000.0
            assert r_cached.status_code == 200
            assert r_cached.headers.get("X-Cache") == "HIT"

            timings.append(
                {
                    "endpoint": ep,
                    "cold_ms": round(cold_ms, 1),
                    "warm_ms": round(warm_ms, 1),
                    "cached_ms": round(cached_ms, 2),
                }
            )

    explains: list[tuple[str, list[dict]]] = []
    with engine.connect() as conn:
        for name, sql in EXPLAIN_QUERIES:
            rows = [dict(r) for r in conn.execute(text(sql)).mappings().all()]
            explains.append((name, rows))

        # Rollup vs live line_items comparison
        t_r0 = time.perf_counter()
        conn.execute(
            text("SELECT SUM(orders), SUM(revenue) FROM agg_daily")
        ).one()
        rollup_ms = (time.perf_counter() - t_r0) * 1000.0

        t_l0 = time.perf_counter()
        conn.execute(
            text("SELECT COUNT(DISTINCT bill_no), SUM(line_revenue) FROM line_items")
        ).one()
        live_ms = (time.perf_counter() - t_l0) * 1000.0

    set_engine(get_engine())
    return timings, explains, round(rollup_ms, 2), round(live_ms, 2)


def write_markdown(
    timings: list[dict],
    explains: list[tuple[str, list[dict]]],
    rollup_ms: float,
    live_ms: float,
    out_path: Path,
) -> None:
    lines = [
        "# Benchmarks & EXPLAIN Analysis",
        "",
        "Measured against local MariaDB `10.4.28-MariaDB` (`127.0.0.1:3307`, 300,000 `line_items`, 110,478 `orders`).",
        "",
        "## Endpoint Timings",
        "",
        "| Endpoint | Cold (ms) | Warm DB (ms) | Cached (ms) |",
        "|---|---:|---:|---:|",
    ]
    for t in timings:
        lines.append(
            f"| `{t['endpoint']}` | {t['cold_ms']:.1f} | {t['warm_ms']:.1f} | {t['cached_ms']:.2f} |"
        )

    lines.extend(
        [
            "",
            "## Rollup vs Live Fact Table",
            "",
            f"- `agg_daily` full-range KPIs: **{rollup_ms:.2f} ms**",
            f"- `line_items` full-range `COUNT(DISTINCT bill_no)`: **{live_ms:.2f} ms**",
            f"- Speedup: **{live_ms / max(rollup_ms, 0.01):.1f}x** faster with `agg_daily` (rollups kept).",
            "",
            "## EXPLAIN Plans",
            "",
        ]
    )

    for name, rows in explains:
        lines.append(f"### `{name}`")
        lines.append("")
        lines.append("| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |")
        lines.append("|---|---|---|---|---|---|---|---:|---|")
        for r in rows:
            lines.append(
                f"| {r.get('id')} | {r.get('select_type')} | {r.get('table')} | "
                f"{r.get('type')} | {r.get('possible_keys')} | {r.get('key')} | "
                f"{r.get('key_len')} | {r.get('rows')} | {r.get('Extra')} |"
            )
        lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    db_url = os.environ.get("DATABASE_URL", "mysql+pymysql://sales:sales@127.0.0.1:3307/sales")
    timings, explains, rollup_ms, live_ms = run_benchmarks(db_url)
    out = REPO_ROOT / "docs" / "benchmarks.md"
    write_markdown(timings, explains, rollup_ms, live_ms, out)
    print(f"Wrote {out} ({len(timings)} endpoints, rollup={rollup_ms}ms vs live={live_ms}ms)")


if __name__ == "__main__":
    main()
