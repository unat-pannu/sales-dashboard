# Burger Town · Sales Analytics

Work in progress. See `PLAN.md` for the full plan and `docs/DEPLOY_PHASE0.md` for the deployment checklist.

## Quick start (local)
```bash
cp .env.example .env
docker compose up --build        # MariaDB + API on http://localhost:8000
cd frontend && cp .env.example .env && npm install && npm run dev
```

## ETL

Place the source workbook at `data/data.xlsx`, then run the pipeline against the local `docker-compose` MariaDB instance:

```bash
docker compose up -d mariadb
export DATABASE_URL="mysql+pymysql://sales:sales@127.0.0.1:3306/sales"

python etl/convert_xlsx.py      # data/data.xlsx -> data/sales_clean.csv (~16–40 s)
python etl/profile_check.py     # assert PLAN.md §1 ground-truth counts
python etl/load.py              # idempotent ELT load (staging_sales -> transform.sql -> indexes -> rollups)
python etl/validate.py          # reconciliation table (exits non-zero on mismatch)
```

`etl/load.py` reads `DATABASE_URL`, `DB_SSL`, and `DB_SSL_CA` from the environment (or `.env`), loads `data/sales_clean.csv` into `staging_sales` using `LOAD DATA LOCAL INFILE` with automatic fallback to batched `executemany` (batch size 5,000), runs `etl/transform.sql` and `etl/indexes.sql`, builds `agg_daily` and `agg_daily_group`, and runs `ANALYZE TABLE`. `staging_sales` is kept as an audit trail by default; pass `--drop-staging` to drop it after loading.

Live URL: _to be added after Phase 0 deploy_
