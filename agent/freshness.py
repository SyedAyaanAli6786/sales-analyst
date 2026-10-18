"""Freshness gate. Reads table_load_log (via the freshness view) before every answer."""

from agent.fmt import d
from metrics.periods import TODAY
from warehouse.db import get_con

DOMAIN_TABLE = {
    "sell_in": "sell_in_orders",
    "returns": "returns",
    "schemes_credits": "schemes_and_credits",
    "dealer_scans": "dealer_scans",
    "receivables": "receivables_aging",
    "weather": "weather_weekly",
}
BR_BANNER = "Brazil data ends 21 Sep 2026 (loads failing since 11 Aug). Figures for September are incomplete."


def _br_receivables_identical():
    c = get_con().cursor()
    r = c.execute("""select count(*) filter (where a.total_outstanding_local = j.total_outstanding_local and a.overdue_90_plus_local = j.overdue_90_plus_local), count(*)
        from receivables_aging a join receivables_aging j on j.distributor_id = a.distributor_id and j.snapshot_date = DATE '2026-07-31'
        join distributors d on d.distributor_id = a.distributor_id join territories t on t.territory_code = d.territory_code
        where a.snapshot_date = DATE '2026-08-31' and t.region_code = 'BR'""").fetchone()
    return r


def check(regions, domains, period_end=None):
    c = get_con().cursor()
    out, warnings = [], []
    tables = sorted({DOMAIN_TABLE[x] for x in domains if x in DOMAIN_TABLE})
    for t in tables:
        regs = ["GLOBAL"] if t == "weather_weekly" else regions
        for rg in regs:
            row = c.execute(
                "select last_ok_date, last_status, bad_share_30d, stale, first_bad_at from freshness where table_name=? and region=?",
                [t, rg],
            ).fetchone()
            if not row:
                continue
            ok, status, share, stale, first_bad = row
            note = ""
            if t == "receivables_aging":
                stale = rg == "BR"
                ok_txt = "Snapshot 31 Aug 2026 (September runs after close)"
                if rg == "BR":
                    same, tot = _br_receivables_identical()
                    note = (
                        f"Provenance doubt: the load log says the last successful Brazil receivables load reached {d(ok)}, yet the table holds a 31 Aug snapshot; "
                        f"{same} of {tot} Brazil distributors are identical to July."
                    )
                    warnings.append(note)
                out.append({"region": rg, "table": t, "data_end": "2026-08-31", "stale": stale, "text": ok_txt, "note": note})
                continue
            if stale and rg == "BR":
                msg = "Brazil loads failing since 11 Aug (schema mismatch or upstream extract not ready)."
            elif stale:
                msg = f"Last successful load reached {d(ok)}."
            else:
                msg = ""
            out.append(
                {
                    "region": rg,
                    "table": t,
                    "data_end": str(ok),
                    "stale": bool(stale),
                    "text": msg,
                    "note": note,
                    "bad_share_30d": share,
                }
            )
    if period_end is not None:
        # a closed period that ends before the last good load is not affected by the failing loads
        for x in out:
            if x["table"] != "receivables_aging" and x["stale"] and str(period_end) <= x["data_end"]:
                x["stale"] = False
                x["text"] = "Period is covered by data loaded before the failures."
    if "BR" in regions and any(x["region"] == "BR" and x["table"] != "receivables_aging" and x["stale"] for x in out):
        warnings.insert(0, BR_BANNER)
    other = [x for x in out if x["stale"] and x["region"] not in ("BR",) and x["table"] != "receivables_aging"]
    for x in other:
        warnings.append(f"{x['region']} {x['table']}: {x['text']}")
    return {"items": out, "warnings": warnings, "as_of": str(TODAY)}


def health():
    c = get_con().cursor()
    f = c.execute(
        "select table_name, region, last_ok_date, last_status, bad_loads, loads, bad_share_30d, stale, first_bad_at from freshness order by 1,2"
    ).fetchall()
    cols = ["table", "region", "last_ok_date", "last_status", "bad_loads", "loads", "bad_share", "stale", "first_bad_at"]
    fresh = [dict(zip(cols, r)) for r in f]
    for r in fresh:
        for k in ("last_ok_date", "first_bad_at"):
            r[k] = str(r[k]) if r[k] is not None else None
    fails = c.execute(
        """select region, status, count(*) n from table_load_log where status <> 'Success' group by 1,2 order by 3 desc"""
    ).fetchall()
    br_share = c.execute(
        """select round(100.0 * count(*) filter (where status <> 'Success') / count(*), 1) from table_load_log where region = 'BR' and load_started_at >= TIMESTAMP '2026-08-11'"""
    ).fetchone()[0]
    other = c.execute(
        "select count(*) from table_load_log where region not in ('BR','GLOBAL') and status <> 'Success'"
    ).fetchone()[0]
    recent = c.execute(
        """select load_id, table_name, region, load_started_at::VARCHAR, status, max_business_date::VARCHAR from table_load_log where status <> 'Success' order by load_started_at desc limit 25"""
    ).fetchall()
    first = c.execute(
        "select min(load_started_at)::VARCHAR from table_load_log where region='BR' and status <> 'Success'"
    ).fetchone()[0]
    return {
        "freshness": fresh,
        "failures_by_region": [{"region": a, "status": b, "n": n} for a, b, n in fails],
        "brazil_failed_or_skipped_share_since_11_aug_pct": br_share,
        "non_brazil_failed_loads": other,
        "first_brazil_failure": first,
        "recent_failures": [
            dict(zip(["load_id", "table", "region", "started", "status", "max_business_date"], r)) for r in recent
        ],
        "banner": BR_BANNER,
    }
