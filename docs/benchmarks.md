# Benchmarks & EXPLAIN Analysis

Measured against local MariaDB `10.4.28-MariaDB` (`127.0.0.1:3307`, 300,000 `line_items`, 110,478 `orders`).

## Endpoint Timings

| Endpoint | Cold (ms) | Warm DB (ms) | Cached (ms) |
|---|---:|---:|---:|
| `/api/filters` | 15.1 | 8.8 | 2.70 |
| `/api/kpis` | 31.5 | 26.3 | 2.80 |
| `/api/trend?grain=day` | 16.7 | 12.0 | 2.98 |
| `/api/trend?grain=month` | 14.7 | 12.7 | 3.06 |
| `/api/breakdown?by=group` | 78.2 | 78.3 | 4.92 |
| `/api/breakdown?by=outlet` | 22.5 | 23.6 | 4.60 |
| `/api/top-items?limit=10&metric=revenue` | 596.5 | 529.3 | 4.22 |
| `/api/heatmap` | 48.4 | 44.8 | 4.98 |
| `/api/records?size=50` | 14.3 | 4.6 | 2.69 |
| `/api/insights` | 648.4 | 647.6 | 4.73 |

## Rollup vs Live Fact Table

- `agg_daily` full-range KPIs: **2.93 ms**
- `line_items` full-range `COUNT(DISTINCT bill_no)`: **112.80 ms**
- Speedup: **38.5x** faster with `agg_daily` (rollups kept).

## EXPLAIN Plans

### `orders_kpi_filtered`

| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |
|---|---|---|---|---|---|---|---:|---|
| 1 | SIMPLE | orders | range | ix_orders_date_outlet,ix_orders_outlet_date,ix_orders_heat | ix_orders_outlet_date | 4 | 10788 | Using index condition |

### `orders_heatmap`

| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |
|---|---|---|---|---|---|---|---:|---|
| 1 | SIMPLE | orders | range | ix_orders_date_outlet,ix_orders_heat | ix_orders_heat | 3 | 52430 | Using where; Using index; Using temporary; Using filesort |

### `line_items_group_filtered`

| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |
|---|---|---|---|---|---|---|---:|---|
| 1 | SIMPLE | line_items | ALL | ix_li_date_group,ix_li_date_item | None | None | 299400 | Using where |

### `line_items_top_items`

| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |
|---|---|---|---|---|---|---|---:|---|
| 1 | SIMPLE | li | range | ix_li_date_group,ix_li_date_item | ix_li_date_group | 3 | 148108 | Using index condition; Using temporary; Using filesort |
| 1 | SIMPLE | i | eq_ref | PRIMARY | PRIMARY | 2 | 1 |  |

### `line_items_records_keyset`

| id | select_type | table | type | possible_keys | key | key_len | rows | Extra |
|---|---|---|---|---|---|---|---:|---|
| 1 | SIMPLE | li | range | PRIMARY | PRIMARY | 4 | 149700 | Using where |
