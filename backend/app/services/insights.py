from __future__ import annotations

import json
import logging
import statistics
from typing import Any, Protocol

import httpx
from sqlalchemy.engine import Connection

from ..config import settings
from ..reports import breakdown, heatmap, kpis, top_items, trend
from ..reports.heatmap import DOW_LABELS
from .filters import SalesFilters

logger = logging.getLogger(__name__)


def build_facts(conn: Connection, filters: SalesFilters) -> dict[str, Any]:
    """Build a compact aggregate-only facts object (never raw rows)."""
    kpi_res = kpis.execute(conn, filters)["current"]
    outlet_rows = breakdown.execute(conn, filters, by="outlet")["data"]
    order_type_rows = breakdown.execute(conn, filters, by="order_type")["data"]
    top_item_rows = top_items.execute(conn, filters, limit=1, metric="revenue")["data"]
    heat_rows = heatmap.execute(conn, filters)["data"]
    monthly_rows = trend.execute(conn, filters, grain="month")["data"]
    daily_rows = trend.execute(conn, filters, grain="day")["data"]

    top_outlet = outlet_rows[0] if outlet_rows else None
    bottom_outlet = outlet_rows[-1] if len(outlet_rows) > 1 else None

    total_orders = kpi_res["orders"]
    delivery_row = next((r for r in order_type_rows if r["name"] == "Delivery"), None)
    delivery_share_pct = (
        round((delivery_row["orders"] / total_orders) * 100.0, 1)
        if delivery_row and total_orders > 0
        else 0.0
    )

    peak_cell = max(heat_rows, key=lambda r: r["orders"], default=None)
    if peak_cell and peak_cell["orders"] == 0:
        peak_cell = None

    # Month-over-month change on complete months, noting partial months
    complete_months = [m for m in monthly_rows if not m["partial"]]
    partial_months = [m["period"] for m in monthly_rows if m["partial"]]
    mom_change = None
    if len(complete_months) >= 2 and complete_months[-2]["revenue"] > 0:
        prev_m, curr_m = complete_months[-2], complete_months[-1]
        pct = round(((curr_m["revenue"] - prev_m["revenue"]) / prev_m["revenue"]) * 100.0, 1)
        mom_change = {
            "from_month": prev_m["period"],
            "to_month": curr_m["period"],
            "from_revenue": prev_m["revenue"],
            "to_revenue": curr_m["revenue"],
            "pct_change": pct,
        }

    # Days whose revenue is > 2 standard deviations from the mean
    anomalous_days: list[dict[str, Any]] = []
    if len(daily_rows) >= 3:
        revs = [d["revenue"] for d in daily_rows]
        mean_rev = statistics.mean(revs)
        std_rev = statistics.pstdev(revs)
        if std_rev > 0:
            outliers = [
                {
                    "date": d["period"],
                    "revenue": d["revenue"],
                    "z_score": round((d["revenue"] - mean_rev) / std_rev, 2),
                }
                for d in daily_rows
                if abs(d["revenue"] - mean_rev) > 2.0 * std_rev
            ]
            outliers.sort(key=lambda x: abs(x["z_score"]), reverse=True)
            anomalous_days = outliers[:3]

    return {
        "totals": {
            "revenue": kpi_res["revenue"],
            "orders": kpi_res["orders"],
            "aov": kpi_res["aov"],
        },
        "top_outlet": top_outlet,
        "bottom_outlet": bottom_outlet,
        "delivery_share_pct": delivery_share_pct,
        "peak_slot": (
            {
                "day": DOW_LABELS[peak_cell["dow"]],
                "hour": peak_cell["hour"],
                "orders": peak_cell["orders"],
            }
            if peak_cell
            else None
        ),
        "best_item": top_item_rows[0] if top_item_rows else None,
        "mom_change": mom_change,
        "partial_months": partial_months,
        "anomalous_days": anomalous_days,
    }


class InsightsProvider(Protocol):
    def generate(self, facts: dict[str, Any]) -> list[str]: ...


class RulesInsightsProvider:
    """Deterministic, zero-dependency insights built from aggregate facts."""

    def generate(self, facts: dict[str, Any]) -> list[str]:
        totals = facts["totals"]
        if totals["orders"] == 0:
            return ["No orders match the current filter selection."]

        insights: list[str] = []
        top_o = facts.get("top_outlet")
        bot_o = facts.get("bottom_outlet")
        if top_o and bot_o:
            insights.append(
                f"{top_o['name']} leads revenue at ₹{top_o['revenue']:,.0f} "
                f"({top_o['orders']:,} orders), while {bot_o['name']} trails at "
                f"₹{bot_o['revenue']:,.0f}."
            )
        elif top_o:
            insights.append(
                f"{top_o['name']} generated ₹{top_o['revenue']:,.0f} across "
                f"{top_o['orders']:,} orders."
            )

        insights.append(
            f"Delivery accounts for {facts['delivery_share_pct']:.1f}% of filtered orders "
            f"(overall AOV ₹{totals['aov']:,.2f})."
        )

        peak = facts.get("peak_slot")
        if peak:
            insights.append(
                f"Peak order volume occurs on {peak['day']} at {peak['hour']:02d}:00 "
                f"({peak['orders']:,} orders)."
            )

        best = facts.get("best_item")
        if best:
            insights.append(
                f"Top revenue item is {best['item_name']} ({best['group_name']}) with "
                f"₹{best['revenue']:,.0f} across {best['qty']:,} units."
            )

        mom = facts.get("mom_change")
        if mom:
            direction = "rose" if mom["pct_change"] >= 0 else "fell"
            caveat = ""
            if facts.get("partial_months"):
                caveat = f" (excluding partial months: {', '.join(facts['partial_months'])})"
            insights.append(
                f"Month-over-month revenue {direction} {abs(mom['pct_change']):.1f}% "
                f"from {mom['from_month']} to {mom['to_month']}{caveat}."
            )

        anomalies = facts.get("anomalous_days") or []
        if anomalies:
            top_anom = anomalies[0]
            insights.append(
                f"Notable daily outlier: {top_anom['date']} recorded ₹{top_anom['revenue']:,.0f} "
                f"({top_anom['z_score']:+.2f}σ from the daily mean)."
            )
        return insights


def _build_llm_prompt(facts: dict[str, Any]) -> str:
    return (
        "You are a retail analytics assistant. Using ONLY the JSON aggregate facts below, "
        "write 3 to 5 concise plain-language observations. Never invent numbers or extrapolate. "
        "Note partial months if citing month-over-month changes. Return a JSON array of strings.\n\n"
        f"Facts:\n{json.dumps(facts, indent=2)}"
    )


def _parse_llm_list(text_out: str) -> list[str]:
    cleaned = text_out.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    parsed = json.loads(cleaned)
    if isinstance(parsed, list) and all(isinstance(x, str) for x in parsed) and parsed:
        return parsed[:5]
    raise ValueError("LLM output was not a non-empty list of strings")


class GeminiInsightsProvider:
    DEFAULT_MODEL = "gemini-2.5-flash-lite"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def generate(self, facts: dict[str, Any]) -> list[str]:
        model = settings.llm_model or self.DEFAULT_MODEL
        # Key goes in a header, not the URL, so it can never appear in logged errors.
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": self.api_key},
            json={
                "contents": [{"parts": [{"text": _build_llm_prompt(facts)}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        text_out = data["candidates"][0]["content"]["parts"][0]["text"]
        return _parse_llm_list(text_out)


class AnthropicInsightsProvider:
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def generate(self, facts: dict[str, Any]) -> list[str]:
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-3-5-haiku-latest",
                "max_tokens": 400,
                "messages": [{"role": "user", "content": _build_llm_prompt(facts)}],
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        text_out = data["content"][0]["text"]
        return _parse_llm_list(text_out)


def generate_insights(conn: Connection, filters: SalesFilters) -> dict[str, Any]:
    """Generate insights via configured provider, falling back to rules on any error."""
    facts = build_facts(conn, filters)
    rules = RulesInsightsProvider()
    requested = settings.insights_provider.lower().strip()

    if requested in {"", "rules"} or not settings.llm_api_key:
        return {
            "provider": "rules",
            "ai_generated": False,
            "fallback_used": requested not in {"", "rules"},
            "insights": rules.generate(facts),
            "facts": facts,
        }

    provider: InsightsProvider
    if requested == "gemini":
        provider = GeminiInsightsProvider(settings.llm_api_key)
    elif requested == "anthropic":
        provider = AnthropicInsightsProvider(settings.llm_api_key)
    else:
        return {
            "provider": "rules",
            "ai_generated": False,
            "fallback_used": True,
            "insights": rules.generate(facts),
            "facts": facts,
        }

    try:
        items = provider.generate(facts)
        return {
            "provider": requested,
            "ai_generated": True,
            "fallback_used": False,
            "insights": items,
            "facts": facts,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM insights provider %s failed (%s); falling back to rules", requested, exc)
        return {
            "provider": "rules",
            "ai_generated": False,
            "fallback_used": True,
            "insights": rules.generate(facts),
            "facts": facts,
        }
