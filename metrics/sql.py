"""SQL-building helpers shared by the metric builders.

Builders compile SQL from typed parameters. The only caller-controlled text that reaches SQL is a filter value,
and it must pass `safe_value`; everything else is a column name chosen by code.
"""

from __future__ import annotations

import re

from metrics.periods import TODAY, Period, fy_bounds
from metrics.types import Params, Refusal

SAFE_VALUE = re.compile(r"^[A-Za-z0-9_\- ]+$")

GEO = ["region_code", "sub_region", "territory_code", "distributor_id"]
GEO_CATEGORY = GEO + ["category"]
ALL_REGIONS = ["NA", "BR", "EU", "IN"]


def safe_value(x) -> str:
    x = str(x)
    if not SAFE_VALUE.match(x):
        raise Refusal(f"Unsafe value '{x}'.")
    return x


def where(filters: dict | None, allowed: list, extra: list | None = None, alias: str | None = None) -> str:
    """AND-clauses for the filters that apply to this table (others are ignored). `alias` prefixes the column."""
    parts = []
    for col, value in (filters or {}).items():
        if col not in allowed:
            continue
        qualified = f"{alias}.{col}" if alias else col
        if isinstance(value, (list, tuple)):
            parts.append(f"{qualified} IN ({', '.join(repr(safe_value(v)) for v in value)})")
        else:
            parts.append(f"{qualified} = '{safe_value(value)}'")
    parts += extra or []
    return (" AND " + " AND ".join(parts)) if parts else ""


def dim_select(dims: list, date_col: str | None = None) -> tuple[list, list]:
    """SELECT and GROUP BY expressions for the requested dimensions."""
    select, group = [], []
    for d in dims:
        if d == "distributor_id":
            select += ["distributor_id", "min(distributor_name) AS distributor_name"]
            group.append("distributor_id")
        elif d == "month":
            select.append(f"strftime(date_trunc('month', {date_col}), '%Y-%m') AS month")
            group.append("month")
        else:
            select.append(d)
            group.append(d)
    return select, group


def dim_columns(dims: list) -> tuple[str, str]:
    """('a, b, ', 'a, b') for splicing dimension columns before aggregates; both empty when there are none."""
    return ", ".join(dims) + (", " if dims else ""), ", ".join(dims)


def select_sql(select: list, source: str, where_clause: str, group: list, order: str | None = None) -> str:
    sql = f"SELECT {', '.join(select)}\nFROM {source}\nWHERE true{where_clause}"
    if group:
        sql += f"\nGROUP BY {', '.join(group)}"
    if order:
        sql += f"\nORDER BY {order}"
    return sql


def as_of(p: Params):
    return p.as_of or TODAY


def period_of(p: Params) -> Period:
    """The requested period (default: FY2026), clipped to the as-of date."""
    return (p.period or fy_bounds(2026)).clip(p.as_of)
