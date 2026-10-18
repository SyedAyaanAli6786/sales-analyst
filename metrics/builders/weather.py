"""SQL builder for the descriptive weather metric. Never used to explain sales or returns."""

from __future__ import annotations

from metrics.periods import lit
from metrics.sql import dim_select, period_of, select_sql, where
from metrics.types import Params


def rainfall_pct_of_normal(p: Params) -> str:
    per = period_of(p)
    select, group = dim_select(p.dims, "week_start")
    select += [
        "SUM(rainfall_mm) AS rainfall_mm",
        "SUM(normal_rainfall_mm) AS normal_mm",
        "SUM(rainfall_mm) / NULLIF(SUM(normal_rainfall_mm), 0) AS pct_of_normal",
    ]
    clause = f" AND week_start BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(
        p.filters, ["region_code", "sub_region", "territory_code"]
    )
    return select_sql(select, "wx", clause, group)
