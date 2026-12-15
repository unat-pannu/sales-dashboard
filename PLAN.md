# PLAN.md — Burger Town Sales Analytics Dashboard

> **For Antigravity:** Work phase by phase. Do not start a phase until the previous phase's **Acceptance checks** pass. Commit at the end of every phase with a conventional-commit message. If a decision here conflicts with what you observe in the data, stop and ask the human instead of guessing.

---

## 0. Goal and constraints

Build, deploy and document a sales analytics dashboard over ~300K line-item rows.

| Constraint     | Decision                                                                                                                                                                               |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Backend        | Python 3.12, **FastAPI**, SQLAlchemy Core (raw parameterized SQL for aggregates)                                                                                                       |
| Database       | **MariaDB** (InnoDB, utf8mb4). Pin an LTS image in docker-compose (e.g. `mariadb:11.4`) and confirm the version the host offers. Write SQL in the subset common to MariaDB and MySQL 8 |
| Frontend       | **React + Vite + TypeScript**, Recharts, TanStack Query                                                                                                                                |
| Hosting        | **Free tiers only** (see §9)                                                                                                                                                           |
| Access control | **Shared access key** (no user accounts)                                                                                                                                               |
| Bonus scope    | CSV export, responsive UI, advanced filters, rule-based + optional LLM insights, caching, Docker/CI                                                                                    |
| Deadline       | 24 hours total                                                                                                                                                                         |
| Priority       | A correct, deployed, well-explained core beats feature count. Bonuses are stretch phases, built only after the core is live.                                                           |

---

## 0.1 Why this stack (alignment with the hiring team's stack)

The assignment is for a team whose ERP runs on Python, MariaDB and Docker, with React/TypeScript and Node.js apps around it. The project deliberately mirrors that stack so reviewers see skills they can use on day one.

| Their stack                                                | This project                                                                                                                | Note                                                    |
| ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| Python                                                     | FastAPI backend, Python ETL                                                                                                 | Primary language                                        |
| MariaDB + SQL                                              | **MariaDB**, hand-written aggregate SQL, `EXPLAIN`-verified indexes                                                         | The SQL-heavy part is the showcase                      |
| Frappe Script Reports (`execute(filters)` → columns, data) | Report functions with the same shape (see Phase 3)                                                                          | Shows awareness of their pattern without running Frappe |
| React + TypeScript                                         | React + Vite + TypeScript, Recharts                                                                                         | Matches                                                 |
| Docker                                                     | `docker-compose` (MariaDB + API + web)                                                                                      | One-command local setup                                 |
| pytest / Jest                                              | pytest (backend), Vitest (frontend, Jest-compatible)                                                                        | Matches                                                 |
| Git, PRs, CI                                               | Small branches, PR-style descriptions, GitHub Actions against a MariaDB container                                           | Matches                                                 |
| REST APIs with docs                                        | FastAPI OpenAPI docs at `/docs`                                                                                             | Matches                                                 |
| Safe scripts and data checks                               | `validate.py` reconciliation, `rejects.csv`, idempotent loader                                                              | Show prominently                                        |
| AI coding agents used responsibly                          | Antigravity used for the build; `docs/ai-usage.md` records what was generated and how it was verified                       | See §16                                                 |
| Node.js, Frappe/ERPNext, OAuth2                            | Deliberately **not** used (extra backend / heavy setup for a 24 h task). OAuth2-style bearer tokens are an optional stretch | Explained in the README                                 |

---

## 1. Ground truth from the data (already profiled)

Source: `data.xlsx`, one sheet, 10 columns. Use these numbers as **reconciliation targets** after loading.

| Fact                               | Value                                                                                                |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Rows (line items)                  | **300,000**                                                                                          |
| Distinct bills (BillNo)            | **110,478**                                                                                          |
| Total revenue (Σ Price × Quantity) | **69,480,952**                                                                                       |
| Date range                         | 2025-06-17 11:02:40 → 2026-06-16 23:48:34 (13 calendar months)                                       |
| Outlets                            | 6: Koramangala, Indiranagar, HSR Layout, Whitefield, JP Nagar, MG Road                               |
| Groups                             | 7: Burgers, Sides, Drinks, Combos, Extras, Wraps, Desserts                                           |
| Items                              | 45 (each item has exactly one group and one price)                                                   |
| Order types                        | Dine-In, Delivery, Takeaway                                                                          |
| Settlements                        | Cash/Card/Coupon, ZomatoPay, SwiggyPay, Dineout                                                      |
| Brand                              | **One value** ("Burger Town") → no Brand filter; show it in the header                               |
| Nulls / exact duplicates           | 0 / 0                                                                                                |
| Quantity                           | integers 1–4. Price: 0–599                                                                           |
| Rows per bill                      | 1–6 (mean 2.7)                                                                                       |
| Bill integrity                     | BillNo unique across outlets. Timestamp, order type, settlement and outlet never vary inside a bill. |
| Repeated item inside one bill      | 0 rows                                                                                               |

**Structural findings that drive design**

- **Settlement depends on Order_Type.** Delivery → ZomatoPay or SwiggyPay (plus a little Cash/Card/Coupon). Dineout appears only for Dine-In and Takeaway. Do not show these as independent filters without handling empty combinations.
- **"Cash/Card/Coupon" is a combined bucket** and cannot be split. Label it as given.
- **8,611 rows have Price = 0.** They are all the free dips (`Dip - BBQ`, `Dip - Mayo`, group Extras). **591 bills contain only free items.**
- **BillNo is not chronological** (e.g. 700002 is Jun 2026, 700003 is Jul 2025). Always sort and filter on `Order_Datetime`, never on BillNo.
- **June 2025 starts on the 17th and June 2026 ends on the 16th.** Monthly views must flag these two months as partial.
- Source dates are real Excel datetimes. If you ever export to CSV, write ISO `YYYY-MM-DD HH:MM:SS` explicitly (never rely on pandas guessing day/month).

---

## 2. Locked metric definitions (put these in the README too)

| Metric                                      | Definition                                                                                                                               |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Total records                               | Row count of `line_items` after filters                                                                                                  |
| Revenue                                     | Σ(Price × Quantity)                                                                                                                      |
| Orders                                      | **COUNT(DISTINCT BillNo)** — never row count                                                                                             |
| AOV                                         | Revenue ÷ Orders                                                                                                                         |
| Items per order                             | Σ Quantity ÷ Orders                                                                                                                      |
| Free-item lines                             | Rows with Price = 0. Kept as line items (they affect items-per-order), contribute ₹0 revenue                                             |
| Dip-only bills                              | Kept as orders. They lower AOV slightly. The KPI card shows a tooltip, and the API returns `aov_excl_free_only_bills` as a second number |
| "Orders" when a Group/Item filter is active | Distinct bills that contain at least one matching line                                                                                   |
| Orders by Group (breakdown chart)           | **Not shown** (a bill can contain several groups, so it would double-count). Show revenue and quantity by group instead                  |

---

## 3. Architecture decisions and trade-offs

**Why MariaDB and not "load into memory" or DuckDB?** Persistent, concurrent, indexed and restart-safe, and it is the engine the hiring team's ERP runs on, so the SQL and indexing work transfers directly. It also keeps the (possibly confidential) data out of the public repo: only the ETL code is public. 300K rows would fit in pandas, but a serving layer that re-reads a file is fragile. _Alternative considered:_ embedded DuckDB, which would likely be faster and simpler at this size (no network hop, nothing to keep awake). It was rejected because MariaDB matches the team's stack and the data-privacy constraint. Say this plainly in the README and back it with benchmark numbers.

**Why two fact tables?** `orders` (one row per bill) answers order-level metrics correctly. `line_items` answers item and category questions. Summing distinct-bill counts from line rollups double-counts, so order metrics must come from bill-level data.

**Why denormalize filter columns onto `line_items`?** `outlet_id`, `order_type_id`, `settlement_id`, `group_id` and `order_date` are copied onto each line, so every filtered query is a single-table scan with no joins. Cost: a few MB of redundancy. Benefit: simple, fast queries.

**Why `bill_no` as the `orders` primary key?** It is verified unique across the file. A natural key avoids a lookup on load. (If new data ever breaks that, switch to `(outlet_id, bill_no)`.)

**Layered speed strategy**

1. **Indexes** on the fact tables (verified with `EXPLAIN`).
2. **Rollup tables** for the default dashboard path (KPIs and trends with no group/item filter).
3. **In-process TTL cache** keyed on the normalized filter set, plus `ETag` and `Cache-Control`.
4. **Benchmark gate:** build the rollup only if it is measurably faster than the indexed query. Record both numbers in the README. At 300K rows the indexed query may already be fast, and the honest result is still worth publishing.

**Free-tier realities to design around**

- The API will sleep when idle (cold start of roughly 30–60 s). Mitigations: a `/health` endpoint, a free uptime pinger, a frontend "waking the server…" state, and a warm-up of the default query on startup.
- Free managed MariaDB/MySQL tiers have size and connection caps. The dataset is tiny (tens of MB), so size is fine. Keep the pool small (`pool_size=3`, `max_overflow=2`). Serverless tiers may also be slow on the first query after idle.

---

## 4. Repository layout

```
sales-dashboard/
├── README.md
├── PLAN.md
├── docker-compose.yml          # mariadb + api + web for local dev
├── .env.example
├── .gitignore                  # data/, .env, node_modules, __pycache__
├── .github/workflows/ci.yml    # lint + pytest + frontend build
├── data/                       # gitignored: data.xlsx, sales_clean.csv, rejects.csv
├── notebooks/01_profiling.ipynb
├── docs/{benchmarks.md,ai-usage.md}
├── etl/
│   ├── convert_xlsx.py         # xlsx → sales_clean.csv (once)
│   ├── schema.sql
│   ├── indexes.sql
│   ├── transform.sql           # SQL transforms: staging_sales → dims, orders, line_items
│   ├── load.py                 # idempotent ELT loader
│   ├── validate.py             # reconciliation report
│   └── benchmark.py            # query timings for the README
├── backend/
│   ├── app/{main.py,config.py,db.py,security.py,cache.py}
│   ├── app/routers/{filters,kpis,trend,breakdown,items,heatmap,records,export,insights}.py
│   ├── app/reports/{kpis,trend,breakdown,top_items,heatmap,records}.py   # execute(filters) -> columns, data
│   ├── app/services/{filters.py,source_router.py,insights.py}
│   ├── Dockerfile
│   ├── requirements.txt
│   └── tests/
└── frontend/
    ├── src/{api,components,hooks,pages}/
    ├── vite.config.ts
    └── package.json
```

---

## 5. Database schema (`etl/schema.sql`)

```sql
-- Raw staging table (same columns as sales_clean.csv; NO keys, NO indexes; kept as audit trail unless --drop-staging)
CREATE TABLE staging_sales (
  BillNo INT UNSIGNED NOT NULL,
  Outlet_Name VARCHAR(50) NOT NULL,
  Order_Datetime VARCHAR(25) NOT NULL,
  `Group` VARCHAR(30) NOT NULL,
  Order_Type VARCHAR(20) NOT NULL,
  Item VARCHAR(80) NOT NULL,
  Price INT UNSIGNED NOT NULL,
  Quantity INT UNSIGNED NOT NULL,
  Settlement VARCHAR(30) NOT NULL,
  Brand VARCHAR(30) NOT NULL
);

CREATE TABLE dim_outlet     (outlet_id TINYINT UNSIGNED PRIMARY KEY, outlet_name VARCHAR(50) NOT NULL UNIQUE);
CREATE TABLE dim_group      (group_id  TINYINT UNSIGNED PRIMARY KEY, group_name  VARCHAR(30) NOT NULL UNIQUE);
CREATE TABLE dim_order_type (order_type_id TINYINT UNSIGNED PRIMARY KEY, name VARCHAR(20) NOT NULL UNIQUE);
CREATE TABLE dim_settlement (settlement_id TINYINT UNSIGNED PRIMARY KEY, name VARCHAR(30) NOT NULL UNIQUE);
CREATE TABLE dim_item (
  item_id SMALLINT UNSIGNED PRIMARY KEY,
  item_name VARCHAR(80) NOT NULL UNIQUE,
  group_id TINYINT UNSIGNED NOT NULL,
  list_price DECIMAL(8,2) NOT NULL,
  FOREIGN KEY (group_id) REFERENCES dim_group(group_id)
);

CREATE TABLE orders (
  bill_no INT UNSIGNED PRIMARY KEY,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_datetime DATETIME NOT NULL,
  order_date DATE NOT NULL,
  order_hour TINYINT UNSIGNED NOT NULL,
  order_dow TINYINT UNSIGNED NOT NULL,          -- 0=Mon .. 6=Sun
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  line_count TINYINT UNSIGNED NOT NULL,
  total_qty SMALLINT UNSIGNED NOT NULL,
  bill_total DECIMAL(10,2) NOT NULL
);

CREATE TABLE line_items (
  line_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  bill_no INT UNSIGNED NOT NULL,
  order_datetime DATETIME NOT NULL,
  order_date DATE NOT NULL,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  group_id TINYINT UNSIGNED NOT NULL,
  item_id SMALLINT UNSIGNED NOT NULL,
  price DECIMAL(8,2) NOT NULL,
  quantity TINYINT UNSIGNED NOT NULL,
  line_revenue DECIMAL(10,2) NOT NULL
);

-- Order-level rollup (additive across all its dimensions, because each bill has exactly one value of each)
CREATE TABLE agg_daily (
  order_date DATE NOT NULL, outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL, settlement_id TINYINT UNSIGNED NOT NULL,
  orders INT UNSIGNED NOT NULL, revenue DECIMAL(14,2) NOT NULL,
  qty INT UNSIGNED NOT NULL, lines INT UNSIGNED NOT NULL,
  PRIMARY KEY (order_date, outlet_id, order_type_id, settlement_id)
);

-- Line-level rollup (revenue/qty only; never sum "orders" from it)
CREATE TABLE agg_daily_group (
  order_date DATE NOT NULL, outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL, settlement_id TINYINT UNSIGNED NOT NULL,
  group_id TINYINT UNSIGNED NOT NULL,
  revenue DECIMAL(14,2) NOT NULL, qty INT UNSIGNED NOT NULL, lines INT UNSIGNED NOT NULL,
  PRIMARY KEY (order_date, outlet_id, order_type_id, settlement_id, group_id)
);
```

**MariaDB compatibility notes**

- Declare `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4` and an explicit collation on every table (defaults differ between MariaDB versions and MySQL 8).
- Avoid MySQL-8-only features (e.g. `JSON_TABLE` quirks, MySQL-specific optimizer hints). Window functions and CTEs are fine on both.
- Foreign keys are optional here (read-only analytics store). Keep the one on `dim_item` only if it loads cleanly on the target host.
- Verify the final index list with `EXPLAIN` on MariaDB itself. Optimizer output differs from MySQL 8.

**Indexes (create AFTER bulk load; verify each with `EXPLAIN`, drop any that go unused):**

```sql
CREATE INDEX ix_orders_date_outlet ON orders (order_date, outlet_id, order_type_id, settlement_id);
CREATE INDEX ix_orders_outlet_date ON orders (outlet_id, order_date);
CREATE INDEX ix_orders_heat        ON orders (order_date, order_dow, order_hour);
CREATE INDEX ix_li_date_group      ON line_items (order_date, group_id, outlet_id);
CREATE INDEX ix_li_date_item       ON line_items (order_date, item_id);
CREATE INDEX ix_li_bill            ON line_items (bill_no);
```

Rules: money is `DECIMAL`, never FLOAT. Range filters use the plain `order_date` column (never `DATE(order_datetime)` in a WHERE clause, which defeats the index).

---

## 6. Phases

### Phase 0 — Setup and hello-world deploy (≈1.5 h)

- Create the repo, layout, `.gitignore`, `.env.example`, FastAPI `/health`, a blank Vite page.
- Deploy both as "hello world" to the chosen hosts **now** (see §9), and create the hosted MariaDB instance in the same step. Confirm you can connect from your laptop over TLS. Deployment surprises are the most common late failure.
- **Acceptance:** the public frontend URL loads, and calls the public `/health` successfully across origins (CORS works).

### Phase 1 — Convert and profile (≈1 h)

- `etl/convert_xlsx.py`: read `data.xlsx` with pandas (about 40 s), cast BillNo/Price/Quantity to integers, write `data/sales_clean.csv` with ISO datetimes.
- `notebooks/01_profiling.ipynb`: re-run the checks and confirm every number in §1.
- **Acceptance:** the notebook output matches §1 exactly. Any mismatch → stop and tell the human.

### Phase 2 — Schema and ELT (≈2.5 h)

`etl/load.py` (ELT, idempotent — running it twice gives identical results):

1. Read `DATABASE_URL`, `DB_SSL`, and `DB_SSL_CA` from the environment.
2. Drop and recreate all tables from `etl/schema.sql`, plus `staging_sales` (same columns as `sales_clean.csv`, **no** keys, **no** indexes, all text/ints as in the CSV).
3. Load `data/sales_clean.csv` into `staging_sales`. Try `LOAD DATA LOCAL INFILE`; **fall back automatically** to batched `executemany` (batch size 5,000) if disabled. Log which path ran and the elapsed time.
4. Transform in SQL (`etl/transform.sql`, statements run in order):
   a. `dim_outlet`, `dim_group`, `dim_order_type`, `dim_settlement`, `dim_item` from `SELECT DISTINCT` on `staging_sales` (IDs assigned deterministically, ordered by name).
   b. `orders`: one row per `BillNo` from `staging_sales` joined to the dims (`order_date`, `order_hour`, `order_dow` with `0=Mon`, `line_count`, `total_qty`, `bill_total`).
   c. `line_items`: `staging_sales` joined to dims, with `line_revenue = price * quantity`.
5. Run `etl/indexes.sql`, then build `agg_daily` and `agg_daily_group` via `INSERT … SELECT … GROUP BY`, then run `ANALYZE TABLE` on every table.
6. Keep `staging_sales` after the load (audit trail). Provide a `--drop-staging` flag to remove it.

`etl/validate.py` prints a reconciliation table and **exits non-zero on any mismatch**: row count = 300,000, distinct bills = 110,478, revenue = 69,480,952, date min/max, items = 45, outlets = 6, `SUM(agg_daily.revenue)` = `SUM(line_items.line_revenue)`, and compares `staging_sales` to the final tables (row count, `SUM(Price * Quantity)`, `COUNT(DISTINCT BillNo)`, and any `staging_sales` row with no matching `line_items` row).

- **Acceptance:** `validate.py` passes locally and against the remote DB. Load runs from the laptop against the remote connection string (do not upload the CSV to the server).

### Phase 3 — API (≈3.5 h)

All endpoints are `GET`, prefixed `/api`, and accept the same filter params:
`date_from`, `date_to`, `outlet_id` (repeatable), `group_id` (repeatable), `item_id` (repeatable), `order_type_id` (repeatable), `settlement_id` (repeatable).

| Endpoint                                              | Source                                                | Returns                                                                                                                                               |
| ----------------------------------------------------- | ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/filters`                                            | dims                                                  | Options for every dropdown, plus `min_date` / `max_date`, plus valid `order_type → settlement` combinations                                           |
| `/kpis`                                               | `agg_daily` (or live when a group/item filter is set) | records, revenue, orders, aov, aov_excl_free_only_bills, items_per_order, **plus the same KPIs for the previous period of equal length** (for deltas) |
| `/trend?grain=day\|week\|month`                       | `agg_daily`                                           | Series of revenue and orders, with a `partial: true` flag on incomplete periods                                                                       |
| `/breakdown?by=group\|outlet\|order_type\|settlement` | `agg_daily_group` / `agg_daily`                       | Revenue and qty (orders where valid)                                                                                                                  |
| `/top-items?limit=10&metric=revenue\|qty`             | `line_items`                                          | Best sellers                                                                                                                                          |
| `/heatmap`                                            | `orders`                                              | Orders by weekday × hour                                                                                                                              |
| `/records?cursor=&size=50&sort=`                      | `line_items`                                          | Keyset-paginated rows (`WHERE line_id > :cursor ORDER BY line_id LIMIT :size`)                                                                        |
| `/export.csv`                                         | `line_items`                                          | Streamed CSV of the filtered data (server-side cursor, never held fully in memory)                                                                    |
| `/insights`                                           | aggregates                                            | See §8                                                                                                                                                |
| `/health`                                             | —                                                     | `{status, db: ok}`; **no key required**                                                                                                               |

**Rules**

- **Report functions (Frappe Script Report style):** each analytics query lives in `backend/app/reports/<name>.py` as `execute(filters) -> {"columns": [...], "data": [...]}`. `columns` lists `fieldname`, `label`, `fieldtype` (Currency, Int, Date, Data) so the frontend table can render any report generically. Routers stay thin: validate filters, call `execute`, cache, return. This is the same shape as Frappe Script Reports and keeps SQL out of the routers.
- **Source router:** one function decides the table for each request. If only `agg_daily` dimensions are filtered → rollup. If a group/item filter is present → `line_items`.
- **Validation:** Pydantic models; `grain` and `by` use whitelists; dates are validated (`date_from <= date_to`). Never string-format user input into SQL; always bind parameters.
- **Access key:** every `/api/*` route (except `/health`) requires header `X-Access-Key` matching env `ACCESS_KEY`, compared with `secrets.compare_digest`. Return 401 otherwise.
- **Cache:** `cachetools.TTLCache` (maxsize ~512, TTL ~1 h; the data is static). Key = sha256 of the sorted, normalized params + endpoint. Add `ETag` and `Cache-Control: private, max-age=300`. Warm the default (unfiltered) KPIs, trend and breakdown on startup.
- **Other:** GZip middleware, connection pooling with `pool_pre_ping=True`, CORS restricted to the frontend origin, request timing logged, a `slowapi` limit on `/export.csv` and `/insights`.
- **Acceptance:** pytest passes (see §10), `/docs` works, and every aggregate endpoint answers a default query in a reasonable time (targets in §11).

### Phase 4 — Frontend (≈4.5 h)

Stack: React + Vite + TypeScript, TanStack Query, Recharts, plain CSS (or Tailwind). Lazy-load chart components.

- **Access gate:** on first visit, show an "Enter access key" screen. Validate against `/api/filters`. Keep the key in `sessionStorage` and send it as `X-Access-Key`. Support `?key=…` auto-fill so the reviewer's link works with one click (the README lists the key and says it is a demo gate only).
- **Header:** "Burger Town — Sales Analytics", the data range, and a Reset button.
- **Filter bar (sticky):** date range with presets (Last 30 days _of data_, Last quarter, Full range), multi-select Outlet, Group, Item, Order Type and Settlement. Debounce 300 ms. Disable impossible settlement options for the chosen order type. Store filters in the URL query string so views are shareable.
- **KPI cards:** Total records, Revenue, Orders, AOV, Items per order, each with a delta vs the previous period.
- **Charts (at least four):**
  1. Revenue and orders trend (line/area) with a day/week/month toggle. **Partial periods are visibly marked.**
  2. Revenue by Group (bar) or Top 10 items (toggle)
  3. Order type split (donut), with settlement mix as a stacked bar
  4. Weekday × hour heatmap (peak times)
  5. Outlet comparison (horizontal bar)
- **Data table:** server-side keyset pagination, column sort, **Export CSV** (respects the current filters).
- **UX states:** loading skeletons, error state with retry, empty state, and a "Waking the server (free tier)…" message if the first request takes more than ~3 s.
- **Responsive:** filters collapse into a drawer on mobile, charts stack in one column, tables scroll horizontally inside their container.
- **Accessibility:** colour-blind-safe palette, ARIA labels on charts, keyboard-reachable filters.
- **Acceptance:** works at 375 px and 1440 px widths. Every filter changes every chart and card consistently. The Orders KPI equals the distinct-bill count for the same filters (spot-check 3 combinations against SQL).

### Phase 5 — Performance pass (≈1.5 h)

- Run `etl/benchmark.py`: for each endpoint, cold, warm (DB) and cached timings, with `EXPLAIN` before and after each index. Save the output to `docs/benchmarks.md`.
- Drop any index that `EXPLAIN` shows unused. Keep the rollups only if they beat the indexed query; record the numbers either way.
- Frontend: check bundle size, lazy-load charts, confirm no request fires twice per filter change.

### Phase 6 — Bonus: insights, export polish, CI (≈2.5 h)

See §8 for insights. Also: GitHub Actions CI (ruff, pytest against a MariaDB service container, `npm run build`), and `docker-compose up` for one-command local setup.

### Phase 7 — README and final checks (≈2 h)

See §12. Final check from a **clean browser profile on a phone**, with the free-tier server asleep.

---

## 7. Edge cases the tests must cover

- Orders equal distinct BillNo, not row count (a bill with 5 lines counts once).
- A Group filter yields distinct bills containing that group.
- Free dips: revenue ₹0, but the line is counted in records and items-per-order.
- Date range entirely outside the data → empty state, not an error. `date_from > date_to` → 422.
- A partial month is flagged. A day with no orders still appears in the trend (as 0) so the line doesn't skip.
- An invalid order_type/settlement combination returns zeros, not an error.
- Repeated parameters (`outlet_id=1&outlet_id=3`) work. Unknown IDs → 422.
- Export of the full dataset streams without memory growth.

---

## 8. Insights (bonus), provider-agnostic

**Design:** `InsightsProvider` interface with `generate(facts: dict) -> list[str]`. The `INSIGHTS_PROVIDER` env var selects `rules` (default), `gemini` or `anthropic`. Whatever the provider, the code **never sends raw rows**, only a small facts object built from aggregates: top and bottom outlet, delivery share, peak hours, best item, month-over-month change (with the partial-month caveat), and days whose revenue is more than 2 standard deviations from the mean.

1. **`rules` (default, free, deterministic):** templated sentences from the facts. Always works, so the feature never depends on an external service.
2. **LLM provider (optional):** receives the facts and a prompt asking for 3–5 plain-language observations, no invented numbers. Cache per filter-hash (TTL 24 h). On any error or rate limit, **fall back to `rules`**. Rate-limit the endpoint.
3. Label LLM output in the UI as "AI-generated". Show the numbers it relied on.

**Which API key?** Free options change often, so check before you rely on one:

- Google's Gemini API (via Google AI Studio) has a free tier with rate limits, which is the quickest free route.
- Anthropic's API has no permanent free tier. Sources conflict on whether new accounts still get trial credits, so check the Claude Console yourself. Don't plan on it.
- Because `rules` is the default, the app is complete with no key at all. Add a key only if you want the LLM layer.
- Store any key as a server-side env var. Never commit it and never put it in frontend code.

---

## 9. Deployment (free tiers only) — verify each limit on the day you deploy

Plans change often. In Phase 0, confirm current limits on each pricing page before committing.

| Piece    | Recommended                                                                                                          | Fallback                                                                                                                                        |
| -------- | -------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Frontend | **Vercel** (free) or Netlify                                                                                         | Cloudflare Pages                                                                                                                                |
| API      | **Render** free web service (sleeps when idle) or Railway Free plan (monthly usage credit; services sleep when idle) | Fly.io, Koyeb                                                                                                                                   |
| Database | **MariaDB Cloud serverless free tier** (vendor says free for development and testing; verify limits)                 | TiDB Cloud Starter (MySQL-compatible, not MariaDB), or a small provider's free MySQL/MariaDB. **Aiven's free MySQL is retired. Do not use it.** |

**Steps**

1. Create the free DB. Note the host, port, user, password and whether TLS is required (usually yes).
2. Set env vars on the API host: `DATABASE_URL`, `ACCESS_KEY`, `ALLOWED_ORIGIN`, `INSIGHTS_PROVIDER`, optional `LLM_API_KEY`.
3. Set `VITE_API_URL` on the frontend host.
4. Run the ETL from your laptop against the remote `DATABASE_URL`, then `validate.py`.
5. Add a free uptime pinger (e.g. UptimeRobot) hitting `/health` every ~5 minutes to reduce cold starts. Free hosts may still sleep. Mention the possible first-load delay in the README.
6. If the free DB blocks `LOAD DATA LOCAL INFILE`, the loader's fallback path handles it.

**Database hosting notes**

- **Primary: MariaDB Cloud serverless free tier.** It is real MariaDB, matching the hiring team's engine. The claim that it is free for development and testing comes from MariaDB's own datasheet, so check the actual storage, connection and idle limits on the signup page before committing. Serverless databases may be slow on the first query after idle, so warm the default queries on API startup.
- **Connection:** TLS is expected. Put host, port, user, password and CA/TLS settings in `DATABASE_URL` and document them in `.env.example`.
- **Loading:** run the ETL from your laptop. If `LOAD DATA LOCAL INFILE` is blocked, the loader's batched `executemany` fallback (batch size about 5,000) handles it. Test remote load time in Phase 0.
- **Backups:** free tiers may offer little or none. The ETL is the source of truth and reloading takes minutes.
- **Fallback 1: TiDB Cloud Starter.** MySQL-compatible, not MariaDB. Free tier of 5 GiB per instance. It has no stored procedures or triggers (the schema uses neither), requires TLS with the instance-prefixed username and port 4000, uses non-contiguous `AUTO_INCREMENT` ids (keyset pagination is unaffected), and its `EXPLAIN` output differs. Drop the optional foreign key. If you fall back to it, say in the README that local dev uses MariaDB and production uses TiDB.
- **Fallback 2:** a small provider's free MySQL/MariaDB plan (verify terms yourself; some comparison articles are written by hosting vendors).
- Whichever host you use, run the benchmark (Phase 5) against the **deployed** database and record the numbers.

**Risk to flag honestly:** free tiers can sleep, throttle or expire. If the reviewer sees a long first load, the "waking the server" message and the README note explain why. Re-check the live URL just before you submit and again on the following day.

---

## 10. Testing

- `pytest` with a small fixture DB (≈50 hand-built rows covering §7). Test the metric SQL against known answers.
- ETL test: run the loader on a 1,000-row sample and assert the reconciliation passes.
- API tests: auth (401 without the key), validation errors (422), cache hit returns identical JSON, source router chooses the right table.
- Frontend: a smoke test that the app renders and the filter bar triggers a fetch (Vitest + Testing Library). Keep it small.

---

## 11. Performance targets (aspirational; measure and report the real values)

| Path                                               | Target                                                        |
| -------------------------------------------------- | ------------------------------------------------------------- |
| Default dashboard (all 5 aggregate calls, warm DB) | < 500 ms total                                                |
| Any single aggregate endpoint, uncached            | < 300 ms                                                      |
| Cached response                                    | < 30 ms (server)                                              |
| `/records` page                                    | < 150 ms                                                      |
| Frontend first load                                | < 3 s on a normal connection (excluding free-tier cold start) |

If a target is missed, say so in the README with the numbers and the likely cause.

---

## 12. README outline

1. Title, **live URL**, the demo access key, screenshot
2. Quick start: `docker compose up`, then the manual setup (venv, `pip install`, run ETL, run API, `npm run dev`)
3. Architecture diagram and data flow (xlsx → clean CSV → staging → star schema → rollups → API → cache → React)
4. **Decisions and trade-offs:** MariaDB vs in-memory vs DuckDB (with benchmark evidence); two fact tables; denormalized filters; rollups plus the benchmark gate; caching; keyset pagination; free-tier hosting
5. **Assumptions:** metric definitions (§2), the free dips, dip-only bills, partial months, settlement bucket
6. **Benchmarks:** real before/after timings
7. **What I'd change at 10M+ rows:** monthly partitioning, read replica, Redis, scheduled rollup refresh, columnar store (ClickHouse/DuckDB)
8. Known limitations (free-tier sleep, shared key is a demo gate not real auth)
9. Bonus features implemented
10. **AI-assisted development:** which tool was used, for what, and how the output was reviewed and tested (link `docs/ai-usage.md`)

---

## 13. Commit plan (meaningful history)

```
chore: scaffold repo, health endpoint, hello-world deploy
feat(etl): xlsx to clean CSV conversion
docs: profiling notebook with findings
feat(etl): ELT loader with staging table and SQL transforms
feat(etl): reconciliation validation script
feat(api): filters and kpis endpoints with shared filter model
feat(api): trend, breakdown, top-items, heatmap
feat(api): keyset-paginated records and streamed CSV export
feat(api): shared-key auth, TTL cache, ETag
perf: composite indexes verified with EXPLAIN
feat(web): access gate, filter bar, KPI cards
feat(web): trend, breakdown, donut, heatmap charts
feat(web): data table, export, responsive layout
feat(insights): rules provider plus optional LLM provider
ci: pytest and build workflow, docker-compose
docs: AI-assisted development log
docs: README with benchmarks and trade-offs
```

---

## 14. Suggested prompts for Antigravity (one per phase)

> **Phase 2:** "Read PLAN.md §1, §2 and §5. Implement `etl/schema.sql`, `etl/indexes.sql`, `etl/transform.sql`, `etl/load.py` and `etl/validate.py` exactly as specified. The loader must be idempotent, load `sales_clean.csv` into `staging_sales` via LOAD DATA LOCAL INFILE with batched executemany fallback (5,000 rows), run SQL transforms, create indexes after loading, and keep `staging_sales` unless `--drop-staging` is passed. Run it against the local MariaDB from docker-compose and show me the validate.py output. Do not continue if any reconciliation number differs from §1."

> **Phase 3:** "Read PLAN.md §2, §3 and Phase 3. Implement the FastAPI app with the endpoints and rules listed. Use raw parameterized SQL. Implement the single source-router function, the shared filter model, the access-key dependency, and the TTL cache. Write pytest tests for every item in §7 before writing the frontend."

> **Phase 4:** "Read PLAN.md Phase 4. Build the React frontend against the running API. Start with the access gate and filter bar, then KPI cards, then charts one at a time. After each chart, verify its numbers against a SQL query for the same filters."

> **Phase 5:** "Run etl/benchmark.py, show me the EXPLAIN output for each index, remove unused indexes, and write docs/benchmarks.md."

---

## 15. Things still to confirm with the human during the build

1. Which free hosted MariaDB works in practice (check the real limits, TLS requirements, idle behaviour and `LOAD DATA LOCAL INFILE` support). Decide within the first 90 minutes; if none works, use the fallback in §9 and say so in the README.
2. Whether to add an LLM key for insights (the `rules` provider works without one).
3. The demo access key value to publish in the README.
4. Whether the evaluator wants the shared-key gate left on. If in doubt, leave it on and put the one-click `?key=` link in the README.

---

## 16. AI-assisted development log (`docs/ai-usage.md`)

The hiring team asks for AI coding agents to be "used responsibly (you review and test what they write)". Keep a short running log while building, and commit it.

For each phase record:

1. **Tool and task:** e.g. "Antigravity, Phase 3: generated the `/trend` report function and tests."
2. **What you reviewed by hand:** the SQL, the metric definitions, the filter handling.
3. **How you verified it:** reconciliation numbers from `validate.py`, SQL spot-checks against the API, `EXPLAIN` output, tests passing.
4. **What the agent got wrong or you changed:** at least a few honest examples (e.g. counting rows instead of distinct bills, using `DATE(order_datetime)` in a WHERE clause, an unbounded query).
5. **Rules you gave it:** the "stop and ask if the data disagrees with PLAN.md" rule, and the requirement to bind all SQL parameters.

Be ready to explain any line of the code in the repo without the agent. The README's section 10 summarizes this log in a few sentences.
