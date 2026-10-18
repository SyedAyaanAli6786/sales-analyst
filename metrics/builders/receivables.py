"""SQL builders for receivables snapshots and scheme credits."""

from __future__ import annotations

from metrics.periods import lit
from metrics.sql import GEO, as_of, dim_select, select_sql, where
from metrics.thresholds import CREDIT_ISSUE_POLICY_DAYS
from metrics.types import Params

OVERDUE_EXPR = "overdue_1_30_usd + overdue_31_60_usd + overdue_61_90_usd + overdue_90_plus_usd"
AGEING_BUCKETS = [
    "SUM(overdue_1_30_usd) AS b_1_30",
    "SUM(overdue_31_60_usd) AS b_31_60",
    "SUM(overdue_61_90_usd) AS b_61_90",
    "SUM(overdue_90_plus_usd) AS b_90_plus",
    "SUM(disputed_usd) AS disputed_usd",
    "SUM(outstanding_usd) AS outstanding_usd",
]


def _latest_snapshot(p: Params) -> str:
    return f"(SELECT max(snapshot_date) FROM ag WHERE snapshot_date <= {lit(as_of(p))})"


def _receivables(p: Params, expr: str, alias: str) -> str:
    """Latest month-end snapshot at or before the as-of date; ageing buckets are added at distributor grain."""
    select, group = dim_select(p.dims)
    select += ["max(snapshot_date) AS snapshot_date", f"SUM({expr}) AS {alias}"]
    if "distributor_id" in p.dims or p.extra.get("buckets"):
        select += AGEING_BUCKETS
    return select_sql(select, "ag", f" AND snapshot_date = {_latest_snapshot(p)}" + where(p.filters, GEO), group)


def overdue_total(p: Params) -> str:
    return _receivables(p, OVERDUE_EXPR, "overdue_usd")


def overdue_90_plus(p: Params) -> str:
    return _receivables(p, "overdue_90_plus_usd", "overdue_90_plus_usd")


def disputed_amount(p: Params) -> str:
    return _receivables(p, "disputed_usd", "disputed_usd")


def receivables_outstanding(p: Params) -> str:
    return _receivables(p, "outstanding_usd", "outstanding_usd")


def pending_credits(p: Params) -> str:
    """Accrued and not yet issued as of the date (issued after the date still counts as pending)."""
    asof = lit(as_of(p))
    age = f"date_diff('day', accrual_date, {asof})"
    select, group = dim_select(p.dims)
    pending = f"(status = 'Accrued' OR (status = 'Issued' AND issue_date > {asof})) AND accrual_date <= {asof}"
    select += [
        "count(*) AS credits",
        "SUM(amt_usd) AS pending_usd",
        "SUM(amt_local) AS pending_local",
        "min(currency) AS currency",
        f"count(*) FILTER (WHERE {age} > {CREDIT_ISSUE_POLICY_DAYS}) AS over_30_count",
        f"SUM(amt_usd) FILTER (WHERE {age} > {CREDIT_ISSUE_POLICY_DAYS}) AS over_30_usd",
        f"max({age}) AS oldest_days",
        f"median({age}) AS median_age_days",
    ]
    return select_sql(select, "cr", f" AND {pending}" + where(p.filters, GEO + ["scheme_type"]), group)


def credit_lag(p: Params) -> str:
    """Days from accrual to issue, for credits already issued by the as-of date."""
    lag = "date_diff('day', accrual_date, issue_date)"
    select, group = dim_select(p.dims)
    in_period = f" AND accrual_date BETWEEN {lit(p.period.start)} AND {lit(p.period.end)}" if p.period else ""
    select += [
        "count(*) AS issued_credits",
        f"median({lag}) AS median_days",
        f"avg({lag}) AS mean_days",
        f"quantile_cont({lag}, 0.9) AS p90_days",
        f"avg(({lag} <= {CREDIT_ISSUE_POLICY_DAYS})::int) AS share_within_30",
    ]
    return select_sql(
        select, "cr", f" AND status = 'Issued' AND issue_date <= {lit(as_of(p))}{in_period}" + where(p.filters, GEO), group
    )
