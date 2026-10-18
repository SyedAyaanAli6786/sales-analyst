"""Latest successful load date per region, from the freshness view. Brazil stops at 21 Sep 2026."""

from __future__ import annotations

from datetime import date

from metrics.periods import TODAY, lit
from metrics.sql import ALL_REGIONS
from warehouse.db import get_con


def data_end(region: str) -> date:
    """Latest successful business date for sell-in in a region."""
    row = (
        get_con()
        .cursor()
        .execute("select last_ok_date from freshness where table_name='sell_in_orders' and region=?", [region])
        .fetchone()
    )
    return row[0] if row else TODAY


def region_end_expr(as_of: date | None, column: str = "region_code") -> str:
    """SQL CASE mapping a region column to that region's data end (capped at `as_of` when given)."""

    def end_of(region):
        end = data_end(region)
        return lit(min(end, as_of) if as_of else end)

    return f"CASE {column} " + " ".join(f"WHEN '{r}' THEN {end_of(r)}" for r in ALL_REGIONS) + " END"
