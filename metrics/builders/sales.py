"""SQL builders for sell-in based metrics: gross, net, returns, targets and the Sales Ops to Finance bridge."""

from __future__ import annotations

from metrics.periods import lit
from metrics.sql import GEO, GEO_CATEGORY, as_of, dim_columns, dim_select, period_of, select_sql, where
from metrics.types import Params, Refusal


def gross_salesops(p: Params) -> str:
    """M01: positive lines by order date, local currency kept next to a USD figure for display."""
    per = period_of(p)
    select, group = dim_select([d for d in p.dims if d != "currency"] + ["currency"], "order_date")
    select += ["SUM(amt_local) AS gross_local", "SUM(amt_usd) AS gross_usd_display", "SUM(quantity) AS packs"]
    clause = f" AND quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, GEO_CATEGORY)
    return select_sql(select, "si", clause, group)


def gross_finance(p: Params) -> str:
    """M02 (gross part): every invoice line, USD, by invoice date."""
    per = period_of(p)
    select, group = dim_select(p.dims, "invoice_date")
    select += ["SUM(amt_usd) AS gross_usd", "SUM(quantity) AS packs"]
    clause = f" AND invoice_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, GEO_CATEGORY)
    return select_sql(select, "si", clause, group)


def packs_sold(p: Params) -> str:
    per = period_of(p)
    select, group = dim_select(p.dims, "order_date")
    select.append("SUM(quantity) AS packs")
    clause = f" AND quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, GEO_CATEGORY)
    return select_sql(select, "si", clause, group)


def _gross_returns_credits(p: Params, with_credits: bool = True) -> tuple[str, str, str]:
    """UNION ALL of invoices, returns and (optionally) scheme credits, each on its own date column.

    Returns (union_sql, dimension_prefix, group_by). Columns: gross, ret, cred, gross_pos.
    """
    per = period_of(p)
    cols, group = dim_columns(p.dims)
    between = lambda col: f"{col} BETWEEN {lit(per.start)} AND {lit(per.end)}"  # noqa: E731
    parts = [
        f"SELECT {cols}amt_usd AS gross, 0.0 AS ret, 0.0 AS cred, 0.0 AS gross_pos FROM si WHERE {between('invoice_date')}"
        + where(p.filters, GEO_CATEGORY),
        f"SELECT {cols}0.0, credit_usd, 0.0, 0.0 FROM ret WHERE {between('return_date')}" + where(p.filters, GEO_CATEGORY),
    ]
    if with_credits:  # credits carry no category, so a category filter is ignored for them (net refuses it earlier)
        parts.append(
            f"SELECT {cols}0.0, 0.0, amt_usd, 0.0 FROM cr WHERE status <> 'Cancelled' AND {between('accrual_date')}"
            + where(p.filters, GEO)
        )
    return " UNION ALL ".join(parts), cols, group


def net_sales(p: Params) -> str:
    """M02: gross minus returns (by return date) minus non-cancelled scheme credits (by accrual date)."""
    if "category" in p.filters:
        raise Refusal(
            "Net sales cannot be filtered by product category: scheme credits carry no category, "
            "so a category net figure would be wrong."
        )
    if "category" in p.dims:
        raise Refusal("Net sales cannot be split by product category: scheme credits carry no category.")
    union, cols, group = _gross_returns_credits(p)
    return (
        f"SELECT {cols}SUM(gross) AS gross_usd, SUM(ret) AS returns_usd, SUM(cred) AS credits_usd, "
        f"SUM(gross) - SUM(ret) - SUM(cred) AS net_usd\nFROM (\n{union}\n) t" + (f"\nGROUP BY {group}" if group else "")
    )


def return_rate_finance(p: Params) -> str:
    """M06: returns credited in the period over gross invoiced in the same period."""
    union, cols, group = _gross_returns_credits(p, with_credits=False)
    return (
        f"SELECT {cols}SUM(ret) AS returns_usd, SUM(gross) AS gross_usd, SUM(ret) / NULLIF(SUM(gross), 0) AS return_rate\n"
        f"FROM (\n{union}\n) t" + (f"\nGROUP BY {group}" if group else "")
    )


def return_rate_salesops(p: Params) -> str:
    """M05: packs returned from a season's orders over packs sold that season (returns matched to their original order)."""
    per = period_of(p)
    cols, group = dim_columns(p.dims)
    ret_cols = ", ".join(f"r.{d}" for d in p.dims) + (", " if p.dims else "")
    sold = (
        f"SELECT {cols}quantity AS sold, 0 AS back FROM si WHERE quantity > 0 "
        f"AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, GEO_CATEGORY)
    )
    back = (
        f"SELECT {ret_cols}0, r.quantity FROM ret r JOIN (SELECT DISTINCT order_id, order_date FROM si) o ON o.order_id = r.original_order_id "
        f"WHERE o.order_date BETWEEN {lit(per.start)} AND {lit(per.end)} AND r.return_date <= {lit(as_of(p))}"
        + where(p.filters, GEO_CATEGORY, alias="r")
    )
    return (
        f"SELECT {cols}SUM(sold) AS packs_sold, SUM(back) AS packs_returned, SUM(back) / NULLIF(SUM(sold), 0) AS return_rate\n"
        f"FROM (\n{sold}\nUNION ALL\n{back}\n) t" + (f"\nGROUP BY {group}" if group else "")
    )


def target_achievement(p: Params) -> str:
    """M04: Sales Ops gross over target per territory (and category), local currency unless currencies are mixed."""
    per = period_of(p)
    dims = ["cat" if d == "category" else d for d in p.dims]
    cols, group = dim_columns(dims)
    target_filters = {("product_category" if k == "category" else k): v for k, v in p.filters.items()}
    sales = (
        f"SELECT territory_code, region_code, sub_region, category AS cat, currency, SUM(amt_local) AS sl, SUM(amt_usd) AS su FROM si "
        f"WHERE quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}{where(p.filters, GEO_CATEGORY)} GROUP BY ALL"
    )
    targets = (
        f"SELECT territory_code, region_code, sub_region, product_category AS cat, currency, SUM(target_gross_local) AS tl, SUM(target_usd) AS tu FROM tg "
        f"WHERE quarter_start BETWEEN {lit(per.start)} AND {lit(per.end)}{where(target_filters, GEO + ['product_category'])} GROUP BY ALL"
    )
    return (
        f"SELECT {cols}count(DISTINCT currency) AS n_cur, min(currency) AS currency, SUM(sl) AS sales_local, SUM(tl) AS target_local, "
        f"SUM(su) AS sales_usd, SUM(tu) AS target_usd,\n"
        f"       CASE WHEN count(DISTINCT currency) = 1 THEN SUM(sl) / NULLIF(SUM(tl), 0) ELSE SUM(su) / NULLIF(SUM(tu), 0) END AS attainment\n"
        f"FROM (SELECT coalesce(s.territory_code, t.territory_code) AS territory_code, coalesce(s.region_code, t.region_code) AS region_code, "
        f"coalesce(s.sub_region, t.sub_region) AS sub_region, coalesce(s.cat, t.cat) AS cat, coalesce(s.currency, t.currency) AS currency, "
        f"coalesce(sl, 0) sl, coalesce(su, 0) su, coalesce(tl, 0) tl, coalesce(tu, 0) tu\n"
        f"      FROM ({sales}) s FULL OUTER JOIN ({targets}) t ON s.territory_code = t.territory_code AND s.cat = t.cat) x"
        + (f"\nGROUP BY {group}" if group else "")
    )


def reconciliation_bridge(p: Params) -> str:
    """One row with each step from Sales Ops gross to Finance net."""
    per = period_of(p)
    flt = where(p.filters, GEO)
    between = f"BETWEEN {lit(per.start)} AND {lit(per.end)}"
    return (
        f"SELECT\n"
        f"  (SELECT SUM(amt_usd) FROM si WHERE quantity > 0 AND order_date {between}{flt}) AS s1_salesops_usd_display,\n"
        f"  (SELECT SUM(amt_usd) FROM si WHERE quantity > 0 AND invoice_date {between}{flt}) AS s2_invoice_date_basis,\n"
        f"  (SELECT SUM(amt_usd) FROM si WHERE invoice_date {between}{flt}) AS s3_gross_all_lines,\n"
        f"  coalesce((SELECT SUM(credit_usd) FROM ret WHERE return_date {between}{flt}), 0) AS returns_usd,\n"
        f"  coalesce((SELECT SUM(amt_usd) FROM cr WHERE status <> 'Cancelled' AND accrual_date {between}{flt}), 0) AS credits_usd,\n"
        f"  (SELECT SUM(amt_local) FROM si WHERE quantity > 0 AND order_date {between}{flt}) AS salesops_local_mixed_check,\n"
        f"  (SELECT string_agg(DISTINCT currency, '+') FROM si WHERE quantity > 0 AND order_date {between}{flt}) AS currencies"
    )
