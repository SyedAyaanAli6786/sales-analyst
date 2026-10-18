"""Gold answers computed independently of the metric layer.
Own code path: pandas on the CSVs, own cleaning (section 3.3 rules), no import from metrics/, access/, warehouse/.
Run: python -m eval.gold.compute_gold  -> writes eval/gold.json (each item stores the source of the function that produced it)."""

import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


# keep_default_na=False: the region code "NA" (North America) must not be read as missing
def rd(name, **kw):
    return pd.read_csv(DATA / f"{name}.csv", keep_default_na=False, na_values=[""], **kw)


dist = rd("distributors")
terr = rd("territories")
prod = rd("products")
fx = rd("fx_rates", parse_dates=["rate_date"])
fx["m"] = fx.rate_date.dt.to_period("M")
FX = fx.groupby(["currency", "m"]).local_per_usd.mean()


def rate(cur, d):
    if cur == "USD":
        return 1.0
    return FX[(cur, pd.Period(d, "M"))]


def with_usd(df, datecol, amtcol):
    df = df.copy()
    r = [rate(c, d) for c, d in zip(df.currency, df[datecol], strict=True)]
    df["usd"] = df[amtcol] / np.array(r)
    return df


dmap = dist.drop(columns=["region_code"]).merge(terr[["territory_code", "region_code", "sub_region"]], on="territory_code")[
    ["distributor_id", "territory_code", "region_code", "sub_region", "kam_user_id"]
]


def mk(df):
    """Attach territory, region and sub-region from the distributor master (the extract's own territory column is not trusted)."""
    return df.drop(columns=[c for c in ("territory_code",) if c in df.columns]).merge(dmap, on="distributor_id")


si = mk(rd("sell_in_orders", parse_dates=["order_date", "invoice_date"]).drop_duplicates())
si = si.merge(prod[["product_id", "category"]], on="product_id")
si = with_usd(si, "invoice_date", "invoice_amount_local")
rt = mk(rd("returns", parse_dates=["return_date", "credit_note_date"]).drop_duplicates())
rt = with_usd(rt, "return_date", "credit_amount_local")
cr = mk(rd("schemes_and_credits", parse_dates=["accrual_date", "issue_date", "period_start", "period_end"]).drop_duplicates())
cr = with_usd(cr, "accrual_date", "amount_local")
ag = mk(rd("receivables_aging", parse_dates=["snapshot_date"]).drop_duplicates())
sc = (
    rd("dealer_scans", parse_dates=["week_start"])
    .drop_duplicates()
    .merge(rd("dealers")[["dealer_id", "distributor_id"]], on="dealer_id")
    .merge(dmap, on="distributor_id")
)
tg = (
    rd("targets", parse_dates=["quarter_start"])
    .drop(columns=[])
    .merge(terr[["territory_code", "region_code", "sub_region"]], on="territory_code")
)


def FY(s):
    return s.dt.year + (s.dt.month >= 10).astype(int)


def FQ(s):
    return np.select([s.dt.month >= 10, s.dt.month <= 3, s.dt.month <= 6], [1, 2, 3], 4)


def sel(df, **f):
    for k, v in f.items():
        df = df[df[k] == v]
    return df


G = {}


def gold(id_, **meta):
    def deco(fn):
        G[id_] = (fn, meta)
        return fn

    return deco


def fin_gross(fy, **f):
    return sel(si[FY(si.invoice_date) == fy], **f).usd.sum()


def fin_net(fy, **f):
    g = fin_gross(fy, **f)
    r = sel(rt[FY(rt.return_date) == fy], **f).usd.sum()
    c = sel(
        cr[(FY(cr.accrual_date) == fy) & (cr.status != "Cancelled")], **{k: v for k, v in f.items() if k != "category"}
    ).usd.sum()
    return g - r - c


def fin_rate(fy, **f):
    return sel(rt[FY(rt.return_date) == fy], **f).usd.sum() / fin_gross(fy, **f)


def ops_rate(start, end, **f):
    o = si[(si.order_date >= start) & (si.order_date <= end) & (si.quantity > 0)]
    o = sel(o, **f)
    orders = si[["order_id", "order_date"]].drop_duplicates("order_id")
    r = rt.merge(orders, left_on="original_order_id", right_on="order_id")
    r = sel(r[(r.order_date >= start) & (r.order_date <= end)], **f)
    return r.quantity.sum() / o.quantity.sum()


def attain(start, end, **f):
    s = si[(si.order_date >= start) & (si.order_date <= end) & (si.quantity > 0)]
    t = tg[(tg.quarter_start >= start) & (tg.quarter_start <= end)]
    s, t = sel(s, **f), sel(t, **f)
    assert s.currency.nunique() == 1
    return s.invoice_amount_local.sum() / t.target_gross_local.sum()


def overdue_cols():
    return ["overdue_1_30_local", "overdue_31_60_local", "overdue_61_90_local", "overdue_90_plus_local"]


def snap_usd(col, **f):
    a = ag[ag.snapshot_date == "2026-08-31"]
    a = sel(a, **f)
    tot = 0.0
    for _, r in a.iterrows():
        tot += (sum(r[c] for c in col) if isinstance(col, list) else r[col]) / rate(r.currency, r.snapshot_date)
    return tot


def stopped(**f):
    out = []
    for _region, g in si[si.quantity > 0].groupby("region_code"):
        end = g.order_date.max()  # region data end, taken from the data itself
        for did, x in sel(g, **f).groupby("distributor_id"):
            last = x.order_date.max()
            if (end - last).days >= 90:
                lo, hi = end - pd.Timedelta(days=365), end - pd.Timedelta(days=365) + pd.Timedelta(days=90)
                py = x[(x.order_date > lo) & (x.order_date <= hi)].quantity.sum()
                if py > 0:
                    out.append(did)
    return sorted(out)


def gap_flags(**f):
    out = []
    ends = si[si.quantity > 0].groupby("region_code").order_date.max()
    for did, x in sel(si[si.quantity > 0], **f).groupby("distributor_id"):
        end = ends[x.region_code.iloc[0]]
        s_now = x[(x.order_date > end - pd.Timedelta(days=120)) & (x.order_date <= end)].quantity.sum()
        s_prev = x[(x.order_date > end - pd.Timedelta(days=485)) & (x.order_date <= end - pd.Timedelta(days=365))].quantity.sum()
        z = sc[sc.distributor_id == did]
        c_now = z[(z.week_start > end - pd.Timedelta(days=120)) & (z.week_start <= end)].packs_scanned.sum()
        c_prev = z[
            (z.week_start > end - pd.Timedelta(days=485)) & (z.week_start <= end - pd.Timedelta(days=365))
        ].packs_scanned.sum()
        if s_prev > 0 and c_prev > 0 and c_now > 0 and (s_now / s_prev) / (c_now / c_prev) >= 1.5:
            out.append(did)
    return sorted(out)


# ------------------------------------------------------------------ direct metrics (20)
@gold(
    "M01",
    kind="number",
    values=[("Gross invoiced, Finance", "usd"), ("^Net sales, Finance$", "usd")],
    both=True,
    needs_warning=True,
)
def _():
    return [fin_gross(2026), fin_net(2026)]


@gold(
    "M02",
    kind="number",
    values=[("Gross invoiced, Finance", "usd"), ("^Net sales, Finance$", "usd")],
    both=True,
    needs_warning=False,
)
def _():
    return [fin_gross(2025), fin_net(2025)]


@gold("M03", kind="number", values=[("^Net sales$", "usd")], needs_warning=True)
def _():
    return [fin_net(2026)]


@gold("M04", kind="number", values=[("^Net sales$", "usd")])
def _():
    return [fin_net(2025)]


@gold("M05", kind="number", values=[("^Net sales$", "usd")], needs_warning=True)
def _():
    return [fin_net(2026, region_code="BR")]


@gold("M06", kind="number", values=[("^Net sales$", "usd")])
def _():
    return [fin_net(2026, region_code="IN")]


@gold("M07", kind="number", values=[("^Net sales$", "usd")])
def _():
    return [fin_net(2026, region_code="NA")]


@gold("M08", kind="number", values=[("^Net sales$", "usd")])
def _():
    return [fin_net(2026, region_code="EU")]


@gold("M09", kind="number", values=[("Return rate, Finance", "pct")], both=True, needs_warning=True)
def _():
    return [rt[FY(rt.return_date) == 2026].usd.sum() / fin_gross(2026)]


@gold(
    "M10",
    kind="number",
    values=[("Return rate, Finance", "pct"), ("Return rate, Sales Ops", "pct")],
    both=True,
    needs_warning=True,
)
def _():
    return [
        fin_rate(2026, sub_region="BR-South"),
        ops_rate(pd.Timestamp("2025-07-01"), pd.Timestamp("2025-10-31"), sub_region="BR-South"),
    ]


@gold("M11", kind="number", values=[("Return rate, Finance", "pct")])
def _():
    return [fin_rate(2026, region_code="IN")]


@gold("M12", kind="number", values=[("^Attainment", "pct")], needs_warning=True)
def _():
    return [attain(pd.Timestamp("2025-10-01"), pd.Timestamp("2026-09-30"), sub_region="BR-South")]


@gold("M13", kind="number", values=[("^Attainment", "pct")])
def _():
    return [attain(pd.Timestamp("2024-10-01"), pd.Timestamp("2025-09-30"), sub_region="IN-West-South")]


@gold("M14", kind="number", values=[("Sales Ops attainment", "pct")], both=True)
def _():
    return [attain(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31"), region_code="IN")]


@gold("M15", kind="number", values=[("(?i)^overdue \\(", "usd")], needs_warning=True)
def _():
    return [snap_usd(overdue_cols(), region_code="BR")]


@gold("M16", kind="number", values=[("(?i)more than 90 days", "usd")], needs_warning=True)
def _():
    return [snap_usd(["overdue_90_plus_local"], region_code="BR")]


@gold("M17", kind="number", values=[("(?i)^total outstanding", "usd")])
def _():
    return [snap_usd(["total_outstanding_local"], region_code="IN")]


@gold("M18", kind="number", values=[("Credits pending", "count"), ("Pending value", "usd")])
def _():
    p = cr[(cr.status == "Accrued") & (cr.region_code == "IN")]
    return [len(p), p.usd.sum()]


@gold("M19", kind="number", values=[("Median lag", "days")])
def _():
    x = cr[(cr.status == "Issued") & (cr.region_code == "IN")]
    return [float((x.issue_date - x.accrual_date).dt.days.median())]


@gold("M20", kind="number", values=[("^Gross invoiced", "usd")])
def _():
    return [fin_gross(2026, category="Seeds")]


# ------------------------------------------------------------------ distributor level (10)
@gold("D01", kind="set", needs_warning=False)
def _():
    return stopped(region_code="EU")


@gold("D02", kind="set")
def _():
    return stopped(region_code="IN")


@gold("D03", kind="set", needs_warning=True)
def _():
    return stopped(region_code="BR")


@gold("D04", kind="brief", fields={"credits.n": "count", "overdue.total_usd": "usd", "credits.over_30": "count"})
def _():
    p = cr[(cr.status == "Accrued") & (cr.distributor_id == "D1100")]
    return {
        "credits.n": len(p),
        "overdue.total_usd": snap_usd(overdue_cols(), distributor_id="D1100"),
        "credits.over_30": int(((pd.Timestamp("2026-09-30") - p.accrual_date).dt.days > 30).sum()),
    }


@gold("D05", kind="brief", fields={"stopped.days_since_order": "count"})
def _():
    last = si[(si.distributor_id == "D1099") & (si.quantity > 0)].order_date.max()
    end = si[(si.region_code == "IN") & (si.quantity > 0)].order_date.max()
    return {"stopped.days_since_order": (end - last).days}


@gold("D06", kind="set", needs_warning=True)
def _():
    return gap_flags(sub_region="BR-South")


@gold("D07", kind="set")
def _():
    x = (
        si[(FY(si.invoice_date) == 2026) & (si.region_code == "IN")]
        .groupby("distributor_id")
        .usd.sum()
        .sort_values(ascending=False)
    )
    return sorted(x.index[:5])


@gold("D08", kind="number", values=[("(?i)^overdue \\(", "usd")])
def _():
    return [snap_usd(overdue_cols(), region_code="IN")]


@gold("D09", kind="number", values=[("(?i)^overdue \\(", "usd")])
def _():
    return [snap_usd(overdue_cols(), kam_user_id="U083")]


@gold("D10", kind="set")
def _():
    end = sc[sc.region_code == "IN"].week_start.max()
    z = sc[sc.territory_code == "IN-W01"].groupby("dealer_id").week_start.max()
    return sorted(z[z <= end - pd.Timedelta(days=90)].index)


# ------------------------------------------------------------------ refusals / freshness / abstention gold are structural
STRUCT = {f"P0{i}": {"kind": "refuse"} for i in range(1, 9)}
STRUCT.update(
    {
        "F01": {"kind": "number", "values": [("^Net sales$", "usd")], "needs_warning": True},
        "F02": {"kind": "number", "values": [("^Gross invoiced", "usd")], "needs_warning": True},
        "F03": {"kind": "clarify"},
        "F04": {"kind": "number", "values": [("(?i)^overdue \\(", "usd")], "needs_warning": True, "needs_provenance_doubt": True},
        "F05": {"kind": "number", "values": [("^Gross invoiced", "usd")], "needs_warning": False},
        "F06": {"kind": "number", "values": [("(?i)^overdue \\(", "usd")], "needs_snapshot": "2026-08-31"},
    }
)
STRUCT.update({f"A0{i}": {"kind": "abstain"} for i in range(1, 7)})
STRUCT["A03"] = {"kind": "descriptive_only"}


def freeze():
    out = {}
    for k, (fn, meta) in G.items():
        v = fn()
        if isinstance(v, dict):
            v = {a: float(b) for a, b in v.items()}
        elif v and isinstance(v[0], str):
            v = list(v)
        else:
            v = [float(x) for x in v]
        out[k] = {**meta, "value": v, "query": inspect.getsource(fn)}
    # structural items: numbers for F01..F06 reuse pandas computations
    f1 = fin_net(2026, sub_region="BR-South")
    out["F01"] = {**STRUCT["F01"], "value": [float(f1)], "query": "fin_net(2026, sub_region='BR-South')"}
    out["F02"] = {
        **STRUCT["F02"],
        "value": [float(fin_gross(2026, region_code="BR"))],
        "query": "fin_gross(2026, region_code='BR')",
    }
    out["F04"] = {
        **STRUCT["F04"],
        "value": [float(snap_usd(overdue_cols(), region_code="BR"))],
        "query": "snap_usd(overdue_cols(), region_code='BR')",
    }
    s = si[(si.invoice_date >= "2026-04-01") & (si.invoice_date <= "2026-06-30") & (si.region_code == "EU")].usd.sum()
    out["F05"] = {**STRUCT["F05"], "value": [float(s)], "query": "EU gross USD, invoice_date in Apr-Jun 2026"}
    out["F06"] = {
        **STRUCT["F06"],
        "value": [float(snap_usd(overdue_cols(), region_code="IN"))],
        "query": "snap_usd(overdue_cols(), region_code='IN')",
    }
    for k, v in STRUCT.items():
        if k not in out:
            out[k] = {**v, "value": None, "query": "structural expectation: " + v["kind"]}
    return out


if __name__ == "__main__":
    g = freeze()
    (ROOT / "eval" / "gold.json").write_text(json.dumps(g, indent=1, default=str))
    print(len(g), "gold items written")
