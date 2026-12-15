from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from cachetools import TTLCache
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection
from sqlalchemy.sql.elements import BindParameter, TextClause

from ..db import get_conn

_dim_id_cache: TTLCache[int, dict[str, set[int]]] = TTLCache(maxsize=16, ttl=3600)


class SalesFilters(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    outlet_id: list[int] = Field(default_factory=list)
    group_id: list[int] = Field(default_factory=list)
    item_id: list[int] = Field(default_factory=list)
    order_type_id: list[int] = Field(default_factory=list)
    settlement_id: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_date_order(self) -> SalesFilters:
        if (
            self.date_from is not None
            and self.date_to is not None
            and self.date_from > self.date_to
        ):
            raise ValueError("date_from must be <= date_to")
        return self

    @property
    def has_line_filters(self) -> bool:
        return bool(self.group_id or self.item_id)

    def normalized_dict(self) -> dict[str, Any]:
        return {
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
            "outlet_id": sorted(set(self.outlet_id)),
            "group_id": sorted(set(self.group_id)),
            "item_id": sorted(set(self.item_id)),
            "order_type_id": sorted(set(self.order_type_id)),
            "settlement_id": sorted(set(self.settlement_id)),
        }


def clear_dim_id_cache() -> None:
    """Reset cached dimension ID sets (for tests)."""
    _dim_id_cache.clear()


def _get_valid_dim_ids(conn: Connection) -> dict[str, set[int]]:
    engine_key = id(conn.engine)
    cached = _dim_id_cache.get(engine_key)
    if cached is not None:
        return cached

    valid = {
        "outlet_id": set(conn.execute(text("SELECT outlet_id FROM dim_outlet")).scalars().all()),
        "group_id": set(conn.execute(text("SELECT group_id FROM dim_group")).scalars().all()),
        "item_id": set(conn.execute(text("SELECT item_id FROM dim_item")).scalars().all()),
        "order_type_id": set(
            conn.execute(text("SELECT order_type_id FROM dim_order_type")).scalars().all()
        ),
        "settlement_id": set(
            conn.execute(text("SELECT settlement_id FROM dim_settlement")).scalars().all()
        ),
    }
    _dim_id_cache[engine_key] = valid
    return valid


def validate_known_ids(conn: Connection, filters: SalesFilters) -> None:
    """Reject unknown dimension IDs with HTTP 422."""
    valid = _get_valid_dim_ids(conn)
    for field in ("outlet_id", "group_id", "item_id", "order_type_id", "settlement_id"):
        supplied = getattr(filters, field)
        if not supplied:
            continue
        unknown = sorted(set(supplied) - valid[field])
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown {field}: {unknown}",
            )


def get_sales_filters(
    conn: Annotated[Connection, Depends(get_conn)],
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    outlet_id: Annotated[list[int] | None, Query()] = None,
    group_id: Annotated[list[int] | None, Query()] = None,
    item_id: Annotated[list[int] | None, Query()] = None,
    order_type_id: Annotated[list[int] | None, Query()] = None,
    settlement_id: Annotated[list[int] | None, Query()] = None,
) -> SalesFilters:
    """FastAPI dependency parsing, validating, and normalizing shared query filters."""
    try:
        filters = SalesFilters(
            date_from=date_from,
            date_to=date_to,
            outlet_id=sorted(set(outlet_id or [])),
            group_id=sorted(set(group_id or [])),
            item_id=sorted(set(item_id or [])),
            order_type_id=sorted(set(order_type_id or [])),
            settlement_id=sorted(set(settlement_id or [])),
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    validate_known_ids(conn, filters)
    return filters


def build_where(
    filters: SalesFilters,
    *,
    alias: str = "",
    include_group: bool = True,
    include_item: bool = True,
    date_from_override: date | None = None,
    date_to_override: date | None = None,
    ignore_filter_dates: bool = False,
) -> tuple[str, dict[str, Any], list[BindParameter[Any]]]:
    """Build parameterized SQL WHERE clause and expanding bindparams."""
    prefix = f"{alias}." if alias else ""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    bindparams: list[BindParameter[Any]] = []

    eff_from = date_from_override if ignore_filter_dates else (date_from_override or filters.date_from)
    eff_to = date_to_override if ignore_filter_dates else (date_to_override or filters.date_to)

    if eff_from is not None:
        clauses.append(f"{prefix}order_date >= :date_from")
        params["date_from"] = eff_from
    if eff_to is not None:
        clauses.append(f"{prefix}order_date <= :date_to")
        params["date_to"] = eff_to

    dim_specs: list[tuple[str, list[int], bool]] = [
        ("outlet_id", filters.outlet_id, True),
        ("order_type_id", filters.order_type_id, True),
        ("settlement_id", filters.settlement_id, True),
        ("group_id", filters.group_id, include_group),
        ("item_id", filters.item_id, include_item),
    ]
    for col, values, enabled in dim_specs:
        if enabled and values:
            param_name = f"p_{col}"
            clauses.append(f"{prefix}{col} IN :{param_name}")
            params[param_name] = list(values)
            bindparams.append(bindparam(param_name, expanding=True))

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params, bindparams


def prepare_query(
    sql: str,
    params: dict[str, Any],
    bindparams: list[BindParameter[Any]],
) -> TextClause:
    """Attach expanding bindparams to a SQLAlchemy text query."""
    stmt = text(sql)
    if bindparams:
        stmt = stmt.bindparams(*bindparams)
    return stmt
