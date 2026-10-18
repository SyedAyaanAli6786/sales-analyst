"""SQL builders for the distribution channel: ordering cadence, dealer scans and the stock-gap screen.

All of them measure to each region's own data end (not today), so a region whose loads failed is not penalised.
"""

from __future__ import annotations

from metrics.data_end import region_end_expr
from metrics.periods import lit
from metrics.sql import GEO, GEO_CATEGORY, as_of, dim_select, select_sql, where
from metrics.thresholds import DEALER_SCAN_GAP_DAYS, GAP_WINDOW_DAYS, STOPPED_BUYING_DAYS
from metrics.types import Params


def last_order_date(p: Params) -> str:
    select, group = dim_select(["distributor_id"] + [d for d in p.dims if d != "distributor_id"])
    select += ["max(order_date) AS last_order_date"]
    if "territory_code" not in p.dims:
        select.append("max(territory_code) AS territory_code")
    clause = f" AND quantity > 0 AND order_date <= {lit(as_of(p))}" + where(p.filters, GEO_CATEGORY)
    return select_sql(select, "si", clause, group, "last_order_date")


def stopped_buying(p: Params) -> str:
    """No order for `window_days` up to the region's data end, but orders in the same window a year earlier."""
    win = int(p.extra.get("window_days", STOPPED_BUYING_DAYS))
    t_end = region_end_expr(p.as_of, "min(region_code)")
    return (
        f"WITH l AS (SELECT distributor_id, min(distributor_name) AS distributor_name, min(territory_code) AS territory_code, min(region_code) AS region_code,\n"
        f"       {t_end} AS t_end, max(order_date) AS last_order_date FROM si WHERE quantity > 0 AND order_date <= {lit(as_of(p))}{where(p.filters, GEO)} GROUP BY distributor_id),\n"
        f"py AS (SELECT l.distributor_id, SUM(s.quantity) AS prior_year_packs FROM l JOIN si s ON s.distributor_id = l.distributor_id AND s.quantity > 0\n"
        f"       AND s.order_date > l.t_end - INTERVAL 365 DAY AND s.order_date <= l.t_end - INTERVAL 365 DAY + INTERVAL {win} DAY GROUP BY 1)\n"
        f"SELECT l.distributor_id, distributor_name, territory_code, region_code, last_order_date, t_end AS data_end,\n"
        f"       date_diff('day', last_order_date, t_end) AS days_since_order, coalesce(prior_year_packs, 0) AS prior_year_window_packs\n"
        f"FROM l LEFT JOIN py USING (distributor_id)\n"
        f"WHERE date_diff('day', last_order_date, t_end) >= {win} AND coalesce(prior_year_packs, 0) > 0\n"
        f"ORDER BY days_since_order DESC"
    )


def stock_gap_index(p: Params) -> str:
    """Index = (sell-in packs now / a year earlier) / (scanned packs now / a year earlier) over a window ending at T.

    T is each region's data end, or the fixed as-of date when `fixed_t` is set (used to replay history).
    """
    win = int(p.extra.get("window_days", GAP_WINDOW_DAYS))
    grain = (p.dims or ["distributor_id"])[0]
    t = lit(as_of(p)) if p.extra.get("fixed_t") else region_end_expr(p.as_of)
    flt = where(p.filters, GEO)
    group_select = (
        "distributor_id, min(distributor_name) AS distributor_name, min(territory_code) AS territory_code, min(region_code) AS region_code"
        if grain == "distributor_id"
        else grain
    )
    now = f"d > t_end - INTERVAL {win} DAY AND d <= t_end"
    year_ago = f"d > t_end - INTERVAL {win + 365} DAY AND d <= t_end - INTERVAL 365 DAY"
    return (
        f"WITH si_w AS (SELECT {grain}, {t} AS t_end, order_date AS d, quantity AS q, distributor_name, territory_code, region_code FROM si WHERE quantity > 0{flt}),\n"
        f"sc_w AS (SELECT {grain}, {t} AS t_end, week_start AS d, packs_scanned AS q FROM sc WHERE true{flt}),\n"
        f"a AS (SELECT {grain}, SUM(q) FILTER (WHERE {now}) AS si_now, SUM(q) FILTER (WHERE {year_ago}) AS si_prev FROM si_w GROUP BY {grain}),\n"
        f"b AS (SELECT {grain}, SUM(q) FILTER (WHERE {now}) AS sc_now, SUM(q) FILTER (WHERE {year_ago}) AS sc_prev FROM sc_w GROUP BY {grain}),\n"
        f"m AS (SELECT {group_select} FROM si_w GROUP BY {grain})\n"
        f"SELECT m.*, coalesce(si_now, 0) AS sellin_now, coalesce(si_prev, 0) AS sellin_prev, coalesce(sc_now, 0) AS scans_now, coalesce(sc_prev, 0) AS scans_prev,\n"
        f"       (si_now / NULLIF(si_prev, 0)) AS sellin_ratio, (sc_now / NULLIF(sc_prev, 0)) AS scans_ratio,\n"
        f"       (si_now / NULLIF(si_prev, 0)) / NULLIF(sc_now / NULLIF(sc_prev, 0), 0) AS gap_index,\n"
        f"       coalesce(sc_now, 0) / NULLIF(coalesce(si_now, 0), 0) AS sell_through_now, coalesce(sc_prev, 0) / NULLIF(coalesce(si_prev, 0), 0) AS sell_through_prev\n"
        f"FROM m LEFT JOIN a USING ({grain}) LEFT JOIN b USING ({grain})\nORDER BY gap_index DESC NULLS LAST"
    )


def dealers_not_scanning(p: Params) -> str:
    """Enrolled dealers whose latest scan is `window_days` or more before their region's data end."""
    win = int(p.extra.get("window_days", DEALER_SCAN_GAP_DAYS))
    t_end = region_end_expr(p.as_of, "min(region_code)")
    return (
        f"SELECT dealer_id, min(dealer_name) AS dealer_name, min(distributor_id) AS distributor_id, min(territory_code) AS territory_code, max(week_start) AS last_scan,\n"
        f"       {t_end} AS data_end, SUM(packs_scanned) AS total_packs\nFROM sc WHERE true{where(p.filters, GEO)}\nGROUP BY dealer_id\n"
        f"HAVING max(week_start) <= {t_end} - INTERVAL {win} DAY\nORDER BY total_packs DESC"
    )
