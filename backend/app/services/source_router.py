from __future__ import annotations

from .filters import SalesFilters


def choose_source(
    filters: SalesFilters,
    endpoint: str,
    *,
    by: str | None = None,
) -> str:
    """Decide the optimal backing table for a request based on active filters."""
    if endpoint in {"kpis", "trend"}:
        return "line_items" if filters.has_line_filters else "agg_daily"

    if endpoint == "breakdown":
        if by == "group":
            return "line_items" if filters.item_id else "agg_daily_group"
        return "line_items" if filters.has_line_filters else "agg_daily"

    if endpoint == "heatmap":
        return "line_items" if filters.has_line_filters else "orders"

    if endpoint in {"top_items", "records", "export"}:
        return "line_items"

    raise ValueError(f"Unknown endpoint for source routing: {endpoint}")
