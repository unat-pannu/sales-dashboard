# Burger Town · Sales Analytics

An analytics dashboard over 300,000 point-of-sale line items (110,478 orders) from six Burger Town outlets, covering June 2025 to June 2026. It is a FastAPI backend (MariaDB locally, TiDB Cloud in production), a React + TypeScript frontend, and an ELT pipeline that loads the source workbook and checks it against known totals.

|                               |                                                                                                                                      |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| **Live dashboard**            | https://sales-dashboard-seven-gules.vercel.app                                                                                       |
| **One-click link (with key)** | `https://sales-dashboard-seven-gules.vercel.app/?key=12345678`                                                                       |
| **Demo access key**           | `12345678`. Enter it on the first screen, or open `https://sales-dashboard-seven-gules.vercel.app/?key=12345678` to skip the prompt. |
| **API docs (Swagger)**        | `https://sales-dashboard-6gf3.onrender.com/docs`                                                                                     |
| **Screenshot**                | `docs/screenshot.png`                                                                                                                |

---

## Contents

1. [What it does](#what-it-does)
2. [Architecture and data flow](#architecture-and-data-flow)
3. [Quick start (local)](#quick-start-local)
4. [ETL pipeline](#etl-pipeline)
5. [Deployment](#deployment)
6. [Metric definitions](#metric-definitions)
7. [Assumptions and data notes](#assumptions-and-data-notes)
8. [Decisions and trade-offs](#decisions-and-trade-offs)
9. [API reference](#api-reference)
10. [Testing and CI](#testing-and-ci)
11. [Benchmarks](#benchmarks)
12. [Scaling: what I'd change at 10M+ rows](#scaling-what-id-change-at-10m-rows)
13. [Known limitations](#known-limitations)
14. [Bonus features](#bonus-features)
15. [AI-assisted development](#ai-assisted-development)
16. [Repository layout](#repository-layout)

---

## What it does

- **KPI cards:** records (line items), revenue, orders, average order value (AOV), items per order.
- **Trend:** revenue and orders by day, week or month. Partial months (June 2025 starts on the 17th, June 2026 ends on the 16th) are marked.
- **Breakdowns:** revenue and quantity by item group, outlet, order type and settlement method.
- **Top items and a weekday × hour heatmap**, to show peak times.
- **Records table:** paginated line items with "Load more".
- **CSV export** of the current filtered view.
- **Filters:** date range, outlet, group, order type and settlement. They are stored in the URL, so a filtered view can be shared.

## Architecture and data flow

```
data.xlsx (source, not committed)
   │  etl/convert_xlsx.py   ─ xlsx → clean CSV (types, ISO datetimes, whitespace)
   ▼
sales_clean.csv
   │  etl/load.py           ─ LOAD DATA LOCAL INFILE (fallback: batched inserts)
   ▼
staging_sales  (raw audit trail, no keys)
   │  etl/transform.sql     ─ dimensions, orders (1 row per bill), line_items
   │  etl/indexes.sql       ─ secondary indexes, created after the bulk load
   │  rollups               ─ agg_daily, agg_daily_group
   │  ANALYZE TABLE
   ▼
MariaDB  ──►  FastAPI (report functions, TTL cache, access key)
                  │
                  ▼
            React + Vite + TypeScript (Recharts, TanStack Query)
```

**Layers**

- **ETL (ELT):** Python does only what SQL shouldn't: convert the workbook and check types. The load is a raw copy into staging, and SQL builds the model. Validation runs against staging and the final tables.
- **Storage:** a star-style model. Dimension tables hold names and integer IDs. `orders` has one row per bill (for order-level metrics). `line_items` has one row per product line (for item and category metrics). Filter columns are copied onto `line_items`, so filtered queries need no joins.
- **Rollups:** `agg_daily` (orders, revenue, quantity by day and filter dimensions) and `agg_daily_group` (revenue and quantity by day and group). The default dashboard reads these.
- **API:** each analytics query is a report function, `execute(filters) → {columns, data}`, in `backend/app/reports/`. Routers only validate, call the function, cache and return. A single source router chooses the rollup or the line-level table.
- **Frontend:** a filter bar, KPI cards, charts and a table. Every request sends the access key in the `X-Access-Key` header.

## Quick start (local)

**Requirements:** Python 3.12, Node.js 20+, Docker Desktop (or a local MariaDB, see below).

```bash
# 1. Clone and configure
git clone https://github.com/unat-pannu/sales-dashboard.git
cd sales-dashboard
cp .env.example .env            # then set the values (see "Environment variables")

# 2. Start the database
docker compose up -d mariadb

# 3. Python environment
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r backend/requirements.txt

# 4. Load the data (needs data/data.xlsx, see ETL below)
python etl/convert_xlsx.py
python etl/load.py
python etl/validate.py

# 5. Run the API
uvicorn app.main:app --reload --app-dir backend   # http://localhost:8000/docs

# 6. Run the frontend (new terminal)
cd frontend
cp .env.example .env             # VITE_API_URL=http://localhost:8000
npm install
npm run dev                      # http://localhost:5173
```

Open http://localhost:5173 and enter the access key from your `.env`.

### Local database port

Local MariaDB is exposed on host port **3307**, not the default 3306, because another MySQL already uses 3306 on macOS. The compose mapping is `"3307:3306"`, and the local connection string is:

```
DATABASE_URL=mysql+pymysql://sales:sales@127.0.0.1:3307/sales
```

Use `127.0.0.1` rather than `localhost`, so the client doesn't use a socket to a different server.

### Environment variables

| Variable            | Used by               | Example                                                                | Purpose                                                                                                                                                                              |
| ------------------- | --------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `DATABASE_URL`      | API, ETL              | `mysql+pymysql://user:pass@host:4000/sales`                            | Database connection. Production uses TiDB Cloud, which listens on port 4000 and needs the instance-prefixed username (`prefix.user`). URL-encode special characters in the password. |
| `DB_SSL`            | API, ETL              | `true` / `false`                                                       | Enable TLS to the database. Most hosted databases need it.                                                                                                                           |
| `DB_SSL_CA`         | API, ETL              | `/path/to/ca.pem`                                                      | Optional CA bundle, only if the host provides one.                                                                                                                                   |
| `ACCESS_KEY`        | API                   | a long random string                                                   | Value that clients must send in `X-Access-Key`.                                                                                                                                      |
| `ALLOWED_ORIGIN`    | API                   | `https://sales-dashboard-seven-gules.vercel.app,http://localhost:5173` | Comma-separated list of frontend origins allowed by CORS.                                                                                                                            |
| `VITE_API_URL`      | Frontend (build time) | `https://<api-host>`                                                   | Where the frontend sends its requests. Set before building.                                                                                                                          |
| `INSIGHTS_PROVIDER` | API                   | `rules` or `gemini`                                                    | `rules` (default) builds insights from fixed templates. `gemini` asks Gemini to write them from aggregated facts only.                                                               |
| `GEMINI_API_KEY`    | API (server only)     | _(secret)_                                                             | Key for the Gemini insights provider. Set it only on the API host. It must never appear in the frontend, the repo or this README.                                                    |

Never commit `.env`. It is in `.gitignore`.

## ETL pipeline

Place the source workbook at `data/data.xlsx`. Then run:

```bash
python etl/convert_xlsx.py     # data/data.xlsx → data/sales_clean.csv (about 40 s)
python etl/load.py             # staging load, SQL transforms, indexes, rollups, ANALYZE
python etl/validate.py         # reconciliation table; exits non-zero on any FAIL
```

- `load.py` is **idempotent**: running it twice gives the same result. It drops and recreates the model tables each time.
- It tries `LOAD DATA LOCAL INFILE` first and falls back to batched inserts (5,000 rows) if the server disallows it. The log says which path ran.
- `staging_sales` is kept as an audit trail. Pass `--drop-staging` to remove it.
- Rejected rows, if any, go to `data/rejects.csv`. Expected count: 0.

**`validate.py` checks (19 total):** line-item and order row counts (300,000 and 110,478), revenue (69,480,952), that both rollups match line-level revenue, that rollup order counts match the order count, date range, dimension counts (6 outlets, 7 groups, 45 items, 3 order types, 4 settlements), no orphan line items, `line_count` per bill matches the actual lines, and that staging matches the final tables.

**Local result, for reference:** all 19 checks passed. The load took about 7 seconds with `LOAD DATA LOCAL INFILE`.

## Deployment

The app is deployed in three parts. Free tiers may sleep when idle, so the first request can take up to a minute. The frontend shows a "Waking the server" message when that happens.

| Part     | Host                                             | Notes                                                                                            |
| -------- | ------------------------------------------------ | ------------------------------------------------------------------------------------------------ |
| Frontend | Vercel                                           | Root directory `frontend`. Set `VITE_API_URL`, then redeploy on any change.                      |
| API      | Render (free web service)                        | Dockerfile in `backend/`. Health check path `/health`.                                           |
| Database | TiDB Cloud (free Starter tier, MySQL-compatible) | Loaded once from a laptop with `etl/load.py` using the hosted `DATABASE_URL` with `DB_SSL=true`. |

Step-by-step checklist: `docs/DEPLOY_PHASE0.md`.

**Order matters for CORS:** deploy the API first, then the frontend, then set the frontend URL in the API's `ALLOWED_ORIGIN` and redeploy the API.

The source data is not in the public repository. The TiDB database is loaded directly from a laptop using the same ETL script as local development, then checked with `validate.py`.

**Why TiDB in production.** TiDB Cloud's free tier was the hosted MySQL-compatible database used for this deployment. TiDB speaks the MySQL protocol, so the schema and queries carry over, with differences handled in the ETL and API: it needs TLS, it uses non-contiguous `AUTO_INCREMENT` ids (keyset pagination is unaffected), and its query plans differ from MariaDB's. The benchmarks in `docs/benchmarks.md` were measured on local MariaDB and should be repeated against TiDB.

## Access

The dashboard is gated by a shared access key, which is a demo measure and not real authentication.

- The first screen asks for the key. It is stored in the browser's `sessionStorage` for the session.
- Every API request sends it in the `X-Access-Key` header. Requests without a correct key return `401`.
- `?key=12345678` in the URL fills the key in automatically.
- `/health` and `/docs` are open. Everything under `/api` is protected.

## Metric definitions

| Metric                        | Definition                                                                                                                                                 |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Records                       | Count of `line_items` rows after filters. Each row is one product line.                                                                                    |
| Revenue                       | Sum of `price × quantity`.                                                                                                                                 |
| Orders                        | **Count of distinct `bill_no`.** Never the row count.                                                                                                      |
| AOV                           | Revenue ÷ orders.                                                                                                                                          |
| AOV excluding free-only bills | As above, but without bills where every line is a free item. Returned as a second figure.                                                                  |
| Items per order               | Sum of quantity ÷ orders.                                                                                                                                  |
| Orders with a group filter    | Distinct bills containing at least one line in the selected group.                                                                                         |
| Orders by group               | **Not shown.** A bill can contain several groups, so per-group order counts would double-count. The breakdown shows revenue and quantity by group instead. |

## Assumptions and data notes

- **Free items.** 8,611 lines have a price of 0. These are the free dips (`Dip - BBQ`, `Dip - Mayo`). They count as records and items, and contribute ₹0 revenue.
- **Free-only bills.** 591 bills contain only free items. They count as orders, which lowers AOV. The API returns an AOV that excludes them as well, so both figures are visible.
- **Partial months.** June 2025 starts on 17 June and June 2026 ends on 16 June. Trend points for those months are flagged `partial`.
- **Settlement.** "Cash/Card/Coupon" is a single bucket in the source data, and it cannot be split further. It is shown as given.
- **Settlement depends on order type.** Delivery orders use ZomatoPay or SwiggyPay. Dineout appears only for dine-in and takeaway. The filter only offers valid combinations.
- **Brand.** There is one brand ("Burger Town"), so there is no brand filter.
- **Time.** Timestamps are used as recorded. The weekday and hour in the heatmap come from the order timestamp.
- **Bill numbers.** `bill_no` is unique across outlets and is not in date order. The model always sorts and filters on the timestamp.
- **Data quality.** The source has no nulls and no exact duplicate rows. These checks are in `etl/profile_check.py`.

## Decisions and trade-offs

**Why MariaDB rather than DuckDB.** DuckDB is likely faster and simpler at this size, and it is the alternative I'd measure against. I chose MariaDB because it matches the engine used by the team this project is for, it exercises the SQL and indexing skills that role needs, and the data stays in a private database rather than in the public repository. The benchmarks record the query timings. Production runs on TiDB Cloud for hosting reasons (see Deployment), so the same schema and queries run on a MySQL-compatible engine there.

**ELT, not ETL.** Python only converts and types the data. Raw rows go into a staging table first, and SQL builds everything else. The raw copy is kept, so the model can be re-derived and checked without re-reading the source file. The trade-off is that transforms use the database's compute, which matters on small free tiers.

**Two fact tables.** Order metrics such as distinct bills and AOV cannot be summed correctly from line-level rows, because a bill spans several lines. `orders` gives correct order counts, and `line_items` answers item and group questions.

**Denormalized filter columns on `line_items`.** Outlet, order type, settlement, group and date are copied onto each line. Filtered queries then scan one table without joins. The cost is a few megabytes of duplicated data.

**Rollups.** The default dashboard reads `agg_daily` and `agg_daily_group` rather than scanning 300,000 lines. The rollups are built with `INSERT … SELECT … GROUP BY`. Their timings are in the benchmarks.

**Caching.** An in-process TTL cache keyed on the endpoint and normalized filters, with `Cache-Control` and `ETag` headers. The data changes only when it is reloaded, so cache hits are safe.

**Keyset pagination.** The records endpoint filters on `line_id > cursor`. Unlike `OFFSET`, its cost does not grow with the page number.

**Money as exact decimals.** Revenue uses `DECIMAL`, never floating point, so totals reconcile exactly.

**Report functions.** Each query is a function that takes filters and returns columns and rows. This is the same shape as a Frappe Script Report, and it keeps SQL out of the routers and makes each report testable on its own.

**Access key, not accounts.** A shared key is enough to keep the dashboard off the open internet. It is not authentication. Per-user login is out of scope for this assignment.

## API reference

All `/api` routes require the header `X-Access-Key`. Interactive documentation is at `/docs`.

| Endpoint                                                      | Purpose                                                                        |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `GET /health`                                                 | Liveness and database check. No key required.                                  |
| `GET /api/filters`                                            | Dropdown options, date bounds, valid order type → settlement combinations.     |
| `GET /api/kpis`                                               | Records, revenue, orders, AOV, AOV excluding free-only bills, items per order. |
| `GET /api/trend?grain=day\|week\|month`                       | Revenue and orders over time, with `partial` flags.                            |
| `GET /api/breakdown?by=group\|outlet\|order_type\|settlement` | Revenue and quantity per category.                                             |
| `GET /api/top-items?limit=10&metric=revenue\|qty`             | Best-selling items.                                                            |
| `GET /api/heatmap`                                            | Orders by weekday and hour.                                                    |
| `GET /api/records?cursor=&size=50`                            | Line items, keyset-paginated, with names from the dimension tables.            |
| `GET /api/export.csv`                                         | Streamed CSV of the filtered line items. Rate-limited.                         |
| `GET /api/insights`                                           | Rule-based observations from the aggregates. No external calls.                |

**Filters** (shared by every `/api` route): `date_from`, `date_to`, `outlet_id`, `group_id`, `order_type_id`, `settlement_id`. Lists can repeat (`outlet_id=1&outlet_id=3`). `date_from > date_to` or an unknown ID returns 422.

## Testing and CI

```bash
ruff check backend etl          # lint
pytest backend                  # API, metrics and ETL tests
cd frontend && npm run build    # type-check and build
```

- **Backend tests** cover: orders equal distinct bills, group-filtered order counts, free items with zero revenue but counted as records, 422 on a bad date range, 401 without the key, and identical JSON from cached responses.
- **ETL tests** run the transforms on a 20-row sample. They check that a five-line bill counts as one order, that bill totals and hour and weekday are right, and that running the loader twice does not duplicate rows.
- **Frontend** has a smoke test (Vitest) that the app renders and that changing a filter triggers a request.
- **GitHub Actions** (`.github/workflows/ci.yml`) runs lint, tests and the frontend build on every push.

## Benchmarks

Measured on the local MariaDB instance. Cold, warm and cached timings for each endpoint, plus `EXPLAIN` output for the main queries, are in **`docs/benchmarks.md`**. Benchmarks run on a laptop, so they show relative differences, not production performance.

## Scaling: what I'd change at 10M+ rows

- **Incremental loads.** Append only new days to staging and the model, then refresh the affected rollup days. A full reload would become a recovery tool.
- **Monthly partitioning.** Partition `orders` and `line_items` by month on the order date, so date-range queries touch only the relevant partitions. MariaDB requires the partition column to be in the primary key, which changes the `line_items` key.
- **Read replica.** Send dashboard reads to a replica, and keep the ETL on the primary.
- **Redis.** Replace the in-process cache with a shared cache, so several API instances share hits.
- **Columnar storage.** Above tens of millions of rows with heavy aggregation, a column store (MariaDB ColumnStore, ClickHouse, or DuckDB over Parquet) fits better than a row store.
- **Source format.** Excel tops out at about 1.05 million rows, so a larger source would arrive as CSV, Parquet, or a database feed.

I haven't tested any of these at 10M rows. They are the next steps I would take, not claims about the current build.

## Known limitations

- **Free-tier sleep.** Hosted services may sleep after inactivity. The first request can take up to a minute, and the UI says so.
- **The access key is a demo gate, not authentication.** It is shared, and it is visible to anyone who opens the page with it. Real access control would need user accounts.
- **Free-tier database limits.** Storage, connections and backups are limited. The ETL is the source of truth, and reloading takes about a minute locally.
- **Two database engines.** Development and tests run on MariaDB, and production runs on TiDB. Query plans and some SQL behaviour differ, so `validate.py` and the benchmarks must be run against the TiDB database as well.
- **Gemini insights depend on an external service.** If the Gemini call fails or the key is missing, the API falls back to the rule-based insights.
- **Settlement granularity.** The source combines several payment methods into one bucket, so payment-method analysis is not possible.

## Bonus features

- Responsive layout: filters become a drawer on narrow screens.
- Shareable filters in the URL query string.
- CSV export of the current filtered view.
- Insights panel: rule-based by default, with an optional Gemini-written summary that receives aggregated facts only, never raw rows.
- Rate limiting on export.
- Heatmap, top items and outlet comparison.
- Caching with `Cache-Control` and `ETag`.
- Docker Compose setup and a CI workflow.

## AI-assisted development

I built this with an AI coding agent (Antigravity), using Claude for planning and review. I reviewed the agent's work by hand and verified it against independent checks. The full log is in **`docs/ai-usage.md`**, covering what was generated, how it was checked, and the errors I found and corrected. The core numbers were checked with `validate.py` and the profiling notebook, not taken from the agent's summary.

## Repository layout

```
backend/        FastAPI app, report functions, routers, tests, Dockerfile
etl/            convert, load, transform and index SQL, validation, benchmarks
frontend/       React + Vite + TypeScript dashboard
docs/           deployment checklist, benchmarks, AI-usage log
notebooks/      profiling notebook
data/           gitignored: source workbook and generated CSVs
docker-compose.yml, .env.example, PLAN.md, README.md
```
