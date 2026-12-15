from __future__ import annotations

import csv
import os
import sys
from datetime import date
from pathlib import Path

import pytest
from app.cache import clear_caches
from app.config import settings
from app.db import get_engine, set_engine
from app.main import app
from app.services import insights as insights_service
from app.services.filters import SalesFilters, clear_dim_id_cache
from app.services.source_router import choose_source
from fastapi.testclient import TestClient
from pydantic import ValidationError

TEST_ACCESS_KEY = "test-secret-key"


def _fixture_rows(columns: tuple[str, ...]) -> list[dict[str, object]]:
    """Hand-built 14-row dataset covering every PLAN.md §7 edge case."""
    rows = [
        # 2025-06-20 (partial first month 2025-06): Bill 1001 has 5 lines (incl. 1 free dip)
        (1001, "Koramangala", "2025-06-20 12:15:00", "Burgers", "Dine-In", "Classic Burger", 180, 2, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-06-20 12:15:00", "Sides", "Dine-In", "Loaded Fries", 120, 1, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-06-20 12:15:00", "Drinks", "Dine-In", "Coke", 60, 2, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-06-20 12:15:00", "Desserts", "Dine-In", "Choco Brownie", 100, 1, "Cash/Card/Coupon", "Burger Town"),
        (1001, "Koramangala", "2025-06-20 12:15:00", "Extras", "Dine-In", "Dip - BBQ", 0, 2, "Cash/Card/Coupon", "Burger Town"),
        # 2025-06-22 (gap day 2025-06-21 has 0 orders!): Bill 1002 is free-dip-only
        (1002, "Indiranagar", "2025-06-22 14:00:00", "Extras", "Takeaway", "Dip - BBQ", 0, 1, "Dineout", "Burger Town"),
        (1002, "Indiranagar", "2025-06-22 14:00:00", "Extras", "Takeaway", "Dip - Mayo", 0, 2, "Dineout", "Burger Town"),
        # 2025-07-05 (full month 2025-07): Delivery + ZomatoPay (no Dineout for Delivery)
        (1003, "HSR Layout", "2025-07-05 19:30:00", "Burgers", "Delivery", "Classic Burger", 180, 1, "ZomatoPay", "Burger Town"),
        (1003, "HSR Layout", "2025-07-05 19:30:00", "Drinks", "Delivery", "Coke", 60, 1, "ZomatoPay", "Burger Town"),
        # 2025-07-12: Delivery + SwiggyPay
        (1004, "Koramangala", "2025-07-12 20:00:00", "Combos", "Delivery", "Combo Meal", 250, 2, "SwiggyPay", "Burger Town"),
        (1004, "Koramangala", "2025-07-12 20:00:00", "Extras", "Delivery", "Dip - Mayo", 0, 1, "SwiggyPay", "Burger Town"),
        # 2025-08-03 (partial last month 2025-08): Dine-In + Dineout
        (1005, "Indiranagar", "2025-08-03 13:00:00", "Burgers", "Dine-In", "Spicy Burger", 200, 1, "Dineout", "Burger Town"),
        (1005, "Indiranagar", "2025-08-03 13:00:00", "Sides", "Dine-In", "Loaded Fries", 120, 2, "Dineout", "Burger Town"),
        # 2025-08-10: Takeaway + Cash/Card/Coupon
        (1006, "HSR Layout", "2025-08-10 18:45:00", "Desserts", "Takeaway", "Choco Brownie", 100, 3, "Cash/Card/Coupon", "Burger Town"),
    ]
    return [dict(zip(columns, r, strict=True)) for r in rows]


@pytest.fixture(autouse=True)
def _reset_key_and_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "access_key", TEST_ACCESS_KEY)
    clear_caches()
    clear_dim_id_cache()


@pytest.fixture(scope="module")
def mariadb_client(tmp_path_factory: pytest.TempPathFactory):
    db_url = os.environ.get("ETL_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("Set ETL_TEST_DATABASE_URL to run Phase 3 MariaDB integration tests")

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from etl.load import STAGING_COLUMNS, create_etl_engine, load_csv

    tmp_dir = tmp_path_factory.mktemp("api_fixture")
    csv_path = tmp_dir / "fixture.csv"
    rows = _fixture_rows(STAGING_COLUMNS)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(STAGING_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)

    etl_engine = create_etl_engine(db_url, local_infile=True)
    load_csv(csv_path, etl_engine, allow_local_infile=True)

    prev_engine = get_engine()
    set_engine(etl_engine)
    clear_caches()
    clear_dim_id_cache()

    with TestClient(app) as c:
        yield c

    set_engine(prev_engine)
    clear_caches()
    clear_dim_id_cache()


def test_source_router_selects_expected_tables() -> None:
    base = SalesFilters(outlet_id=[1])
    with_group = SalesFilters(group_id=[1])
    with_item = SalesFilters(item_id=[1])

    assert choose_source(base, "kpis") == "agg_daily"
    assert choose_source(with_group, "kpis") == "line_items"
    assert choose_source(with_item, "kpis") == "line_items"

    assert choose_source(base, "trend") == "agg_daily"
    assert choose_source(with_group, "trend") == "line_items"

    assert choose_source(base, "breakdown", by="group") == "agg_daily_group"
    assert choose_source(with_group, "breakdown", by="group") == "agg_daily_group"
    assert choose_source(with_item, "breakdown", by="group") == "line_items"
    assert choose_source(with_group, "breakdown", by="outlet") == "line_items"

    assert choose_source(base, "heatmap") == "orders"
    assert choose_source(with_group, "heatmap") == "line_items"


def test_sales_filters_rejects_inverted_dates() -> None:
    with pytest.raises(ValidationError):
        SalesFilters(date_from=date(2025, 7, 10), date_to=date(2025, 7, 1))


def test_auth_requires_access_key() -> None:
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    for path in (
        "/api/filters",
        "/api/kpis",
        "/api/trend",
        "/api/breakdown",
        "/api/top-items",
        "/api/heatmap",
        "/api/records",
        "/api/export.csv",
        "/api/insights",
    ):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"X-Access-Key": "wrong"}).status_code == 401


def test_insights_llm_falls_back_to_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "insights_provider", "gemini")
    monkeypatch.setattr(settings, "llm_api_key", "fake-key")

    def boom(*_args, **_kwargs):
        raise RuntimeError("rate limited")

    monkeypatch.setattr(insights_service.httpx, "post", boom)
    monkeypatch.setattr(
        insights_service,
        "build_facts",
        lambda _conn, _filters: {
            "totals": {"revenue": 1000.0, "orders": 5, "aov": 200.0},
            "top_outlet": {"name": "Koramangala", "revenue": 600.0, "orders": 3},
            "bottom_outlet": {"name": "HSR Layout", "revenue": 400.0, "orders": 2},
            "delivery_share_pct": 40.0,
            "peak_slot": {"day": "Fri", "hour": 19, "orders": 2},
            "best_item": {
                "item_name": "Classic Burger",
                "group_name": "Burgers",
                "revenue": 540.0,
                "qty": 3,
            },
            "mom_change": None,
            "partial_months": ["2025-06"],
            "anomalous_days": [],
        },
    )

    res = insights_service.generate_insights(None, SalesFilters())  # type: ignore[arg-type]
    assert res["provider"] == "rules"
    assert res["ai_generated"] is False
    assert res["fallback_used"] is True
    assert len(res["insights"]) >= 3


def test_api_metrics_edge_cases_and_caching(mariadb_client: TestClient) -> None:
    headers = {"X-Access-Key": TEST_ACCESS_KEY}

    # 1. /api/filters
    r_filters = mariadb_client.get("/api/filters", headers=headers)
    assert r_filters.status_code == 200
    f_body = r_filters.json()
    assert f_body["brand"] == "Burger Town"
    assert f_body["min_date"] == "2025-06-20"
    assert f_body["max_date"] == "2025-08-10"
    assert len(f_body["outlets"]) == 3
    assert len(f_body["groups"]) == 6

    outlets_by_name = {o["name"]: o["id"] for o in f_body["outlets"]}
    groups_by_name = {g["name"]: g["id"] for g in f_body["groups"]}
    order_types_by_name = {o["name"]: o["id"] for o in f_body["order_types"]}
    settlements_by_name = {s["name"]: s["id"] for s in f_body["settlements"]}

    # 2. Bill 1001 has 5 lines (incl. 1 free dip) -> counts as 1 order, free dip adds 0 revenue
    r_b1 = mariadb_client.get(
        "/api/kpis?date_from=2025-06-20&date_to=2025-06-20",
        headers=headers,
    )
    assert r_b1.status_code == 200
    b1_cur = r_b1.json()["current"]
    assert b1_cur["records"] == 5
    assert b1_cur["orders"] == 1
    assert b1_cur["revenue"] == 700.0  # 180*2 + 120 + 60*2 + 100 + 0*2
    assert b1_cur["aov"] == 700.0
    assert b1_cur["items_per_order"] == 8.0

    # 3. Full dataset includes dip-only Bill 1002 -> aov_excl_free_only_bills excludes it
    r_all = mariadb_client.get("/api/kpis", headers=headers)
    assert r_all.status_code == 200
    all_cur = r_all.json()["current"]
    # Total revenue: 700 + 0 + 240 + 500 + 440 + 300 = 2180; 6 orders (5 paid)
    assert all_cur["orders"] == 6
    assert all_cur["records"] == 14
    assert all_cur["revenue"] == 2180.0
    assert all_cur["aov"] == round(2180.0 / 6, 2)
    assert all_cur["aov_excl_free_only_bills"] == round(2180.0 / 5, 2)

    # 4. Group filter yields distinct bills containing that group (Burgers in 1001, 1003, 1005 -> 3 orders)
    burgers_id = groups_by_name["Burgers"]
    r_grp = mariadb_client.get(f"/api/kpis?group_id={burgers_id}", headers=headers)
    assert r_grp.status_code == 200
    assert r_grp.json()["source"] == "line_items"
    assert r_grp.json()["current"]["orders"] == 3
    assert r_grp.json()["current"]["records"] == 3

    # 5. Breakdown by group does not expose orders (avoid double counting)
    r_bd_grp = mariadb_client.get("/api/breakdown?by=group", headers=headers)
    assert r_bd_grp.status_code == 200
    assert all("orders" not in row for row in r_bd_grp.json()["data"])

    # 6. Date range entirely outside data -> empty state, not an error
    r_out_kpis = mariadb_client.get(
        "/api/kpis?date_from=2024-01-01&date_to=2024-01-10", headers=headers
    )
    assert r_out_kpis.status_code == 200
    assert r_out_kpis.json()["current"]["orders"] == 0
    r_out_trend = mariadb_client.get(
        "/api/trend?grain=day&date_from=2024-01-01&date_to=2024-01-10", headers=headers
    )
    assert r_out_trend.status_code == 200
    assert r_out_trend.json()["data"] == []

    # 7. date_from > date_to -> 422; unknown ID -> 422
    assert (
        mariadb_client.get(
            "/api/kpis?date_from=2025-07-10&date_to=2025-07-01", headers=headers
        ).status_code
        == 422
    )
    assert mariadb_client.get("/api/kpis?outlet_id=999", headers=headers).status_code == 422

    # 8. Partial month flagged AND zero-order day 2025-06-21 appears as 0 in daily trend
    r_trend_m = mariadb_client.get("/api/trend?grain=month", headers=headers)
    assert r_trend_m.status_code == 200
    months = {m["period"]: m for m in r_trend_m.json()["data"]}
    assert months["2025-06"]["partial"] is True
    assert months["2025-07"]["partial"] is False
    assert months["2025-08"]["partial"] is True

    r_trend_d = mariadb_client.get(
        "/api/trend?grain=day&date_from=2025-06-20&date_to=2025-06-22", headers=headers
    )
    assert r_trend_d.status_code == 200
    days = {d["period"]: d for d in r_trend_d.json()["data"]}
    assert days["2025-06-21"]["orders"] == 0
    assert days["2025-06-21"]["revenue"] == 0.0

    # 9. Invalid order_type / settlement combo (Delivery + Dineout) -> zeros, not an error
    deliv_id = order_types_by_name["Delivery"]
    dineout_id = settlements_by_name["Dineout"]
    r_combo = mariadb_client.get(
        f"/api/kpis?order_type_id={deliv_id}&settlement_id={dineout_id}", headers=headers
    )
    assert r_combo.status_code == 200
    assert r_combo.json()["current"]["orders"] == 0
    assert r_combo.json()["current"]["revenue"] == 0.0

    # 10. Repeated params work (Koramangala + Indiranagar -> 1001, 1002, 1004, 1005 -> 4 orders)
    o1, o2 = outlets_by_name["Koramangala"], outlets_by_name["Indiranagar"]
    r_rep = mariadb_client.get(
        f"/api/kpis?outlet_id={o1}&outlet_id={o2}", headers=headers
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["current"]["orders"] == 4

    # 11. Cache hit returns identical JSON & ETag returns 304
    assert r_rep.headers["X-Cache"] == "MISS"
    r_rep2 = mariadb_client.get(
        f"/api/kpis?outlet_id={o2}&outlet_id={o1}", headers=headers
    )
    assert r_rep2.status_code == 200
    assert r_rep2.headers["X-Cache"] == "HIT"
    assert r_rep2.json() == r_rep.json()
    etag = r_rep2.headers["ETag"]
    r_304 = mariadb_client.get(
        f"/api/kpis?outlet_id={o1}&outlet_id={o2}",
        headers={**headers, "If-None-Match": etag},
    )
    assert r_304.status_code == 304

    # 12. Keyset pagination on /api/records
    p1 = mariadb_client.get("/api/records?size=5", headers=headers)
    assert p1.status_code == 200
    b_p1 = p1.json()
    assert len(b_p1["data"]) == 5
    assert b_p1["has_more"] is True
    p2 = mariadb_client.get(
        f"/api/records?size=5&cursor={b_p1['next_cursor']}", headers=headers
    )
    assert p2.status_code == 200
    assert len(p2.json()["data"]) == 5
    assert {r["line_id"] for r in b_p1["data"]}.isdisjoint(
        {r["line_id"] for r in p2.json()["data"]}
    )

    # 13. Export CSV streaming
    r_csv = mariadb_client.get("/api/export.csv", headers=headers)
    assert r_csv.status_code == 200
    csv_lines = r_csv.text.strip().splitlines()
    assert len(csv_lines) == 15  # 1 header + 14 fixture rows

    # 14. Insights endpoint
    r_ins = mariadb_client.get("/api/insights", headers=headers)
    assert r_ins.status_code == 200
    ins_body = r_ins.json()
    assert ins_body["provider"] == "rules"
    assert ins_body["ai_generated"] is False
    assert len(ins_body["insights"]) >= 3
