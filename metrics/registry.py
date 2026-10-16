"""Certified metric registry. Each metric is typed metadata plus a SQL builder written in code.
The LLM / UI selects (metric, dims, filters, period, as_of); code compiles the SQL. No generated SQL.
"""
from __future__ import annotations
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from metrics.periods import Period, lit, TODAY, fy_bounds
from warehouse.db import get_con

SAFE = re.compile(r"^[A-Za-z0-9_\- ]+$")


class Refusal(Exception):
    def __init__(self, reason, rule="", nearest=""):
        super().__init__(reason)
        self.reason, self.rule, self.nearest = reason, rule, nearest


@dataclass
class Params:
    metric: str
    dims: list = field(default_factory=list)
    filters: dict = field(default_factory=dict)  # region_code, sub_region, territory_code, distributor_id, category
    period: Period | None = None
    as_of: date | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class Metric:
    id: str
    name: str
    owner: str
    definition: str
    domains: list
    date_basis: str
    currency_rule: str
    dims_allowed: list
    caveats: list
    build: Callable | None
    alt: str | None = None  # id of the second definition shown alongside
    needs_amounts: bool = False
    distributor_grain: bool = False
    do_not_use: bool = False
    source_ids: str = ""  # M-codes in metric_definitions


@dataclass
class Result:
    metric: Metric
    params: Params
    rows: list
    columns: list
    sql: str
    query_id: str
    scope: str = ""
    as_of: date | None = None
    notes: list = field(default_factory=list)  # data-specific caveats added at run time
    regions: list = field(default_factory=list)


GEO = ["region_code", "sub_region", "territory_code", "distributor_id"]
ALL_REGIONS = ["NA", "BR", "EU", "IN"]


def _v(x):
    x = str(x)
    if not SAFE.match(x):
        raise Refusal(f"Unsafe value '{x}'.")
    return x


def where(filters, cols_available, extra=None):
    parts = []
    for k, v in (filters or {}).items():
        if k not in cols_available:
            continue
        if isinstance(v, (list, tuple)):
            parts.append(f"{k} IN ({', '.join(repr(_v(i)) for i in v)})")
        else:
            parts.append(f"{k} = '{_v(v)}'")
    if extra:
        parts += extra
    return (" AND " + " AND ".join(parts)) if parts else ""


def dimsel(dims, datecol=None):
    sel, grp = [], []
    for d in dims:
        if d == "distributor_id":
            sel += ["distributor_id", "min(distributor_name) AS distributor_name"]
            grp.append("distributor_id")
        elif d == "month":
            sel.append(f"strftime(date_trunc('month', {datecol}), '%Y-%m') AS month")
            grp.append("month")
        elif d == "currency":
            sel.append("currency"); grp.append("currency")
        else:
            sel.append(d); grp.append(d)
    return sel, grp


def _q(sel, frm, wh, grp, order=None):
    s = f"SELECT {', '.join(sel)}\nFROM {frm}\nWHERE true{wh}"
    if grp:
        s += f"\nGROUP BY {', '.join(grp)}"
    if order:
        s += f"\nORDER BY {order}"
    return s


def data_end(region: str) -> date:
    """Latest successful business date for sell-in in a region (Brazil stops 2026-09-21)."""
    r = get_con().cursor().execute("select last_ok_date from freshness where table_name='sell_in_orders' and region=?", [region]).fetchone()
    return r[0] if r else TODAY


def _asof(p: Params):
    return p.as_of or TODAY


def _per(p: Params):
    per = p.period or fy_bounds(2026)
    return per.clip(p.as_of)


def _dimsunion(dims):
    # dims as plain column names shared by every source in a UNION ALL
    return ", ".join(dims) + (", " if dims else "")


# --------------------------------------------------------------------------- builders
def b_gross_salesops(p):
    per = _per(p)
    dims = [d for d in p.dims if d != "currency"]
    sel, grp = dimsel(dims + ["currency"], "order_date")
    sel += ["SUM(amt_local) AS gross_local", "SUM(amt_usd) AS gross_usd_display", "SUM(quantity) AS packs"]
    sql = _q(sel, "si", f" AND quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, ["region_code", "sub_region", "territory_code", "distributor_id", "category"]), grp)
    return sql


def b_gross_finance(p):
    per = _per(p)
    sel, grp = dimsel(p.dims, "invoice_date")
    sel += ["SUM(amt_usd) AS gross_usd", "SUM(quantity) AS packs"]
    return _q(sel, "si", f" AND invoice_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, ["region_code", "sub_region", "territory_code", "distributor_id", "category"]), grp)


def b_packs(p):
    per = _per(p)
    sel, grp = dimsel(p.dims, "order_date")
    sel += ["SUM(quantity) AS packs"]
    return _q(sel, "si", f" AND quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, ["region_code", "sub_region", "territory_code", "distributor_id", "category"]), grp)


def _three_way(p, with_cr=True):
    per = _per(p)
    d = p.dims
    flt = p.filters
    cols = ", ".join(d) + (", " if d else "")
    gcols = ", ".join(d)
    a = f"SELECT {cols}amt_usd AS gross, 0.0 AS ret, 0.0 AS cred, 0.0 AS gross_pos FROM si WHERE invoice_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(flt, GEO + ["category"])
    b = f"SELECT {cols}0.0, credit_usd, 0.0, 0.0 FROM ret WHERE return_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(flt, GEO + ["category"])
    parts = [a, b]
    if with_cr:
        c = f"SELECT {cols}0.0, 0.0, amt_usd, 0.0 FROM cr WHERE status <> 'Cancelled' AND accrual_date BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(flt, GEO)
        parts.append(c)
    return " UNION ALL ".join(parts), cols, gcols


def b_net(p):
    if "category" in p.filters:
        raise Refusal("Net sales cannot be filtered by product category: scheme credits carry no category, so a category net figure would be wrong.")
    for d in p.dims:
        if d == "category":
            raise Refusal("Net sales cannot be split by product category: scheme credits carry no category.")
    u, cols, g = _three_way(p)
    return (f"SELECT {cols}SUM(gross) AS gross_usd, SUM(ret) AS returns_usd, SUM(cred) AS credits_usd, "
            f"SUM(gross) - SUM(ret) - SUM(cred) AS net_usd\nFROM (\n{u}\n) t" + (f"\nGROUP BY {g}" if g else ""))


def b_rr_fin(p):
    u, cols, g = _three_way(p, with_cr=False)
    return (f"SELECT {cols}SUM(ret) AS returns_usd, SUM(gross) AS gross_usd, SUM(ret) / NULLIF(SUM(gross), 0) AS return_rate\nFROM (\n{u}\n) t"
            + (f"\nGROUP BY {g}" if g else ""))


def b_rr_ops(p):
    per = p.period or fy_bounds(2026)
    per = per.clip(p.as_of)
    d = p.dims
    cols = ", ".join(d) + (", " if d else "")
    g = ", ".join(d)
    flt = where(p.filters, GEO + ["category"])
    fltr = where({k: v for k, v in p.filters.items()}, GEO + ["category"]).replace("region_code", "r.region_code").replace("sub_region", "r.sub_region").replace("territory_code", "r.territory_code").replace("distributor_id", "r.distributor_id").replace("category", "r.category")
    rcols = ", ".join(f"r.{x}" for x in d) + (", " if d else "")
    a = f"SELECT {cols}quantity AS sold, 0 AS back FROM si WHERE quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}{flt}"
    b = (f"SELECT {rcols}0, r.quantity FROM ret r JOIN (SELECT DISTINCT order_id, order_date FROM si) o ON o.order_id = r.original_order_id "
         f"WHERE o.order_date BETWEEN {lit(per.start)} AND {lit(per.end)} AND r.return_date <= {lit(_asof(p))}{fltr}")
    return (f"SELECT {cols}SUM(sold) AS packs_sold, SUM(back) AS packs_returned, SUM(back) / NULLIF(SUM(sold), 0) AS return_rate\nFROM (\n{a}\nUNION ALL\n{b}\n) t"
            + (f"\nGROUP BY {g}" if g else ""))


def b_target(p):
    per = _per(p)
    d = [x for x in p.dims if x != "category"]
    cat = "category" in p.dims
    base = ["territory_code"] + (["category"] if cat else [])
    flt_s = where(p.filters, GEO + ["category"])
    flt_t = where({("product_category" if k == "category" else k): v for k, v in p.filters.items()}, GEO + ["product_category"])
    s = (f"SELECT territory_code, region_code, sub_region, category AS cat, currency, SUM(amt_local) AS sl, SUM(amt_usd) AS su FROM si "
         f"WHERE quantity > 0 AND order_date BETWEEN {lit(per.start)} AND {lit(per.end)}{flt_s} GROUP BY ALL")
    t = (f"SELECT territory_code, region_code, sub_region, product_category AS cat, currency, SUM(target_gross_local) AS tl, SUM(target_usd) AS tu FROM tg "
         f"WHERE quarter_start BETWEEN {lit(per.start)} AND {lit(per.end)}{flt_t} GROUP BY ALL")
    dd = [x if x != "category" else "cat" for x in p.dims]
    cols = ", ".join(dd) + (", " if dd else "")
    g = ", ".join(dd)
    return (f"SELECT {cols}count(DISTINCT currency) AS n_cur, min(currency) AS currency, SUM(sl) AS sales_local, SUM(tl) AS target_local, "
            f"SUM(su) AS sales_usd, SUM(tu) AS target_usd,\n"
            f"       CASE WHEN count(DISTINCT currency) = 1 THEN SUM(sl) / NULLIF(SUM(tl), 0) ELSE SUM(su) / NULLIF(SUM(tu), 0) END AS attainment\n"
            f"FROM (SELECT coalesce(s.territory_code, t.territory_code) AS territory_code, coalesce(s.region_code, t.region_code) AS region_code, "
            f"coalesce(s.sub_region, t.sub_region) AS sub_region, coalesce(s.cat, t.cat) AS cat, coalesce(s.currency, t.currency) AS currency, "
            f"coalesce(sl, 0) sl, coalesce(su, 0) su, coalesce(tl, 0) tl, coalesce(tu, 0) tu\n"
            f"      FROM ({s}) s FULL OUTER JOIN ({t}) t ON s.territory_code = t.territory_code AND s.cat = t.cat) x"
            + (f"\nGROUP BY {g}" if g else ""))


def _snapshot(p):
    return (f"(SELECT max(snapshot_date) FROM ag WHERE snapshot_date <= {lit(_asof(p))})")


def _ar(p, expr, alias):
    dims = p.dims
    sel, grp = dimsel(dims)
    sel += [f"max(snapshot_date) AS snapshot_date", f"SUM({expr}) AS {alias}"]
    extra = ""
    if "distributor_id" in dims or p.extra.get("buckets"):
        sel += ["SUM(overdue_1_30_usd) AS b_1_30", "SUM(overdue_31_60_usd) AS b_31_60", "SUM(overdue_61_90_usd) AS b_61_90", "SUM(overdue_90_plus_usd) AS b_90_plus",
                "SUM(disputed_usd) AS disputed_usd", "SUM(outstanding_usd) AS outstanding_usd"]
    return _q(sel, "ag", f" AND snapshot_date = {_snapshot(p)}" + where(p.filters, GEO), grp)


OD = "overdue_1_30_usd + overdue_31_60_usd + overdue_61_90_usd + overdue_90_plus_usd"


def b_overdue(p): return _ar(p, OD, "overdue_usd")
def b_od90(p): return _ar(p, "overdue_90_plus_usd", "overdue_90_plus_usd")
def b_disputed(p): return _ar(p, "disputed_usd", "disputed_usd")
def b_outstanding(p): return _ar(p, "outstanding_usd", "outstanding_usd")


def b_pending(p):
    asof = _asof(p)
    sel, grp = dimsel(p.dims)
    pend = f"(status = 'Accrued' OR (status = 'Issued' AND issue_date > {lit(asof)})) AND accrual_date <= {lit(asof)}"
    sel += ["count(*) AS credits", "SUM(amt_usd) AS pending_usd", "SUM(amt_local) AS pending_local", "min(currency) AS currency",
            f"count(*) FILTER (WHERE date_diff('day', accrual_date, {lit(asof)}) > 30) AS over_30_count",
            f"SUM(amt_usd) FILTER (WHERE date_diff('day', accrual_date, {lit(asof)}) > 30) AS over_30_usd",
            f"max(date_diff('day', accrual_date, {lit(asof)})) AS oldest_days",
            f"median(date_diff('day', accrual_date, {lit(asof)})) AS median_age_days"]
    return _q(sel, "cr", f" AND {pend}" + where(p.filters, GEO + ["scheme_type"]), grp)


def b_lag(p):
    asof = _asof(p)
    sel, grp = dimsel(p.dims)
    lag = "date_diff('day', accrual_date, issue_date)"
    per = p.period
    pw = f" AND accrual_date BETWEEN {lit(per.start)} AND {lit(per.end)}" if per else ""
    sel += ["count(*) AS issued_credits", f"median({lag}) AS median_days", f"avg({lag}) AS mean_days", f"quantile_cont({lag}, 0.9) AS p90_days",
            f"avg(({lag} <= 30)::int) AS share_within_30"]
    return _q(sel, "cr", f" AND status = 'Issued' AND issue_date <= {lit(asof)}{pw}" + where(p.filters, GEO), grp)


def b_lastorder(p):
    sel, grp = dimsel(["distributor_id"] + [d for d in p.dims if d != "distributor_id"])
    sel += ["max(order_date) AS last_order_date", "max(territory_code) AS territory_code"] if "territory_code" not in p.dims else ["max(order_date) AS last_order_date"]
    return _q(sel, "si", f" AND quantity > 0 AND order_date <= {lit(_asof(p))}" + where(p.filters, GEO + ["category"]), grp, "last_order_date")


def _tcase(p, col="region_code"):
    cap = p.as_of
    parts = [f"WHEN '{r}' THEN {lit(min(data_end(r), cap) if cap else data_end(r))}" for r in ALL_REGIONS]
    return f"CASE {col} " + " ".join(parts) + " END"


def b_stopped(p):
    win = int(p.extra.get("window_days", 90))
    flt = where(p.filters, GEO)
    return (f"WITH l AS (SELECT distributor_id, min(distributor_name) AS distributor_name, min(territory_code) AS territory_code, min(region_code) AS region_code,\n"
            f"       {_tcase(p, 'min(region_code)')} AS t_end, max(order_date) AS last_order_date FROM si WHERE quantity > 0 AND order_date <= {lit(_asof(p))}{flt} GROUP BY distributor_id),\n"
            f"py AS (SELECT l.distributor_id, SUM(s.quantity) AS prior_year_packs FROM l JOIN si s ON s.distributor_id = l.distributor_id AND s.quantity > 0\n"
            f"       AND s.order_date > l.t_end - INTERVAL 365 DAY AND s.order_date <= l.t_end - INTERVAL 365 DAY + INTERVAL {win} DAY GROUP BY 1)\n"
            f"SELECT l.distributor_id, distributor_name, territory_code, region_code, last_order_date, t_end AS data_end,\n"
            f"       date_diff('day', last_order_date, t_end) AS days_since_order, coalesce(prior_year_packs, 0) AS prior_year_window_packs\n"
            f"FROM l LEFT JOIN py USING (distributor_id)\n"
            f"WHERE date_diff('day', last_order_date, t_end) >= {win} AND coalesce(prior_year_packs, 0) > 0\n"
            f"ORDER BY days_since_order DESC")


def b_gap(p):
    """Index = (sell-in packs now / a year earlier) / (scanned packs now / a year earlier), window days ending at T."""
    win = int(p.extra.get("window_days", 120))
    grain = (p.dims or ["distributor_id"])[0]
    T = lit(_asof(p)) if p.extra.get("fixed_t") else _tcase(p)
    flt = where(p.filters, GEO)
    gsel = "distributor_id, min(distributor_name) AS distributor_name, min(territory_code) AS territory_code, min(region_code) AS region_code" if grain == "distributor_id" else grain
    gcol = grain
    return (f"WITH si_w AS (SELECT {gcol}, {T} AS t_end, order_date AS d, quantity AS q, distributor_name, territory_code, region_code FROM si WHERE quantity > 0{flt}),\n"
            f"sc_w AS (SELECT {gcol}, {T} AS t_end, week_start AS d, packs_scanned AS q FROM sc WHERE true{flt}),\n"
            f"a AS (SELECT {gcol}, SUM(q) FILTER (WHERE d > t_end - INTERVAL {win} DAY AND d <= t_end) AS si_now, SUM(q) FILTER (WHERE d > t_end - INTERVAL {win + 365} DAY AND d <= t_end - INTERVAL 365 DAY) AS si_prev FROM si_w GROUP BY {gcol}),\n"
            f"b AS (SELECT {gcol}, SUM(q) FILTER (WHERE d > t_end - INTERVAL {win} DAY AND d <= t_end) AS sc_now, SUM(q) FILTER (WHERE d > t_end - INTERVAL {win + 365} DAY AND d <= t_end - INTERVAL 365 DAY) AS sc_prev FROM sc_w GROUP BY {gcol}),\n"
            f"m AS (SELECT {gsel} FROM si_w GROUP BY {gcol})\n"
            f"SELECT m.*, coalesce(si_now, 0) AS sellin_now, coalesce(si_prev, 0) AS sellin_prev, coalesce(sc_now, 0) AS scans_now, coalesce(sc_prev, 0) AS scans_prev,\n"
            f"       (si_now / NULLIF(si_prev, 0)) AS sellin_ratio, (sc_now / NULLIF(sc_prev, 0)) AS scans_ratio,\n"
            f"       (si_now / NULLIF(si_prev, 0)) / NULLIF(sc_now / NULLIF(sc_prev, 0), 0) AS gap_index,\n"
            f"       coalesce(sc_now, 0) / NULLIF(coalesce(si_now, 0), 0) AS sell_through_now, coalesce(sc_prev, 0) / NULLIF(coalesce(si_prev, 0), 0) AS sell_through_prev\n"
            f"FROM m LEFT JOIN a USING ({gcol}) LEFT JOIN b USING ({gcol})\nORDER BY gap_index DESC NULLS LAST")


def b_rain(p):
    per = _per(p)
    sel, grp = dimsel(p.dims, "week_start")
    sel += ["SUM(rainfall_mm) AS rainfall_mm", "SUM(normal_rainfall_mm) AS normal_mm", "SUM(rainfall_mm) / NULLIF(SUM(normal_rainfall_mm), 0) AS pct_of_normal"]
    return _q(sel, "wx", f" AND week_start BETWEEN {lit(per.start)} AND {lit(per.end)}" + where(p.filters, ["region_code", "sub_region", "territory_code"]), grp)


def b_bridge(p):
    per = _per(p)
    flt = where(p.filters, GEO)
    P = f"BETWEEN {lit(per.start)} AND {lit(per.end)}"
    return (f"SELECT\n"
            f"  (SELECT SUM(amt_usd) FROM si WHERE quantity > 0 AND order_date {P}{flt}) AS s1_salesops_usd_display,\n"
            f"  (SELECT SUM(amt_usd) FROM si WHERE quantity > 0 AND invoice_date {P}{flt}) AS s2_invoice_date_basis,\n"
            f"  (SELECT SUM(amt_usd) FROM si WHERE invoice_date {P}{flt}) AS s3_gross_all_lines,\n"
            f"  coalesce((SELECT SUM(credit_usd) FROM ret WHERE return_date {P}{flt}), 0) AS returns_usd,\n"
            f"  coalesce((SELECT SUM(amt_usd) FROM cr WHERE status <> 'Cancelled' AND accrual_date {P}{flt}), 0) AS credits_usd,\n"
            f"  (SELECT SUM(amt_local) FROM si WHERE quantity > 0 AND order_date {P}{flt}) AS salesops_local_mixed_check,\n"
            f"  (SELECT string_agg(DISTINCT currency, '+') FROM si WHERE quantity > 0 AND order_date {P}{flt}) AS currencies")


def b_dealers_not_scanning(p):
    win = int(p.extra.get("window_days", 90))
    T = _tcase(p, "min(region_code)")
    flt = where(p.filters, GEO)
    return (f"SELECT dealer_id, min(dealer_name) AS dealer_name, min(distributor_id) AS distributor_id, min(territory_code) AS territory_code, max(week_start) AS last_scan,\n"
            f"       {T} AS data_end, SUM(packs_scanned) AS total_packs\nFROM sc WHERE true{flt}\nGROUP BY dealer_id\n"
            f"HAVING max(week_start) <= {T} - INTERVAL {win} DAY\nORDER BY total_packs DESC")


# --------------------------------------------------------------------------- registry
R = {}


def reg(m):
    R[m.id] = m


reg(Metric("gross_sales_salesops", "Sales (gross sell-in), Sales Ops", "Sales Operations",
           "Gross sell-in invoiced to distributors after on-invoice discount. Returns and credits are not deducted; negative lines are excluded.",
           ["sell_in"], "order_date", "Local billing currency. Never summed across currencies; cross-currency totals are converted to USD for display only.",
           GEO + ["category", "month", "currency"],
           ["Used for targets and the incentive plan. Rewards loading because returns do not reduce it."], b_gross_salesops, alt="gross_sales_usd_finance", needs_amounts=True, source_ids="M01"))
reg(Metric("gross_sales_usd_finance", "Gross invoiced (USD), Finance basis", "Finance",
           "All invoice lines, including negative lines, converted to USD at the monthly average rate of the invoice month.",
           ["sell_in"], "invoice_date", "USD at the invoice-month average rate (USD rate = 1).", GEO + ["category", "month"],
           ["Differs from the Sales Ops number by currency conversion, date basis and negative lines."], b_gross_finance, alt="gross_sales_salesops", needs_amounts=True, source_ids="M02 (gross part)"))
reg(Metric("packs_sold", "Packs sold in", "Sales Operations", "Packs invoiced to distributors (positive lines).", ["sell_in"], "order_date", "Quantity, no currency.",
           GEO + ["category", "month"], ["Quantity only; safe for roles without amount access."], b_packs))
reg(Metric("net_sales_finance", "Net sales, Finance", "Finance",
           "All invoice lines (negatives included) minus returns by return date minus non-cancelled scheme credits by accrual date.",
           ["sell_in", "returns", "schemes_credits"], "invoice_date; returns: return_date; credits: accrual_date",
           "USD at the monthly average rate of each transaction's month.", GEO, ["Reported revenue basis (monthly close, board pack)."], b_net,
           alt="gross_sales_salesops", needs_amounts=True, source_ids="M02"))
reg(Metric("return_rate_finance", "Return rate, Finance", "Finance", "Returns credited in the period divided by gross invoiced in the same period.",
           ["sell_in", "returns"], "return_date (gross: invoice_date)", "USD at monthly average rates.", GEO + ["category"],
           ["Mixes periods: returns of earlier seasons land in the period they are credited."], b_rr_fin, alt="return_rate_salesops", needs_amounts=True, source_ids="M06"))
reg(Metric("return_rate_salesops", "Return rate, Sales Ops", "Sales Operations",
           "Packs returned from a season's orders divided by packs sold in that season. Orphan returns (original order before coverage) are not matched.",
           ["sell_in", "returns"], "order date of the original order (season)", "Quantity based.", GEO + ["category"],
           ["124 returns point to orders before July 2024 and are excluded from the numerator here; they remain valid in Finance."], b_rr_ops, alt="return_rate_finance", source_ids="M05"))
reg(Metric("target_achievement", "Target achievement", "Sales Operations", "Gross sales (Sales Ops) divided by target for the same territory and period.",
           ["sell_in", "targets"], "order_date", "Local currency; multi-currency groups use USD for both sides (converted for display).", ["region_code", "sub_region", "territory_code", "category"],
           ["Targets are gross. The incentive pays 90% to 130% on this ratio, which rewards loading."], b_target, needs_amounts=True, source_ids="M04"))
reg(Metric("overdue_total", "Overdue receivables", "Finance", "Outstanding invoice value past due (1-30, 31-60, 61-90, 90+ days).", ["receivables"],
           "snapshot_date (month end)", "USD at the snapshot-month average rate.", GEO, ["Latest snapshot is 31 Aug 2026; September runs after close."], b_overdue, distributor_grain=True, needs_amounts=True, source_ids="M08"))
reg(Metric("overdue_90_plus", "Overdue 90+ days (critical)", "Finance", "Outstanding value more than 90 days past due.", ["receivables"], "snapshot_date", "USD at snapshot-month average rate.",
           GEO, ["Latest snapshot is 31 Aug 2026."], b_od90, needs_amounts=True, source_ids="M08"))
reg(Metric("disputed_amount", "Disputed overdue", "Finance", "Overdue amount flagged as disputed against a pending credit.", ["receivables"], "snapshot_date", "USD at snapshot-month average rate.",
           GEO, ["Disputed flags are set by hand and lag the credit backlog."], b_disputed, needs_amounts=True, source_ids="M08"))
reg(Metric("receivables_outstanding", "Total outstanding receivables", "Finance", "All open invoices at the snapshot.", ["receivables"], "snapshot_date", "USD at snapshot-month average rate.",
           GEO, [], b_outstanding, needs_amounts=True, source_ids="M08"))
reg(Metric("pending_credits", "Pending scheme credits", "Finance",
           "Scheme credits accrued and not yet issued as of the date (Issued after the as-of date counts as pending). Policy: issue within 30 days of accrual.",
           ["schemes_credits"], "accrual_date", "USD at the accrual-month average rate; local value kept.", GEO + ["scheme_type"],
           ["Cancelled credits are excluded."], b_pending, needs_amounts=True))
reg(Metric("credit_lag_days", "Credit-note lag", "Finance", "Days from accrual to issue for credits already issued (median, mean, p90, share within the 30-day policy).",
           ["schemes_credits"], "accrual_date to issue_date", "n/a", GEO, ["Pending credits have no lag yet; see pending_credits."], b_lag))
reg(Metric("last_order_date", "Last order date", "Sales Operations", "Latest positive order per distributor.", ["sell_in"], "order_date", "n/a", GEO,
           ["A gap is only meaningful against the distributor's own prior-year cadence; see stopped_buying."], b_lastorder, distributor_grain=True))
reg(Metric("stopped_buying", "Stopped buying (self-relative)", "Sales Operations",
           "Distributors with no order for 90+ days up to their region's data end, that did order in the same 90-day window one year earlier.",
           ["sell_in"], "order_date", "Quantity based.", ["distributor_id"], ["Compares a distributor with itself, so seasonal buyers are not flagged for a normal off-season. Brazil is measured to 21 Sep."],
           b_stopped, distributor_grain=True))
reg(Metric("channel_stock_gap_index", "Channel stock gap index (screening signal)", "Analytics (this prototype)",
           "(Sell-in packs over the last 120 days / same window a year earlier) / (scanned packs, same ratio). Above 1.5 means stock is going in faster than it is scanned out.",
           ["sell_in", "dealer_scans"], "order_date and scan week", "Quantity based.", ["distributor_id", "territory_code", "sub_region", "region_code"],
           ["Screening signal, not a prediction. Validated on one event (Brazil, Oct 2025), threshold chosen after seeing the data. Scan enrolment differs by region, so only self-vs-self ratios are used."],
           b_gap, distributor_grain=False))
reg(Metric("sell_through_self", "Sell-through, self vs own prior year", "Loyalty Program", "Packs scanned by enrolled dealers divided by packs sold in, for the same window, compared with the same window a year earlier.",
           ["sell_in", "dealer_scans"], "scan week vs order date", "Quantity based.", ["distributor_id", "territory_code", "sub_region", "region_code"],
           ["Enrolment is NA 78%, BR 65%, EU 62%, IN 27%: never compare raw sell-through across distributors or regions."], b_gap, source_ids="M07"))
reg(Metric("dealers_not_scanning", "Enrolled dealers not scanning", "Loyalty Program", "Enrolled dealers whose latest scan is 90+ days before their region's data end.",
           ["dealer_scans"], "scan week", "Quantity based.", ["distributor_id", "territory_code"], ["Only enrolled dealers scan (India 27% enrolled), so absence of scans is not absence of sales."], b_dealers_not_scanning, distributor_grain=False))
reg(Metric("rainfall_pct_of_normal", "Rainfall vs normal (descriptive)", "Data and BI", "Rainfall divided by the 20-year average for the same weeks.", ["weather"], "week_start", "n/a",
           ["region_code", "sub_region", "territory_code", "month"], ["Descriptive association only. Two seasons of data; never presented as a cause."], b_rain))
reg(Metric("reconciliation_bridge", "Sales Ops to Finance bridge", "Sales Ops and Finance",
           "Walks Sales Ops gross to Finance net: USD conversion, date basis, negative lines, returns, credits.", ["sell_in", "returns", "schemes_credits"],
           "both, shown per step", "USD for display", ["region_code", "sub_region", "territory_code"], ["Both definitions are right for their purpose; the bridge makes the gap visible."], b_bridge, needs_amounts=True))
reg(Metric("old_bot_sum_amount", "Sum of the amount column (DO NOT USE)", "Old sales bot (BI config)", "SUM(invoice_amount_local) with no conversion, de-duplication or territory mapping.",
           ["sell_in"], "order_date", "None. Currencies summed as stored.", [], ["Registry entry for the baseline only. Mixed-currency sums are about 13x the real USD figure."], None, do_not_use=True, source_ids="M03"))


def get(metric_id):
    return R[metric_id]


# --------------------------------------------------------------------------- execution
def check_access(policy, m: Metric, params: Params):
    if not policy.business_questions_allowed:
        raise Refusal("BI Analyst access is for maintenance, not business questions.", "permission_matrix: BI Analyst is service access for maintenance.",
                      "Ask a Sales Operations or Finance colleague, or raise a ticket to the data team.")
    for d in m.domains:
        if not policy.can(d):
            names = {"sell_in": "sell-in", "returns": "returns", "targets": "targets", "dealer_scans": "dealer scans", "receivables": "receivables", "schemes_credits": "scheme credits", "weather": "weather"}
            if len(m.domains) > 1:
                reason = f"{m.name} needs {', '.join(m.domains[:-1])} and {m.domains[-1]}. {policy.role} has no access to {names[d]}."
            else:
                reason = f"{policy.role} has no access to {names[d]}."
            raise Refusal(reason, f"permission_matrix: {policy.role} / {d} = None.", _nearest(policy))
    if m.needs_amounts:
        for d in m.domains:
            if policy.domains[d].quantities_only:
                raise Refusal(f"{policy.role} sees sell-in quantities only, not amounts or prices, so {m.name} is not available.",
                              f"permission_matrix: {policy.role} / {d}: quantities only.", "Packs sold in your scope is available.")
    if policy.aggregate_only and (m.distributor_grain or "distributor_id" in params.dims):
        raise Refusal("The Chief Digital Officer role sees aggregates only: no distributor-level data.", "permission_matrix: Chief Digital Officer, aggregates only.",
                      "Region and sub-region totals are available.")
    for d in params.dims:
        if d not in m.dims_allowed and m.dims_allowed:
            raise Refusal(f"{m.name} cannot be split by {d}.")


def _nearest(policy):
    return f"You can see {policy.scope_label()}." if policy.scope_label() != "No sell-in access" else ""


def touched_regions(policy, params: Params):
    f = params.filters
    c = get_con().cursor()
    if f.get("region_code"):
        return [f["region_code"]]
    if f.get("sub_region"):
        r = c.execute("select region_code from territories where sub_region=? limit 1", [f["sub_region"]]).fetchone()
        return [r[0]] if r else ALL_REGIONS
    if f.get("territory_code"):
        r = c.execute("select region_code from territories where territory_code=?", [f["territory_code"]]).fetchone()
        return [r[0]] if r else ALL_REGIONS
    if f.get("distributor_id"):
        r = c.execute("select region_code from dim_dist where distributor_id=?", [f["distributor_id"]]).fetchone()
        return [r[0]] if r else ALL_REGIONS
    if policy.region and policy.domains["sell_in"].scope in ("Own region", "Own sub-region", "Own territory"):
        return [policy.region]
    return ALL_REGIONS


def run_metric(policy, session, params: Params) -> Result:
    m = get(params.metric)
    if m.do_not_use or m.build is None:
        raise Refusal("This metric definition is retired and cannot be run.")
    check_access(policy, m, params)
    sql = m.build(params)
    qid = "Q" + uuid.uuid4().hex[:8]
    try:
        cur = session.execute(sql)
    except Exception as e:  # failed query is distinct from empty and stale
        raise QueryFailed(str(e), sql, qid)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return Result(m, params, rows, cols, sql, qid, policy.scope_label(), params.as_of or TODAY, regions=touched_regions(policy, params))


class QueryFailed(Exception):
    def __init__(self, msg, sql, qid):
        super().__init__(msg)
        self.sql, self.qid = sql, qid
