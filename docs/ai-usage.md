# AI-Assisted Development Log

This log records how AI coding tools (Antigravity) were used during the build, what was reviewed by hand, and how each stage was verified.

---

## Phase 0 (fix) + Phase 1 & Phase 2 — CORS fix, Data Profiling, Schema, and Idempotent ETL

1. **Tool and task**
   - Antigravity:
     - Phase 0 fix: updated `backend/app/main.py` so `ALLOWED_ORIGIN` parses comma-separated origins.
     - Phase 1: generated `etl/convert_xlsx.py` and `etl/profile_check.py`.
     - Phase 2: generated `etl/schema.sql` (including `staging_sales`), `etl/indexes.sql`, `etl/transform.sql`, `etl/load.py` (ELT loader), `etl/validate.py`, `tests/test_etl.py`, and the README ETL section.

2. **What was reviewed by hand**
   - All SQL statements in `etl/schema.sql`, `etl/indexes.sql`, `etl/transform.sql`, `etl/load.py`, and `etl/validate.py` to confirm MariaDB/MySQL 8 compatibility, `InnoDB` + `utf8mb4` + `utf8mb4_unicode_ci`, `DECIMAL` money columns, bound SQL parameters, deterministic `ROW_NUMBER()` dimension IDs, `WEEKDAY()` (`0=Mon .. 6=Sun`), and secondary index creation after SQL transforms.
   - Metric definitions and aggregation logic: `orders` built at `BillNo` granularity (counting dip-only bills and 5-line bills as 1 order each), `line_items` preserving free-dip lines with `line_revenue = 0`, and `agg_daily` / `agg_daily_group` built via `INSERT ... SELECT ... GROUP BY`.
   - Staging-to-target reconciliation in `etl/validate.py` (`COUNT(*)`, `SUM(Price * Quantity)`, `COUNT(DISTINCT BillNo)`, and `NOT EXISTS` check against `line_items`).

3. **How it was verified**
   - `etl/profile_check.py`: all 18 `PLAN.md §1` assertions passed on `data/sales_clean.csv` (300,000 rows, 110,478 distinct bills, revenue 69,480,952, min/max timestamps, 6 outlets, 7 groups, 45 items, 3 order types, 4 settlements, 1 brand, 0 nulls/duplicates, 8,611 zero-price rows, 591 free-only bills, bill integrity).
   - `etl/load.py` run twice against a local MariaDB instance (`10.4.28-MariaDB` with `--local-infile=1`): completed in ~7.6–7.8 s via `LOAD DATA LOCAL INFILE` into `staging_sales` (~0.9–1.2 s) followed by `etl/transform.sql` (~5.0 s).
   - `etl/validate.py`: all 19 reconciliation checks passed after both runs (including all 4 `staging_sales` reconciliation checks).
   - `pytest tests/test_etl.py`: 3 passed (SQL script parsing, 20-row hand-built ELT transform & double-load idempotency on MariaDB exercising both `LOAD DATA LOCAL INFILE` and `batched executemany`, and `--drop-staging` behavior).
   - `pytest backend` (1 passed) and `ruff check etl tests/test_etl.py backend/app` (all checks passed).

4. **What the agent got wrong or changed during review**
   - `LINES` is a reserved keyword in MariaDB/MySQL; updated `agg_daily` and `agg_daily_group` definitions and `INSERT ... SELECT` queries to quote `` `lines` `` with backticks.
   - `Group` in `staging_sales` is also a SQL reserved word; quoted `` `Group` `` consistently in `etl/schema.sql`, `etl/transform.sql`, and `etl/load.py`.
   - Kept `tests/test_etl.py` outside `backend/tests/` because `backend/requirements.txt` does not include `pandas`/`openpyxl` for the backend CI job.

5. **Rules enforced**
   - Stop immediately if any computed number differs from `PLAN.md §1` (do not alter data or plan).
   - Never commit `data/` files or secrets.
   - Bind all SQL parameters; no string-formatting of values into SQL.
   - Do not touch any remote/hosted database during local development.

---

## Phase 3 — FastAPI Analytics Backend

1. **Tool and task**
   - Antigravity: implemented core API infrastructure (`config.py`, `db.py`, `security.py`, `cache.py`), shared filter validation and source router (`services/filters.py`, `services/source_router.py`), all Frappe-style report modules (`reports/filters.py`, `kpis.py`, `trend.py`, `breakdown.py`, `top_items.py`, `heatmap.py`, `records.py`), thin routers (`routers/*`, including streamed `/export.csv` and `/insights`), `services/insights.py` (`rules` default + `gemini`/`anthropic` fallback), `main.py` (GZip, CORS, timing middleware, startup cache warm-up, `slowapi` rate limits), and `backend/tests/test_api.py`.

2. **What was reviewed by hand**
   - Parameterized SQL in every report module (`bindparam(..., expanding=True)` for `IN` lists, plain `order_date` range predicates instead of `DATE(order_datetime)`).
   - Source-routing rules (`agg_daily` / `agg_daily_group` / `orders` vs `line_items` when `group_id` or `item_id` filters are active), `COUNT(DISTINCT bill_no)` order semantics, `aov_excl_free_only_bills`, zero-filled trend gaps, partial month detection, and `breakdown?by=group` omitting `orders`.
   - `X-Access-Key` verification using `secrets.compare_digest`, `ETag` + `Cache-Control` + `TTLCache` key normalization, and server-side cursor streaming on `/api/export.csv`.

3. **How it was verified**
   - `ruff check backend/app backend/tests/test_api.py` and `ruff check backend`: all checks passed.
   - `python -m pytest backend -v` against `sales_test` MariaDB fixture: 6 passed (`test_source_router_selects_expected_tables`, `test_sales_filters_rejects_inverted_dates`, `test_auth_requires_access_key`, `test_insights_llm_falls_back_to_rules`, `test_api_metrics_edge_cases_and_caching`, `test_health_answers_without_database`).
   - Live read-only smoke test of all `/api/*` endpoints, `/health`, `/docs`, and `/api/export.csv` against the 300,000-row `sales` database on `127.0.0.1:3307`: confirmed `records=300000`, `revenue=69480952.0`, `orders=110478`, `aov=628.91`, `aov_excl_free_only_bills=632.29`, partial months `['2025-06', '2026-06']`, and `300001` CSV lines exported.

4. **What the agent got wrong or changed during review**
   - Added `slowapi>=0.1.9` to `backend/requirements.txt` for `/export.csv` and `/insights` rate limiting.
   - Updated router dependencies and `Query()` defaults to `Annotated[...]` to satisfy Ruff `B008`.
   - Wrote the fixture CSV in `backend/tests/test_api.py` using Python's built-in `csv` module instead of `pandas` so backend CI remains independent of ETL packages.

5. **Rules enforced**
   - Bound parameters on all SQL queries; whitelisted `grain`, `by`, `metric`, `sort`; `date_from <= date_to` and unknown IDs return `422`.
   - No hosted/remote database touched.
