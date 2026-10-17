"""Pre-visit distributor brief, built only from scoped metric calls."""
from datetime import date, timedelta
from access.policy import entity_in_scope
from metrics.registry import Params, run_metric, Refusal, data_end, ALL_REGIONS
from metrics.periods import Period, season_window, SEASONS, TODAY
from agent import freshness
from agent.fmt import money, pct, num, d
from briefs.i18n import t, REVIEW_NOTE
from warehouse.db import get_con


def current_season(region):
    de = data_end(region)
    best = None
    for name in SEASONS[region]:
        for y in (de.year - 1, de.year):
            w = season_window(region, name, y)
            if w.start <= de and (best is None or w.start > best.start):
                best = w
    return best


def season_pair(region):
    cur = current_season(region)
    de = data_end(region)
    cur_end = min(cur.end, de)
    prev_start = date(cur.start.year - 1, cur.start.month, cur.start.day)
    span = (cur_end - cur.start).days
    prev = Period(prev_start, prev_start + timedelta(days=span), "prior season (same days)")
    return Period(cur.start, cur_end, cur.label), prev


def _try(fn):
    try:
        return fn(), None
    except Refusal as r:
        return None, r.reason


def build(policy, session, distributor_id, lang="en"):
    if policy.aggregate_only:
        raise Refusal("The Chief Digital Officer role sees aggregates only: no distributor-level briefs.", "permission_matrix: Chief Digital Officer, aggregates only.", "Region and sub-region totals are available.")
    if not policy.business_questions_allowed:
        raise Refusal("BI Analyst access is for maintenance, not business questions.", "permission_matrix: BI Analyst.", "")
    if not entity_in_scope(policy, distributor=distributor_id):
        raise Refusal("That distributor is outside your scope.", "scope: you can only brief distributors in your own scope.", f"You can see {policy.scope_label()}.")
    c = get_con().cursor()
    info = c.execute("select distributor_name, territory_code, region_code, sub_region, tier, currency, kam_user_id from dim_dist where distributor_id=?", [distributor_id]).fetchone()
    name, terr, region, sub, tier, cur, kam = info
    flt = {"distributor_id": distributor_id}
    queries, domains = [], set()
    B = {"distributor_id": distributor_id, "name": name, "territory": terr, "region": region, "tier": tier, "currency": cur, "lang": lang}

    def rm(metric, **kw):
        r = run_metric(policy, session, Params(metric, filters=flt, **kw))
        queries.append({"query_id": r.query_id, "metric": metric, "sql": r.sql, "rows": len(r.rows)})
        domains.update(r.metric.domains)
        return r

    cur_s, prev_s = season_pair(region)
    B["season"] = {"label": cur_s.label, "current": [str(cur_s.start), str(cur_s.end)], "previous": [str(prev_s.start), str(prev_s.end)]}
    # bought this season vs last: packs always, amounts when allowed
    packs, err = _try(lambda: (rm("packs_sold", period=cur_s).rows[0], rm("packs_sold", period=prev_s).rows[0]))
    if packs:
        a = packs[0]["packs"] or 0
        b = packs[1]["packs"] or 0
        B["bought"] = {"packs_now": a, "packs_prev": b, "change": (a / b - 1) if b else None}
        amt, err2 = _try(lambda: (rm("gross_sales_salesops", period=cur_s).rows, rm("gross_sales_salesops", period=prev_s).rows))
        if amt:
            n = sum(x["gross_local"] or 0 for x in amt[0]); p_ = sum(x["gross_local"] or 0 for x in amt[1])
            B["bought"].update({"gross_local_now": n, "gross_local_prev": p_, "currency": cur, "gross_change": (n / p_ - 1) if p_ else None})
    else:
        B["bought"] = {"unavailable": err}
    lo, err = _try(lambda: rm("last_order_date").rows)
    B["last_order"] = str(lo[0]["last_order_date"]) if lo else None
    st, _e = _try(lambda: rm("stopped_buying").rows)
    B["stopped"] = (st[0] if st else None)
    if B["stopped"]:
        B["stopped"] = {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in B["stopped"].items()}
    # receivables
    ov, err = _try(lambda: rm("overdue_total", dims=["distributor_id"]).rows)
    if ov:
        o = ov[0]
        B["overdue"] = {"snapshot": str(o["snapshot_date"]), "total_usd": o["overdue_usd"], "outstanding_usd": o["outstanding_usd"], "disputed_usd": o["disputed_usd"],
                        "buckets": {"1-30": o["b_1_30"], "31-60": o["b_31_60"], "61-90": o["b_61_90"], "90+": o["b_90_plus"]}}
    else:
        B["overdue"] = {"unavailable": err or "no receivables row"}
    # credits
    pc, err = _try(lambda: run_metric(policy, session, Params("pending_credits", filters=flt)))
    if pc:
        queries.append({"query_id": pc.query_id, "metric": "pending_credits", "sql": pc.sql, "rows": len(pc.rows)}); domains.update(pc.metric.domains)
        listing = session.execute(
            "SELECT credit_id, scheme_name, scheme_type, amt_local, currency, accrual_date, date_diff('day', accrual_date, DATE '2026-09-30') AS age_days "
            "FROM cr WHERE distributor_id = ? AND (status = 'Accrued') ORDER BY accrual_date", [distributor_id]).fetchall()
        row = pc.rows[0] if pc.rows else None
        B["credits"] = {"n": row["credits"] if row else 0, "over_30": row["over_30_count"] if row else 0, "oldest_days": row["oldest_days"] if row else None,
                        "value_usd": row["pending_usd"] if row else 0, "policy_days": 30,
                        "items": [{"credit_id": a, "scheme": b, "type": c_, "amount_local": e, "currency": f, "accrued": str(g), "age_days": h} for a, b, c_, e, f, g, h in listing]}
    else:
        B["credits"] = {"unavailable": err}
    # dealers that stopped scanning
    de = data_end(region)
    dsc, err = _try(lambda: (domains.add("dealer_scans"), session.execute(f"""
        SELECT dealer_id, min(dealer_name) AS dealer_name, max(week_start) AS last_scan, SUM(packs_scanned) FILTER (WHERE week_start > DATE '{de}' - INTERVAL 455 DAY AND week_start <= DATE '{de}' - INTERVAL 90 DAY) AS before_packs
        FROM sc WHERE distributor_id = ? GROUP BY dealer_id
        HAVING max(week_start) <= DATE '{de}' - INTERVAL 90 DAY AND coalesce(SUM(packs_scanned) FILTER (WHERE week_start > DATE '{de}' - INTERVAL 455 DAY AND week_start <= DATE '{de}' - INTERVAL 90 DAY), 0) > 0
        ORDER BY before_packs DESC""", [distributor_id]).fetchall())[1] if policy.can("dealer_scans") else (_ for _ in ()).throw(Refusal("No access to dealer scans")))
    if dsc is not None:
        B["dealers_stopped"] = [{"dealer_id": a, "name": b, "last_scan": str(c_), "packs_before": e} for a, b, c_, e in dsc]
        queries.append({"query_id": "Q-scans", "metric": "dealers_stopped_scanning", "sql": "dealer scans per dealer: no scan in the last 90 days to region data end, but scans in the prior year (scoped view sc)", "rows": len(dsc)})
    else:
        B["dealers_stopped"] = None
        B["dealers_stopped_unavailable"] = err
    # gap
    g, err = _try(lambda: rm("channel_stock_gap_index").rows)
    if g:
        x = g[0]
        B["gap"] = {"index": x["gap_index"], "sellin_ratio": x["sellin_ratio"], "scans_ratio": x["scans_ratio"], "sellin_now": x["sellin_now"], "scans_now": x["scans_now"],
                    "scans_prev": x["scans_prev"], "flag": bool(x["gap_index"] is not None and x["gap_index"] >= 1.5)}
    else:
        B["gap"] = {"unavailable": err}
    doms = list(domains)
    fr = freshness.check([region], doms)
    B["freshness"] = fr
    B["queries"] = queries
    B["message"] = message(B, lang)
    B["review_note"] = REVIEW_NOTE if lang != "en" else ""
    return B


def _chg(r):
    if r is None:
        return "n/a"
    return f"{'up' if r >= 0 else 'down'} {abs(r) * 100:.0f}%"


def message(B, lang="en"):
    L = lambda k, **kw: t(lang, k, **kw)
    lines = [L("msg_head", name=B["name"], id=B["distributor_id"]), ""]
    b = B["bought"]
    if "packs_now" in b:
        ch = f" ({b['change'] * 100:+.0f}%)" if b.get("change") is not None else ""
        lines.append(f"{L('bought')}: {num(b['packs_now'])} {L('packs')} vs {num(b['packs_prev'])}{ch}")
    lines.append(f"{L('last_order')}: {B['last_order'] or 'n/a'}")
    if B.get("stopped"):
        lines.append(L("stopped", days=B["stopped"]["days_since_order"]))
    o = B["overdue"]
    if "total_usd" in o:
        lines.append(f"{L('overdue', snap=o['snapshot'])}: " + (L("ov_line", total=money(o["total_usd"]), b90=money(o["buckets"]["90+"])) if o["total_usd"] > 0 else L("no_overdue")))
        lines.append(L("disputed_yes", val=money(o["disputed_usd"])) if o["disputed_usd"] > 0 else L("disputed_no"))
    cr = B["credits"]
    if "n" in cr:
        lines.append(f"{L('credits')}: " + (L("credits_line", n=cr["n"], n30=cr["over_30"], oldest=cr["oldest_days"], val=money(cr["value_usd"])) if cr["n"] else L("no_credits")))
    ds = B.get("dealers_stopped")
    if ds is not None:
        lines.append(f"{L('dealers')}: " + (", ".join(x["name"] for x in ds[:5]) if ds else L("none")))
    gp = B["gap"]
    if "index" in gp:
        if gp["index"] is None:
            lines.append(f"{L('gap')}: {L('gap_na')}")
        elif gp["flag"]:
            lines.append(f"{L('gap')}: " + L("gap_hi", si=_chg(gp["sellin_ratio"] - 1), sc=_chg(gp["scans_ratio"] - 1)))
        else:
            lines.append(f"{L('gap')}: {L('gap_ok')}")
    if B["freshness"]["warnings"]:
        lines.append("")
        lines.append(f"{L('stale')}: " + B["freshness"]["warnings"][0])
    return "\n".join(lines)
