"""Freshness gate. Reads table_load_log (via the freshness view) before every answer and says what is stale and why."""

from __future__ import annotations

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
RECEIVABLES = "receivables_aging"  # snapshot table: month-end, so judged on its own, not by the load log
SNAPSHOT_END = "2026-08-31"
SNAPSHOT_TEXT = "Snapshot 31 Aug 2026 (September runs after close)"
COVERED_TEXT = "Period is covered by data loaded before the failures."


def _brazil_receivables_identical_to_july() -> tuple:
    """(Brazil distributors whose 31 Aug receivables equal 31 Jul, Brazil distributors compared)."""
    return (
        get_con()
        .cursor()
        .execute(
            """select count(*) filter (where a.total_outstanding_local = j.total_outstanding_local and a.overdue_90_plus_local = j.overdue_90_plus_local), count(*)
        from receivables_aging a join receivables_aging j on j.distributor_id = a.distributor_id and j.snapshot_date = DATE '2026-07-31'
        join distributors d on d.distributor_id = a.distributor_id join territories t on t.territory_code = d.territory_code
        where a.snapshot_date = DATE '2026-08-31' and t.region_code = 'BR'"""
        )
        .fetchone()
    )


def _receivables_item(region: str, last_ok_date) -> tuple:
    """(item, warning or None). Brazil receivables carry a provenance doubt: the log and the table disagree."""
    note = ""
    if region == "BR":
        same, total = _brazil_receivables_identical_to_july()
        note = (
            f"Provenance doubt: the load log says the last successful Brazil receivables load reached {d(last_ok_date)}, "
            f"yet the table holds a 31 Aug snapshot; {same} of {total} Brazil distributors are identical to July."
        )
    item = {
        "region": region,
        "table": RECEIVABLES,
        "data_end": SNAPSHOT_END,
        "stale": region == "BR",
        "text": SNAPSHOT_TEXT,
        "note": note,
    }
    return item, (note or None)


def _stale_message(region: str, stale: bool, last_ok_date) -> str:
    if stale and region == "BR":
        return "Brazil loads failing since 11 Aug (schema mismatch or upstream extract not ready)."
    return f"Last successful load reached {d(last_ok_date)}." if stale else ""


def _items(cursor, regions: list, domains: list) -> tuple:
    """One freshness item per (table, region) the answer reads, plus warnings raised while building them."""
    items, warnings = [], []
    for table in sorted({DOMAIN_TABLE[x] for x in domains if x in DOMAIN_TABLE}):
        for region in ["GLOBAL"] if table == "weather_weekly" else regions:
            row = cursor.execute(
                "select last_ok_date, bad_share_30d, stale from freshness where table_name=? and region=?", [table, region]
            ).fetchone()
            if not row:
                continue
            last_ok_date, bad_share, stale = row
            if table == RECEIVABLES:
                item, warning = _receivables_item(region, last_ok_date)
                items.append(item)
                warnings += [warning] if warning else []
                continue
            items.append({
                "region": region, "table": table, "data_end": str(last_ok_date), "stale": bool(stale),
                "text": _stale_message(region, stale, last_ok_date), "note": "", "bad_share_30d": bad_share,
            })  # fmt: skip
    return items, warnings


def check(regions: list, domains: list, period_end=None) -> dict:
    """Freshness of every table the answer reads, with warnings to show. `period_end` makes the gate period-aware:
    a closed period that ends before the last good load is not affected by the failing loads."""
    items, warnings = _items(get_con().cursor(), regions, domains)
    if period_end is not None:
        for x in items:
            if x["table"] != RECEIVABLES and x["stale"] and str(period_end) <= x["data_end"]:
                x["stale"], x["text"] = False, COVERED_TEXT
    stale_loads = [x for x in items if x["stale"] and x["table"] != RECEIVABLES]
    if "BR" in regions and any(x["region"] == "BR" for x in stale_loads):
        warnings.insert(0, BR_BANNER)
    warnings += [f"{x['region']} {x['table']}: {x['text']}" for x in stale_loads if x["region"] != "BR"]
    return {"items": items, "warnings": warnings, "as_of": str(TODAY)}


def _rows(cursor, sql: str, keys: list) -> list:
    return [dict(zip(keys, r, strict=True)) for r in cursor.execute(sql).fetchall()]


def health() -> dict:
    """Load-log summary for the health page: staleness per table, failures per region, and the Brazil failure window."""
    c = get_con().cursor()
    freshness_rows = _rows(
        c,
        "select table_name, region, last_ok_date, last_status, bad_loads, loads, bad_share_30d, stale, first_bad_at from freshness order by 1,2",
        ["table", "region", "last_ok_date", "last_status", "bad_loads", "loads", "bad_share", "stale", "first_bad_at"],
    )
    for r in freshness_rows:
        for key in ("last_ok_date", "first_bad_at"):
            r[key] = str(r[key]) if r[key] is not None else None
    failures = c.execute(
        "select region, status, count(*) n from table_load_log where status <> 'Success' group by 1,2 order by 3 desc"
    ).fetchall()
    brazil_share = c.execute(
        "select round(100.0 * count(*) filter (where status <> 'Success') / count(*), 1) from table_load_log "
        "where region = 'BR' and load_started_at >= TIMESTAMP '2026-08-11'"
    ).fetchone()[0]
    non_brazil = c.execute(
        "select count(*) from table_load_log where region not in ('BR','GLOBAL') and status <> 'Success'"
    ).fetchone()[0]
    first_failure = c.execute(
        "select min(load_started_at)::VARCHAR from table_load_log where region='BR' and status <> 'Success'"
    ).fetchone()[0]
    recent = _rows(
        c,
        "select load_id, table_name, region, load_started_at::VARCHAR, status, max_business_date::VARCHAR from table_load_log "
        "where status <> 'Success' order by load_started_at desc limit 25",
        ["load_id", "table", "region", "started", "status", "max_business_date"],
    )
    return {
        "freshness": freshness_rows,
        "failures_by_region": [{"region": region, "status": status, "n": n} for region, status, n in failures],
        "brazil_failed_or_skipped_share_since_11_aug_pct": brazil_share,
        "non_brazil_failed_loads": non_brazil,
        "first_brazil_failure": first_failure,
        "recent_failures": recent,
        "banner": BR_BANNER,
    }
