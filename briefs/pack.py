"""Monday pack for a sub-region: one page sorted by what needs attention, one reason per row."""
import csv
import io
from metrics.registry import Params, run_metric, Refusal, data_end
from metrics.periods import fy_bounds, fq_bounds, fy_of, fq_of, TODAY
from access.policy import entity_in_scope
from agent import freshness
from agent.fmt import money, pct, num
from warehouse.db import get_con

REVIEWED = {}  # mock "reviewed by RSM" flag, in memory only


def build(policy, session, sub_region=None, region=None):
    if policy.aggregate_only:
        raise Refusal("The Chief Digital Officer role sees aggregates only: the pack lists distributors.", "permission_matrix: Chief Digital Officer, aggregates only.", "Region and sub-region totals are available.")
    if not policy.business_questions_allowed:
        raise Refusal("BI Analyst access is for maintenance, not business questions.", "permission_matrix: BI Analyst.", "")
    if sub_region is None and region is None:
        if policy.sub_region:
            sub_region = policy.sub_region
        elif policy.region:
            region = policy.region
        else:
            raise Refusal("Pick a sub-region for the pack.")
    c = get_con().cursor()
    if sub_region and not entity_in_scope(policy, sub_region=sub_region):
        raise Refusal("That sub-region is outside your scope.", "scope: sub-region packs are for your own sub-region.", f"You can see {policy.scope_label()}.")
    if region and not sub_region and not entity_in_scope(policy, region=region):
        raise Refusal("That region is outside your scope.", "scope", f"You can see {policy.scope_label()}.")
    flt = {"sub_region": sub_region} if sub_region else {"region_code": region}
    rg = region or c.execute("select region_code from territories where sub_region=? limit 1", [sub_region]).fetchone()[0]
    qs, doms = [], set()

    def rm(metric, **kw):
        kw.setdefault("filters", flt)
        r = run_metric(policy, session, Params(metric, **kw))
        qs.append({"query_id": r.query_id, "metric": metric, "sql": r.sql, "rows": len(r.rows)}); doms.update(r.metric.domains)
        return r.rows

    def safe(fn):
        try:
            return fn(), None
        except Refusal as e:
            return None, e.reason

    fy = fy_of(TODAY)
    cq = fq_bounds(fy, fq_of(TODAY))
    attain, e1 = safe(lambda: rm("target_achievement", dims=["territory_code"], period=fy_bounds(fy)))
    attain_q, _ = safe(lambda: rm("target_achievement", dims=["territory_code"], period=cq))
    rate_fin, _ = safe(lambda: rm("return_rate_finance", dims=["territory_code"], period=fy_bounds(fy)))
    gap, e3 = safe(lambda: rm("channel_stock_gap_index", dims=["distributor_id"]))
    stopped, _ = safe(lambda: rm("stopped_buying"))
    ov, e4 = safe(lambda: rm("overdue_total", dims=["distributor_id"]))
    pend, e5 = safe(lambda: rm("pending_credits", dims=["distributor_id"]))
    rr_dist, _ = safe(lambda: rm("return_rate_finance", dims=["distributor_id"], period=fy_bounds(fy)))

    NAMES = {a: b for a, b in session.execute("select distributor_id, distributor_name from dist").fetchall()}
    rows = {}
    def row(did, name, terr):
        return rows.setdefault(did, {"distributor_id": did, "name": name, "territory": terr, "reasons": [], "score": 0, "flags": []})

    for r in (stopped or []):
        x = row(r["distributor_id"], r["distributor_name"], r["territory_code"])
        x["reasons"].append(f"No order for {r['days_since_order']} days; it bought in the same window last year"); x["score"] += 40; x["flags"].append("stopped")
    for r in (gap or []):
        if r["gap_index"] is not None and r["gap_index"] >= 1.5:
            x = row(r["distributor_id"], r["distributor_name"], r["territory_code"])
            x["reasons"].append(f"Stock gap index {r['gap_index']:.1f}: sell-in {r['sellin_ratio'] * 100 - 100:+.0f}% vs scans {r['scans_ratio'] * 100 - 100:+.0f}% on last year (screening signal)")
            x["score"] += 30; x["flags"].append("gap")
    for r in (ov or []):
        if (r["b_90_plus"] or 0) > 0 or (r["disputed_usd"] or 0) > 0:
            x = row(r["distributor_id"], r["distributor_name"], r.get("territory_code") or "")
            if (r["b_90_plus"] or 0) > 0:
                x["reasons"].append(f"90+ days overdue {money(r['b_90_plus'])} of {money(r['overdue_usd'])} overdue"); x["score"] += 20 + min(40, (r["b_90_plus"] or 0) / 1e5); x["flags"].append("90+")
            if (r["disputed_usd"] or 0) > 0:
                x["reasons"].append(f"Disputed {money(r['disputed_usd'])}"); x["score"] += 5; x["flags"].append("disputed")
    for r in (pend or []):
        if (r["over_30_count"] or 0) > 0:
            x = row(r["distributor_id"], NAMES.get(r["distributor_id"], ""), "")
            x["reasons"].append(f"{r['over_30_count']} credits pending beyond 30 days ({money(r['over_30_usd'])}), oldest {r['oldest_days']} days"); x["score"] += 10 + min(20, r["over_30_count"]); x["flags"].append("credits")
    for r in (rr_dist or []):
        if (r["return_rate"] or 0) > 0.05:
            x = row(r["distributor_id"], NAMES.get(r["distributor_id"], ""), "")
            x["reasons"].append(f"Returns {pct(r['return_rate'])} of gross this fiscal year ({money(r['returns_usd'])})"); x["score"] += 25; x["flags"].append("returns")
    # fill missing names / territories
    for did, x in rows.items():
        if not x["territory"]:
            t = c.execute("select territory_code from dim_dist where distributor_id=?", [did]).fetchone()
            x["territory"] = t[0] if t else ""
    attention = sorted(rows.values(), key=lambda x: -x["score"])
    behind = []
    for r in sorted(attain or [], key=lambda r: r["attainment"] if r["attainment"] is not None else 9):
        behind.append({"territory": r["territory_code"], "attainment": r["attainment"], "sales_local": r["sales_local"], "target_local": r["target_local"], "currency": r["currency"]})
    behind_q = {r["territory_code"]: r["attainment"] for r in (attain_q or [])}
    for b in behind:
        b["attainment_q"] = behind_q.get(b["territory"])
    rr_terr = [{"territory": r["territory_code"], "return_rate": r["return_rate"], "returns_usd": r["returns_usd"]} for r in sorted(rate_fin or [], key=lambda r: -(r["return_rate"] or 0))]
    exposure = None
    if rate_fin:
        tot_r = sum(r["returns_usd"] or 0 for r in rate_fin); tot_g = sum(r["gross_usd"] or 0 for r in rate_fin)
        exposure = {"returns_usd": tot_r, "gross_usd": tot_g, "rate": tot_r / tot_g if tot_g else None}
    snap = None
    if ov:
        snap = str(ov[0]["snapshot_date"])
    fr = freshness.check([rg], list(doms))
    key = sub_region or region
    return {"scope_name": key, "region": rg, "period": f"FY{fy}", "behind_target": behind, "returns_exposure": exposure, "returns_by_territory": rr_terr,
            "attention": [{**x, "score": round(x["score"], 1)} for x in attention], "snapshot": snap, "freshness": fr, "queries": qs,
            "reviewed_by": REVIEWED.get(key), "unavailable": {k: v for k, v in {"targets": e1, "gap": e3, "receivables": e4, "credits": e5}.items() if v}}


def to_csv(pack):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["distributor_id", "name", "territory", "attention_score", "reasons"])
    for x in pack["attention"]:
        w.writerow([x["distributor_id"], x["name"], x["territory"], x["score"], " | ".join(x["reasons"])])
    return f.getvalue()
