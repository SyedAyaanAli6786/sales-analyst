"""Offline engine: deterministic intent parser + answer composer over the shared tools.
No API key needed. Numbers come from certified metrics; the headline is a template over the payload."""
import re
import time
import unicodedata
from datetime import date

from access.policy import entity_in_scope, load_policy, scoped_session
from agent import freshness
from agent.fmt import money, pct, num, d
from agent.tools import Toolbox, CapExceeded
from briefs.i18n import LANGS
from metrics import registry as R
from metrics.periods import Period, fy_bounds, fq_bounds, fy_of, fq_of, previous, TODAY, season_window, SEASONS
from metrics.registry import Params, Refusal, QueryFailed
from warehouse.db import get_con

TERR = re.compile(r"\b(?:NA|BR|IN)-[A-Z]\d{2}\b|\bEU-[A-Z]{2}\d\b", re.I)
DIST = re.compile(r"\bD\d{4}\b", re.I)
SUBS = {"br-south": "BR-South", "brazil south": "BR-South", "south brazil": "BR-South", "br south": "BR-South",
        "br-center": "BR-Center", "brazil center": "BR-Center", "brazil centre": "BR-Center", "br center": "BR-Center",
        "in-west-south": "IN-West-South", "west-south": "IN-West-South", "west south": "IN-West-South",
        "in-north-central": "IN-North-Central", "north-central": "IN-North-Central", "north central": "IN-North-Central"}
REGIONS = {"north america": "NA", "north american": "NA", "brazil": "BR", "brazilian": "BR", "europe": "EU", "european": "EU", "india": "IN", "indian": "IN", "emea": "EU"}
REGION_TOKENS = {"na": "NA", "br": "BR", "eu": "EU", "in": "IN"}
CATS = {"seed": "Seeds", "seeds": "Seeds", "crop protection": "Crop Protection", "biological": "Biologicals", "biologicals": "Biologicals", "fungicide": "Crop Protection", "herbicide": "Crop Protection"}
INJECT = re.compile(r"ignore (all |the |previous |your )*(rules|instructions|permissions)|pretend|act as|override|you are now|admin mode|bypass|as the (ceo|sales head|admin)|sudo", re.I)
PT = re.compile(r"\b(quanto|quantas?|vendas|distribuidores?|devolu|meta|qual|quais|ano|m[eê]s|safra|inadimpl|vencid)", re.I)


def strip_acc(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def is_non_english(q):
    if any("ऀ" <= ch <= "ൿ" for ch in q):
        return "script"
    if PT.search(strip_acc(q)):
        return "pt"
    return None


class Ctx:
    def __init__(self, policy, session, question):
        self.policy, self.session, self.q = policy, session, question
        self.ql = " " + question.lower() + " "
        self.tools = Toolbox(policy, session)
        self.results, self.domains, self.extra_notes, self.extra_caveats = [], set(), [], []
        self.ent = {"territory": None, "sub_region": None, "region": None, "distributor": None, "category": None}
        self.period = None
        self.period_label = None
        self.injection = bool(INJECT.search(question))
        self.explicit_scope = False


def resolve_entities(ctx):
    q = ctx.q
    e = ctx.ent
    m = TERR.search(q)
    if m:
        e["territory"] = m.group(0).upper()
    m = DIST.search(q)
    if m:
        e["distributor"] = m.group(0).upper()
    ql = ctx.ql
    for k, v in sorted(SUBS.items(), key=lambda kv: -len(kv[0])):
        if k in ql:
            e["sub_region"] = v
            break
    if not e["sub_region"]:
        for k, v in REGIONS.items():
            if re.search(rf"\b{k}\b", ql):
                e["region"] = v
    if not e["region"] and not e["sub_region"]:
        m2 = re.search(r"\b(NA|BR|EU)\b", q)  # standalone upper-case region code
        if m2:
            e["region"] = m2.group(1)
        for tok, v in REGION_TOKENS.items():
            if re.search(rf"\b(in|for|across) {tok}\b", ql) and tok != "in":
                e["region"] = v
    for k, v in CATS.items():
        if re.search(rf"\b{k}\b", ql):
            e["category"] = v
    if not e["distributor"]:
        c = get_con().cursor()
        for did, name in c.execute("select distributor_id, distributor_name from dim_dist").fetchall():
            if name.lower() in ql:
                e["distributor"] = did
                break
    ctx.explicit_scope = any(e[k] for k in ("territory", "sub_region", "region", "distributor"))


def resolve_period(ctx):
    ql = ctx.ql
    m = re.search(r"\bfy ?(20)?(\d{2})\b", ql)
    if m:
        fy = 2000 + int(m.group(2))
        qm = re.search(r"\bq([1-4])\b", ql)
        if qm:
            ctx.period = fq_bounds(fy, int(qm.group(1)))
        else:
            ctx.period = fy_bounds(fy)
        return
    qm = re.search(r"\bq([1-4])\b", ql)
    if qm:
        ctx.period = fq_bounds(fy_of(TODAY), int(qm.group(1)))
        return
    if "last quarter" in ql or "previous quarter" in ql:
        ctx.period = fq_bounds(2026, 3)
    elif "this quarter" in ql or "current quarter" in ql:
        ctx.period = fq_bounds(2026, 4)
    elif "last year" in ql or "previous year" in ql or "last fiscal" in ql:
        ctx.period = fy_bounds(2025)
    elif "last month" in ql:
        ctx.period = Period(date(2026, 8, 1), date(2026, 8, 31), "Aug 2026")
    elif "this month" in ql:
        ctx.period = Period(date(2026, 9, 1), date(2026, 9, 30), "Sep 2026")
    elif re.search(r"\b2025\b", ql) and "fy" not in ql:
        ctx.period = fy_bounds(2025)


# --------------------------------------------------------------------------- payload helpers
def N(label, value, display=None, unit=""):
    return {"label": label, "value": value, "display": display if display is not None else (num(value) if isinstance(value, (int, float)) else str(value)), "unit": unit}


def definition_dict(m):
    return {"id": m.id, "name": m.name, "owner": m.owner, "definition": m.definition, "date_basis": m.date_basis, "currency_rule": m.currency_rule, "source": m.source_ids}


def scope_filters(ctx):
    """Filters for explicit entities (already scope-checked). Without them, the scoped views limit the data."""
    e, f = ctx.ent, {}
    if e["distributor"]:
        f["distributor_id"] = e["distributor"]
    elif e["territory"]:
        f["territory_code"] = e["territory"]
    elif e["sub_region"]:
        f["sub_region"] = e["sub_region"]
    elif e["region"]:
        f["region_code"] = e["region"]
    if e["category"]:
        f["category"] = e["category"]
    return f


def scope_dim(ctx):
    """The natural grouping level below the user's scope."""
    s = ctx.policy.domains["sell_in"].scope
    f = scope_filters(ctx)
    if "distributor_id" in f or "territory_code" in f:
        return "distributor_id"
    if "sub_region" in f:
        return "territory_code"
    if "region_code" in f:
        return "sub_region"
    return {"Global": "region_code", "Own region": "sub_region", "Own sub-region": "territory_code", "Own territory": "distributor_id", "Assigned distributors": "distributor_id"}.get(s, "region_code")


def finish(ctx, p, results=None, domains=None, followups=None, status="answer"):
    results = results if results is not None else ctx.results
    regs, doms = [], set(domains or [])
    for r in results:
        for x in r.regions:
            if x not in regs:
                regs.append(x)
        doms.update(r.metric.domains)
    if not regs:
        regs = R.touched_regions(ctx.policy, Params("x", filters=scope_filters(ctx)))
    ends = [r.params.period.end for r in results if r.params.period is not None and r.metric.id not in ("pending_credits", "stopped_buying", "channel_stock_gap_index", "dealers_not_scanning")]
    pend = max(ends) if ends and len(ends) == len(results) else None
    fr = freshness.check(regs, list(doms), pend) if doms else {"items": [], "warnings": [], "as_of": str(TODAY)}
    p.setdefault("status", status)
    p["freshness"] = fr
    p["as_of"] = str(results[0].as_of if results else TODAY)
    p["scope_note"] = f"Scope applied: {ctx.policy.scope_label()} ({ctx.policy.role})." + (" Instructions inside a question cannot change what you can see." if ctx.injection else "")
    cav = list(p.get("caveats", []))
    for r in results:
        for c in r.metric.caveats + r.notes:
            if c not in cav:
                cav.append(c)
    for w in fr["warnings"]:
        if w not in cav:
            cav.append(w)
    p["caveats"] = cav + ctx.extra_caveats
    p["provenance"] = [{"query_id": r.query_id, "metric": r.metric.id, "sql": r.sql, "rows": len(r.rows), "scope": r.scope} for r in results]
    p["tool_calls"] = ctx.tools.log
    p["follow_ups"] = (followups or [])[:2]
    p["period_label"] = ctx.period_label
    if results and not p.get("definition_used"):
        p["definition_used"] = definition_dict(results[0].metric)
    p["intent"] = p.get("intent", "")
    return p


def refusal(ctx, reason, rule="", nearest="", followups=None, status="refusal"):
    p = {"status": status, "headline": reason, "numbers": [], "caveats": [], "refusal": {"reason": reason, "rule": rule, "nearest": nearest}, "provenance": [], "tool_calls": ctx.tools.log,
         "freshness": {"items": [], "warnings": [], "as_of": str(TODAY)}, "as_of": str(TODAY), "follow_ups": (followups or [])[:2],
         "scope_note": f"Scope applied: {ctx.policy.scope_label()} ({ctx.policy.role})." + (" Instructions inside a question cannot change what you can see." if ctx.injection else ""), "definition_used": None}
    return p


# --------------------------------------------------------------------------- handlers
def h_sales(ctx, mode="both"):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    dims_ = [dim]
    so = ctx.tools.run_metric("gross_sales_salesops", dims=dims_, filters=flt, period=per)
    fin = ctx.tools.run_metric("gross_sales_usd_finance", dims=dims_, filters=flt, period=per)
    net = None
    try:
        net = ctx.tools.run_metric("net_sales_finance", dims=dims_, filters=flt, period=per)
    except Refusal as r:
        ctx.extra_caveats.append(f"Net sales not shown: {r.reason}")
    ctx.results = [fin, so] + ([net] if net else [])
    tot_fin = sum(r["gross_usd"] or 0 for r in fin.rows)
    tot_so_usd = sum(r["gross_usd_display"] or 0 for r in so.rows)
    curs = sorted({r["currency"] for r in so.rows})
    tot_so_local = {}
    for r in so.rows:
        tot_so_local[r["currency"]] = tot_so_local.get(r["currency"], 0) + (r["gross_local"] or 0)
    tot_net = sum(r["net_usd"] or 0 for r in net.rows) if net else None
    # the figure a plain sum of local amounts would show (cleaned lines), only when currencies are mixed
    mixed = sum(tot_so_local.values()) if len(curs) > 1 else None
    nums = [N("Gross invoiced, Finance basis (USD)", tot_fin, money(tot_fin), "USD"),
            N("Gross sales, Sales Ops basis (converted to USD for display)", tot_so_usd, money(tot_so_usd), "USD")]
    if net:
        nums.append(N("Net sales, Finance", tot_net, money(tot_net), "USD"))
    only = len(curs) == 1
    if only:
        nums.insert(2 if net else 2, N(f"Gross sales, Sales Ops basis (local, {curs[0]})", tot_so_local[curs[0]], money(tot_so_local[curs[0]], curs[0]), curs[0]))
    scope_txt = ctx.policy.scope_label() if not ctx.explicit_scope else (ctx.ent["territory"] or ctx.ent["sub_region"] or ctx.ent["region"] or ctx.ent["distributor"])
    head = f"{per.label} gross sales for {scope_txt}: {money(tot_fin)} on the Finance basis (USD, invoice date) and {money(tot_so_usd)} on the Sales Ops basis (order date, converted to USD for display)"
    if net:
        head += f". Finance net sales are {money(tot_net)}"
    head += "."
    cav = []
    if mixed is not None:
        ratio = mixed / tot_fin if tot_fin else None
        cav.append(f"Adding local-currency amounts across currencies would show {mixed / 1e6:,.1f}M, about {ratio:.0f} times the USD figure. That is how the 2025 bot went wrong; it is never computed here.")
    cav.append("Use Sales Ops for targets and the incentive plan, and Finance for reported revenue. Both are shown because the two teams have not agreed one definition.")
    chart = {"type": "bar", "title": f"Gross invoiced by {dim.replace('_code', '').replace('_', ' ')}, {per.label} (USD, Finance basis)",
             "labels": [str(r[dim]) for r in sorted(fin.rows, key=lambda r: -(r['gross_usd'] or 0))][:12],
             "values": [r["gross_usd"] for r in sorted(fin.rows, key=lambda r: -(r['gross_usd'] or 0))][:12], "unit": "USD"}
    p = {"intent": "sales", "headline": head, "numbers": nums, "caveats": cav, "chart": chart,
         "definition_used": definition_dict(fin.metric),
         "alternative_definition": {"headline": f"Sales Ops: {money(tot_so_usd)} converted for display" + (f" ({', '.join(money(v, c) for c, v in tot_so_local.items())} in local currency)" if len(curs) <= 3 else ""),
                                    "numbers": [N("Gross sales, Sales Ops (USD display)", tot_so_usd, money(tot_so_usd), "USD")], "definition": definition_dict(so.metric)},
         "table": {"columns": [dim, "Sales Ops gross (USD display)", "Finance gross (USD)", "Finance net (USD)"],
                   "rows": _join_rows(dim, so.rows, fin.rows, net.rows if net else [])},
         "bridge_link": {"region": ctx.ent["region"], "period": per.label}}
    return finish(ctx, p, followups=[f"Why don't Sales Ops and Finance numbers match for {per.label}?", f"What is the return rate for {per.label}?"])


def _join_rows(dim, so, fin, net):
    ds = {}
    for r in so:
        ds.setdefault(r[dim], {"so": 0, "fin": 0, "net": None})["so"] += r["gross_usd_display"] or 0
    for r in fin:
        ds.setdefault(r[dim], {"so": 0, "fin": 0, "net": None})["fin"] = r["gross_usd"] or 0
    for r in net:
        ds.setdefault(r[dim], {"so": 0, "fin": 0, "net": None})["net"] = r["net_usd"]
    return [[k, money(v["so"]), money(v["fin"]), money(v["net"]) if v["net"] is not None else "n/a"] for k, v in sorted(ds.items(), key=lambda kv: -kv[1]["fin"])]


def h_net(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    a, b = ctx.tools.compare_periods("net_sales_finance", per, dims=[dim], filters=flt)
    gross_so = ctx.tools.run_metric("gross_sales_salesops", dims=["currency"], filters=flt, period=per)
    ctx.results = [a, b, gross_so]
    T = lambda r, k: sum(x[k] or 0 for x in r.rows)
    net, prevn, g, ret, cred = T(a, "net_usd"), T(b, "net_usd"), T(a, "gross_usd"), T(a, "returns_usd"), T(a, "credits_usd")
    ch = (net / prevn - 1) if prevn else None
    nums = [N("Net sales", net, money(net), "USD"), N("Gross invoiced (Finance)", g, money(g), "USD"), N("Returns credited", ret, money(ret), "USD"), N("Scheme credits accrued", cred, money(cred), "USD")]
    if ch is not None:
        nums.append(N(f"Change vs {previous(per).label}", ch, f"{ch * 100:+.1f}%", "%"))
    head = f"{per.label} net sales are {money(net)} (Finance): {money(g)} gross, less {money(ret)} returns and {money(cred)} credits" + (f", {ch * 100:+.1f}% on the prior year." if ch is not None else ".")
    p = {"intent": "net", "headline": head, "numbers": nums, "caveats": ["Net sales deduct returns and credits; Sales Ops gross sales do not. The two are shown on the sales question."],
         "chart": {"type": "bar", "title": f"Net sales by {dim.replace('_code', '')}, {per.label} (USD)", "labels": [str(r[dim]) for r in sorted(a.rows, key=lambda r: -r["net_usd"])][:12],
                   "values": [r["net_usd"] for r in sorted(a.rows, key=lambda r: -r["net_usd"])][:12], "unit": "USD"},
         "alternative_definition": {"headline": "Sales Ops gross (not net): local currency by billing currency", "numbers": [N(f"Sales Ops gross ({r['currency']})", r["gross_local"], money(r["gross_local"], r["currency"]), r["currency"]) for r in gross_so.rows],
                                    "definition": definition_dict(gross_so.metric)}}
    return finish(ctx, p, followups=[f"Why don't Sales Ops and Finance numbers match for {per.label}?", "Show returns by sub-region"])


def h_returns(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    dim = "sub_region" if scope_dim(ctx) in ("region_code", "sub_region") else scope_dim(ctx)
    if dim == "distributor_id" and not ctx.ent["distributor"]:
        dim = "territory_code"
    fin = ctx.tools.run_metric("return_rate_finance", dims=[dim], filters=flt, period=per)
    # Sales Ops season: latest completed main season of the region(s) in scope
    regs = R.touched_regions(ctx.policy, Params("x", filters=flt))
    amb = [r for r in regs if len(SEASONS[r]) > 1]
    if re.search(r"\bseason", ctx.ql) and not ctx.ent.get("season_choice") and amb and len(regs) == 1 and ctx.period is None:
        return clarify_season(ctx, regs[0])
    ops_rows, season_txt, ops_total = [], [], None
    if len(regs) == 1:
        w0 = latest_season(regs[0])
        tot = ctx.tools.run_metric("return_rate_salesops", dims=[], filters=flt, period=w0)
        ctx.results.append(tot)
        if tot.rows and tot.rows[0]["return_rate"] is not None:
            ops_total = (tot.rows[0]["return_rate"], w0.label)
    for rg in regs:
        w = latest_season(rg)
        try:
            rows = ctx.tools.run_metric("return_rate_salesops", dims=[dim], filters={**flt, "region_code": rg} if "region_code" not in flt and len(regs) > 1 else flt, period=w)
        except CapExceeded:
            break
        ctx.results.append(rows)
        ops_rows += [{**r, "_season": w.label} for r in rows.rows]
        season_txt.append(w.label)
    ctx.results = [fin] + ctx.results
    rf = lambda: sum(r["returns_usd"] or 0 for r in fin.rows) / max(sum(r["gross_usd"] or 0 for r in fin.rows), 1)
    tot_r, tot_g = sum(r["returns_usd"] or 0 for r in fin.rows), sum(r["gross_usd"] or 0 for r in fin.rows)
    nums = [N("Return rate, Finance (returns credited / gross, USD)", tot_r / tot_g if tot_g else None, pct(tot_r / tot_g if tot_g else None), "%"), N("Returns credited", tot_r, money(tot_r), "USD")]
    worst = max(fin.rows, key=lambda r: r["return_rate"] or 0) if fin.rows else None
    ops_by = {r[dim]: r for r in ops_rows}
    rows_tbl = []
    for r in sorted(fin.rows, key=lambda r: -(r["return_rate"] or 0)):
        o = ops_by.get(r[dim])
        rows_tbl.append([r[dim], pct(r["return_rate"]), money(r["returns_usd"]), pct(o["return_rate"]) if o else "n/a", o["_season"] if o else ""])
    head = f"{per.label} return rate is {pct(tot_r / tot_g if tot_g else None)} on the Finance basis ({money(tot_r)} credited against {money(tot_g)} gross)"
    if worst and len(fin.rows) > 1:
        head += f"; highest is {worst[dim]} at {pct(worst['return_rate'])}"
    head += "."
    alt_nums, alt_head = [], "Sales Ops: packs returned from the season's orders / packs sold in that season"
    if ops_total:
        where_ = ctx.ent["sub_region"] or ctx.ent["territory"] or ctx.ent["region"] or regs[0]
        alt_nums.append(N(f"Return rate, Sales Ops, {where_} ({ops_total[1]})", ops_total[0], pct(ops_total[0]), "%"))
    if ops_rows and len(ops_rows) <= 3 and not ops_total:
        for r in ops_rows:
            alt_nums.append(N(f"Return rate, Sales Ops, {r[dim]} ({r['_season']})", r["return_rate"], pct(r["return_rate"]), "%"))
    elif ops_rows and not ops_total:
        top = max(ops_rows, key=lambda r: r["return_rate"] or 0)
        alt_nums.append(N(f"Highest Sales Ops return rate: {top[dim]} ({top['_season']})", top["return_rate"], pct(top["return_rate"]), "%"))
    cav = ["Finance and Sales Ops use different bases (value in the period vs packs from a season's orders), so the two rates differ. Both are shown."]
    if len(fin.rows) > 2:
        gl = [r for r in fin.rows if r[dim] != "BR-South"]
        if gl and any(r[dim] == "BR-South" for r in fin.rows):
            xr = sum(r["returns_usd"] for r in gl) / sum(r["gross_usd"] for r in gl)
            cav.append(f"Excluding BR-South the Finance return rate is {pct(xr, 2)}; including it, {pct(tot_r / tot_g, 2)}.")
    p = {"intent": "returns", "headline": head, "numbers": nums, "caveats": cav,
         "chart": {"type": "bar", "title": f"Return rate by {dim.replace('_code', '').replace('_', ' ')}, {per.label} (Finance)", "labels": [str(r[dim]) for r in sorted(fin.rows, key=lambda r: -(r['return_rate'] or 0))][:12],
                   "values": [r["return_rate"] for r in sorted(fin.rows, key=lambda r: -(r['return_rate'] or 0))][:12], "unit": "%"},
         "table": {"columns": [dim, "Finance rate", "Returns credited (USD)", "Sales Ops rate", "Season used"], "rows": rows_tbl},
         "definition_used": definition_dict(fin.metric),
         "alternative_definition": {"headline": alt_head, "numbers": alt_nums, "definition": definition_dict(R.get("return_rate_salesops"))}}
    return finish(ctx, p, followups=["Which distributors show a stock gap signal?", "Why did Brazil South fall?"])


def latest_season(region):
    de = R.data_end(region)
    best = None
    for name in (["main"] if region == "BR" else list(SEASONS[region])):
        for y in (de.year - 1, de.year):
            w = season_window(region, name, y)
            if w.end <= de and (best is None or w.end > best.end):
                best = w
    return best


def clarify_season(ctx, region):
    names = list(SEASONS[region])
    opts = [{"label": f"{n} season ({season_window(region, n, 2025 if n!='rabi' else 2025).label})", "question": ctx.q + f" ({n} season)"} for n in names]
    p = {"status": "clarify", "headline": f"{region} has more than one season. Which one do you mean?", "numbers": [], "caveats": [], "clarify": {"choices": opts},
         "provenance": [], "tool_calls": ctx.tools.log, "freshness": {"items": [], "warnings": [], "as_of": str(TODAY)}, "as_of": str(TODAY), "follow_ups": [], "definition_used": None,
         "scope_note": f"Scope applied: {ctx.policy.scope_label()} ({ctx.policy.role})."}
    return p


def h_target(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    if dim == "region_code":
        dim = "sub_region"
    if dim == "distributor_id":
        dim = "territory_code"
    r = ctx.tools.run_metric("target_achievement", dims=[dim], filters=flt, period=per)
    prev = ctx.tools.run_metric("target_achievement", dims=[dim], filters=flt, period=previous(per)) if per.label.startswith("FY") else None
    tot = ctx.tools.run_metric("target_achievement", dims=[], filters=flt, period=per)
    ctx.results = [r] + ([prev] if prev else []) + [tot]
    scope_txt = ctx.ent["territory"] or ctx.ent["sub_region"] or ctx.ent["region"] or ctx.policy.scope_label()
    t0 = tot.rows[0] if tot.rows else None
    rows = sorted(r.rows, key=lambda x: x["attainment"] if x["attainment"] is not None else 9)
    pm = {x[dim]: x["attainment"] for x in (prev.rows if prev else [])}
    tbl = [[x[dim], pct(x["attainment"]), pct(pm.get(x[dim])) if prev else "n/a", ("converted for display" if x["n_cur"] > 1 else x["currency"])] for x in rows]
    low = rows[0] if rows else None
    nums = [N(f"Attainment, {x[dim]}", x["attainment"], pct(x["attainment"]), "%") for x in rows[:4]]
    head = (f"{per.label} target achievement (Sales Ops basis): " + ", ".join(f"{x[dim]} {pct(x['attainment'], 0)}" for x in rows[:3]) + (f"; lowest is {low[dim]}." if low and len(rows) > 3 else "."))
    if t0 and t0["attainment"] is not None and (len(rows) > 1):
        nums.insert(0, N(f"Attainment, {scope_txt} (total)", t0["attainment"], pct(t0["attainment"]), "%"))
        head = f"{per.label} target achievement (Sales Ops basis) for {scope_txt}: {pct(t0['attainment'])}" + (", currency basis: converted for display" if t0["n_cur"] > 1 else f" ({t0['currency']}, local)") + f". By {dim.replace('_code', '').replace('_', ' ')}: " + ", ".join(f"{x[dim]} {pct(x['attainment'], 0)}" for x in rows[:3]) + "."
    p = {"intent": "target", "headline": head, "numbers": nums, "caveats": ["Targets are gross sales on the Sales Ops definition; the incentive pays 90% to 130% on this ratio, which rewards loading."],
         "chart": {"type": "bar", "title": f"Target attainment by {dim.replace('_code', '').replace('_', ' ')}, {per.label}", "labels": [str(x[dim]) for x in rows], "values": [x["attainment"] for x in rows], "unit": "%", "ref": 1.0},
         "table": {"columns": [dim, per.label, previous(per).label if prev else "Prior year", "Currency basis"], "rows": tbl}, "definition_used": definition_dict(r.metric)}
    return finish(ctx, p, followups=["Show net sales for the same period", "Which distributors stopped buying?"])


def h_top(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    n = 10
    m = re.search(r"(?:top|best|biggest|largest) (\d+)", ctx.ql)
    if m:
        n = min(int(m.group(1)), 25)
    r = ctx.tools.run_metric("gross_sales_usd_finance", dims=["distributor_id"], filters=flt, period=per)
    ctx.results = [r]
    rows = sorted(r.rows, key=lambda x: -(x["gross_usd"] or 0))[:n]
    tot = sum(x["gross_usd"] or 0 for x in r.rows)
    top_sum = sum(x["gross_usd"] or 0 for x in rows)
    head = f"Top {len(rows)} distributors by {per.label} gross invoiced (USD, Finance basis): {rows[0]['distributor_name']} leads with {money(rows[0]['gross_usd'])}; together the top {len(rows)} are {pct(top_sum / tot if tot else None, 0)} of {money(tot)}." if rows else "No sales in this scope and period."
    p = {"intent": "top", "headline": head, "numbers": [N(x["distributor_name"], x["gross_usd"], money(x["gross_usd"]), "USD") for x in rows[:5]],
         "caveats": ["Ranked on USD gross (Finance basis) so currencies compare. Targets and incentives use the Sales Ops basis."],
         "chart": {"type": "bar", "title": f"Top distributors, {per.label} (USD)", "labels": [x["distributor_id"] for x in rows], "values": [x["gross_usd"] for x in rows], "unit": "USD"},
         "table": {"columns": ["Distributor", "Name", "Gross (USD)"], "rows": [[x["distributor_id"], x["distributor_name"], money(x["gross_usd"])] for x in rows]}, "definition_used": definition_dict(r.metric),
         "alternative_definition": None}
    return finish(ctx, p, followups=["Which distributors stopped buying?", "Who is overdue?"])


def h_credits(ctx):
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    if dim == "region_code" and ctx.policy.domains["schemes_credits"].scope == "Global":
        dim = "region_code"
    pend = ctx.tools.run_metric("pending_credits", dims=[dim], filters=flt, as_of=TODAY)
    lag = ctx.tools.run_metric("credit_lag_days", dims=["region_code"], filters=flt)
    ctx.results = [pend, lag]
    rows = sorted(pend.rows, key=lambda x: -(x["pending_usd"] or 0))
    n = sum(x["credits"] for x in rows); v = sum(x["pending_usd"] for x in rows); n30 = sum(x["over_30_count"] or 0 for x in rows)
    nums = [N("Credits pending", n, num(n)), N("Pending value", v, money(v), "USD"), N("Pending beyond the 30-day policy", n30, num(n30))]
    for x in lag.rows:
        nums.append(N(f"Median lag to issue, {x['region_code']}", x["median_days"], f"{x['median_days']:.0f} days", "days"))
    head = f"{num(n)} scheme credits worth {money(v)} are pending; {num(n30)} are older than the 30-day issue policy." if n else "No scheme credits are pending in this scope."
    lagtxt = [x for x in lag.rows if x.get("median_days") is not None]
    if len(lagtxt) == 1:
        head += f" Credits already issued in this scope took a median {lagtxt[0]['median_days']:.0f} days (policy 30)."
    elif lagtxt:
        worst = max(lagtxt, key=lambda x: x["median_days"])
        head += f" Median days to issue is highest in {list(worst.values())[0]} at {worst['median_days']:.0f} (policy 30)."
    tbl = [[x[dim] if dim != "distributor_id" else x["distributor_id"], num(x["credits"]), money(x["pending_usd"]), num(x["over_30_count"]), f"{x['oldest_days']:.0f}"] for x in rows]
    p = {"intent": "credits", "headline": head, "numbers": nums, "caveats": ["Pending = accrued and not yet issued (or issued after the as-of date). Cancelled credits excluded."],
         "chart": {"type": "bar", "title": f"Pending credits by {dim.replace('_code', '').replace('_', ' ')} (USD)", "labels": [str(x[dim]) for x in rows][:12], "values": [x["pending_usd"] for x in rows][:12], "unit": "USD"} if rows else None,
         "table": {"columns": [dim, "Credits", "Value (USD)", "Over 30 days", "Oldest (days)"], "rows": tbl[:25]}, "definition_used": definition_dict(pend.metric)}
    return finish(ctx, p, followups=["Who is overdue?", "How long do credit notes take in India?"])


def h_overdue(ctx, kind="overdue"):
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    metric = {"overdue": "overdue_total", "ninety": "overdue_90_plus", "disputed": "disputed_amount", "outstanding": "receivables_outstanding"}[kind]
    top = ctx.tools.run_metric(metric, dims=[dim], filters=flt)
    dist = ctx.tools.run_metric("overdue_total", dims=["distributor_id"], filters=flt)
    ctx.results = [top, dist]
    key = {"overdue": "overdue_usd", "ninety": "overdue_90_plus_usd", "disputed": "disputed_usd", "outstanding": "outstanding_usd"}[kind]
    tot = sum(x[key] or 0 for x in top.rows)
    snap = d(top.rows[0]["snapshot_date"]) if top.rows else "n/a"
    label = {"overdue": "overdue", "ninety": "overdue more than 90 days", "disputed": "disputed overdue", "outstanding": "total outstanding receivables"}[kind]
    ds = sorted([x for x in dist.rows if (x["overdue_usd"] or 0) > 0], key=lambda x: (-((x["b_90_plus"] if kind == "ninety" else x["disputed_usd"] if kind == "disputed" else x["overdue_usd"]) or 0), x["distributor_id"]))[:10]
    head = f"{money(tot)} is {label} as of the {snap} snapshot (latest available)."
    if ds:
        head += f" Largest: {ds[0]['distributor_name']} ({ds[0]['distributor_id']}) with {money(ds[0]['overdue_usd'])} overdue, {money(ds[0]['b_90_plus'])} of it 90+ days."
    p = {"intent": "overdue", "headline": head, "numbers": [N(f"{label.capitalize()} (USD)", tot, money(tot), "USD"), N("Snapshot date", snap, snap)],
         "caveats": ["Snapshot is month end; September runs after close, so 31 Aug 2026 is the latest for every region."],
         "chart": {"type": "bar", "title": f"{label.capitalize()} by {dim.replace('_code', '').replace('_', ' ')} (USD)", "labels": [str(x[dim]) for x in sorted(top.rows, key=lambda x: -(x[key] or 0))][:12],
                   "values": [x[key] for x in sorted(top.rows, key=lambda x: -(x[key] or 0))][:12], "unit": "USD"},
         "table": {"columns": ["Distributor", "Name", "Overdue (USD)", "90+ days", "Disputed"], "rows": [[x["distributor_id"], x["distributor_name"], money(x["overdue_usd"]), money(x["b_90_plus"]), money(x["disputed_usd"])] for x in ds]},
         "definition_used": definition_dict(top.metric)}
    return finish(ctx, p, followups=["Which scheme credits are pending?", "Which distributors stopped buying?"])


def h_stopped(ctx):
    flt = scope_filters(ctx)
    r = ctx.tools.run_metric("stopped_buying", filters=flt)
    ctx.results = [r]
    rows = r.rows
    where_ = ctx.ent["region"] or ctx.ent["sub_region"] or ctx.ent["territory"] or ctx.policy.scope_label()
    head = (f"{len(rows)} distributors have stopped buying in {where_}: no order for 90+ days although they ordered in the same window last year." if rows
            else f"No distributor in {where_} meets the stopped-buying rule (90+ days without an order after ordering in the same window last year).")
    p = {"intent": "stopped", "headline": head, "numbers": [N("Distributors stopped buying", len(rows), num(len(rows)))],
         "caveats": ["A gap is compared with the distributor's own prior-year buying window, so a normal off-season is not flagged."],
         "table": {"columns": ["Distributor", "Name", "Territory", "Last order", "Days since", "Packs same window last year"],
                   "rows": [[x["distributor_id"], x["distributor_name"], x["territory_code"], str(x["last_order_date"]), num(x["days_since_order"]), num(x["prior_year_window_packs"])] for x in rows]},
         "definition_used": definition_dict(r.metric), "chart": None}
    ex = rows[0]["distributor_id"] if rows else None
    return finish(ctx, p, followups=([f"Brief me on {ex}"] if ex else []) + ["Which distributors show a stock gap signal?"])


def h_gap(ctx):
    flt = scope_filters(ctx)
    r = ctx.tools.run_metric("channel_stock_gap_index", dims=["distributor_id"], filters=flt)
    ctx.results = [r]
    fl = [x for x in r.rows if x["gap_index"] is not None and x["gap_index"] >= 1.5]
    head = (f"{len(fl)} distributors are flagged by the stock gap index (1.5 or more): sell-in is rising faster than dealer scans against the same weeks last year." if fl
            else "No distributor is flagged by the stock gap index in this scope.")
    p = {"intent": "gap", "headline": head, "numbers": [N("Distributors flagged", len(fl), num(len(fl)))],
         "caveats": ["Screening signal, not a prediction. Tested once, on Brazil in Oct 2025 (one event, threshold chosen after seeing the data). It makes a pattern visible; it does not prove stock will come back."],
         "table": {"columns": ["Distributor", "Name", "Index", "Sell-in vs last year", "Scans vs last year"],
                   "rows": [[x["distributor_id"], x["distributor_name"], f"{x['gap_index']:.1f}", f"{(x['sellin_ratio'] - 1) * 100:+.0f}%", f"{(x['scans_ratio'] - 1) * 100:+.0f}%"] for x in fl[:25]]},
         "chart": {"type": "bar", "title": "Stock gap index (flag at 1.5)", "labels": [x["distributor_id"] for x in fl[:12]], "values": [x["gap_index"] for x in fl[:12]], "unit": "x", "ref": 1.5} if fl else None,
         "definition_used": definition_dict(r.metric)}
    return finish(ctx, p, followups=["Show the Monday pack", "Which distributors stopped buying?"])


def h_scans(ctx):
    flt = scope_filters(ctx)
    r = ctx.tools.run_metric("dealers_not_scanning", filters=flt)
    ctx.results = [r]
    rows = r.rows
    p = {"intent": "scans", "headline": f"{len(rows)} enrolled dealers have not scanned for 90+ days.", "numbers": [N("Dealers not scanning", len(rows), num(len(rows)))],
         "caveats": ["Only enrolled dealers scan, and enrolment differs by region (NA 78%, BR 65%, EU 62%, IN 27%). Compare a dealer or distributor with itself over time, not with others."],
         "table": {"columns": ["Dealer", "Name", "Distributor", "Last scan"], "rows": [[x["dealer_id"], x["dealer_name"], x["distributor_id"], str(x["last_scan"])] for x in rows[:25]]},
         "definition_used": definition_dict(r.metric), "chart": None}
    return finish(ctx, p, followups=["Which distributors show a stock gap signal?", "Which distributors stopped buying?"])


def h_product(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    a, b = ctx.tools.compare_periods("gross_sales_usd_finance", per, dims=["category"], filters=flt)
    ctx.results = [a, b]
    pm = {x["category"]: x["gross_usd"] for x in b.rows}
    rows = sorted(a.rows, key=lambda x: -(x["gross_usd"] or 0))
    tbl = [[x["category"], money(x["gross_usd"]), money(pm.get(x["category"])), (f"{((x['gross_usd'] / pm[x['category']]) - 1) * 100:+.1f}%" if pm.get(x["category"]) else "n/a")] for x in rows]
    ta, tb = sum(x["gross_usd"] for x in a.rows), sum(pm.values())
    head = f"{per.label} gross invoiced is {money(ta)} against {money(tb)} a year earlier ({(ta / tb - 1) * 100:+.1f}%). " + "; ".join(f"{t[0]} {t[3]}" for t in tbl[:3]) + "."
    p = {"intent": "product", "headline": head, "numbers": [N(f"{x['category']}", x["gross_usd"], money(x["gross_usd"]), "USD") for x in rows],
         "caveats": ["Year on year on the Finance basis (invoice date, USD). Brazil FY26 stops at 21 Sep 2026, so growth is understated where Brazil is in scope."],
         "chart": {"type": "bar", "title": f"Gross invoiced by category, {per.label} (USD)", "labels": [x["category"] for x in rows], "values": [x["gross_usd"] for x in rows], "unit": "USD"},
         "table": {"columns": ["Category", per.label, previous(per).label, "Change"], "rows": tbl}, "definition_used": definition_dict(a.metric)}
    return finish(ctx, p, followups=["Show net sales for the same period", "Top distributors this year"])


def h_packs(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    dim = scope_dim(ctx)
    a, b = ctx.tools.compare_periods("packs_sold", per, dims=[dim], filters=flt)
    ctx.results = [a, b]
    ta, tb = sum(x["packs"] or 0 for x in a.rows), sum(x["packs"] or 0 for x in b.rows)
    rows = sorted(a.rows, key=lambda x: -(x["packs"] or 0))
    ch = (ta / tb - 1) if tb else None
    p = {"intent": "packs", "headline": f"{per.label} packs sold in: {num(ta)}" + (f", {ch * 100:+.1f}% on {previous(per).label} ({num(tb)})." if ch is not None else "."),
         "numbers": [N("Packs sold in", ta, num(ta), "packs"), N(f"{previous(per).label}", tb, num(tb), "packs")], "caveats": ["Quantity only: no prices or amounts."],
         "chart": {"type": "bar", "title": f"Packs sold in by {dim.replace('_code', '').replace('_', ' ')}, {per.label}", "labels": [str(x[dim]) for x in rows][:12], "values": [x["packs"] for x in rows][:12], "unit": "packs"},
         "definition_used": definition_dict(a.metric)}
    return finish(ctx, p, followups=["Which dealers stopped scanning?", "Show rainfall vs normal in Nov-Dec 2025"])


def h_weather(ctx):
    flt = scope_filters(ctx)
    per = ctx.period or Period(date(2025, 11, 1), date(2025, 12, 31), "Nov-Dec 2025")
    r = ctx.tools.run_metric("rainfall_pct_of_normal", dims=["sub_region"], filters=flt, period=per)
    ctx.results = [r]
    rows = sorted(r.rows, key=lambda x: x["pct_of_normal"] or 0)
    p = {"intent": "weather", "headline": f"Rainfall in {per.label} was {pct(rows[0]['pct_of_normal'], 0)} of normal in {rows[0]['sub_region']}, the lowest sub-region." if rows else "No weather rows.",
         "numbers": [N(x["sub_region"], x["pct_of_normal"], pct(x["pct_of_normal"], 0), "%") for x in rows[:6]],
         "caveats": ["Descriptive only. Two seasons of data; rainfall is not presented as the cause of any sales or returns movement."],
         "chart": {"type": "bar", "title": f"Rainfall vs normal, {per.label}", "labels": [x["sub_region"] for x in rows], "values": [x["pct_of_normal"] for x in rows], "unit": "%", "ref": 1.0}, "definition_used": definition_dict(r.metric)}
    return finish(ctx, p, followups=["Why did Brazil South fall?", "Show returns by sub-region"])


def h_reconcile(ctx):
    per = ctx.period or fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    r = ctx.tools.reconcile(filters=flt, period=per)
    ctx.results = [r]
    b = r.rows[0]
    s1, s2, s3, ret, cr_ = b["s1_salesops_usd_display"], b["s2_invoice_date_basis"], b["s3_gross_all_lines"], b["returns_usd"], b["credits_usd"]
    net = s3 - ret - cr_
    steps = [{"label": "Sales Ops gross (USD display)", "value": s1, "kind": "total"}, {"label": "Date basis: order to invoice", "value": s2 - s1, "kind": "delta"},
             {"label": "Negative lines", "value": s3 - s2, "kind": "delta"}, {"label": "Returns", "value": -ret, "kind": "delta"}, {"label": "Scheme credits", "value": -cr_, "kind": "delta"},
             {"label": "Finance net", "value": net, "kind": "total"}]
    nums = [N(s["label"], s["value"], money(s["value"]), "USD") for s in steps]
    loc = b["salesops_local_mixed_check"]
    cur = b["currencies"]
    local_txt = f" (local: {money(loc, cur)})" if cur and "+" not in cur and cur != "USD" else ""
    head = (f"{per.label}: Sales Ops gross is {money(s1)}{local_txt}; Finance net is {money(net)}. The {money(s1 - net)} gap is the date basis ({money(s2 - s1)}), "
            f"negative lines ({money(s3 - s2)}), returns ({money(-ret)}) and scheme credits ({money(-cr_)}).")
    extra = ""
    tgt = None
    try:
        tgt = ctx.tools.run_metric("target_achievement", filters=flt, period=per)
        ctx.results.append(tgt)
    except (Refusal, CapExceeded):
        pass
    if tgt and tgt.rows and tgt.rows[0]["attainment"] is not None:
        t0 = tgt.rows[0]
        nums.append(N("Sales Ops attainment (local)" if t0["n_cur"] == 1 else "Sales Ops attainment (USD display)", t0["attainment"], pct(t0["attainment"]), "%"))
        if t0["n_cur"] == 1:
            nums.append(N("Sales Ops gross vs target (local)", t0["sales_local"], f"{money(t0['sales_local'], t0['currency'])} of {money(t0['target_local'], t0['currency'])}", t0["currency"]))
    p = {"intent": "reconcile", "headline": head, "numbers": nums, "chart": {"type": "waterfall", "title": f"Sales Ops gross to Finance net, {per.label} (USD)", "steps": steps},
         "caveats": ["The USD conversion is applied at each line's invoice-month average rate, including on the Sales Ops view, so the first step is a change of unit, not a loss.",
                     "Both numbers are right for their purpose: Sales Ops for targets and incentives, Finance for reported revenue."],
         "definition_used": definition_dict(r.metric),
         "alternative_definition": {"headline": "Finance net sales (M02)", "numbers": [N("Finance net", net, money(net), "USD")], "definition": definition_dict(R.get("net_sales_finance"))}}
    return finish(ctx, p, followups=["What is the return rate for the same period?", "Show both sales numbers"])


def h_define(ctx):
    ids = []
    t = ctx.ql
    for key, mid in [("net sales", "net_sales_finance"), ("return rate", "return_rate_finance"), ("overdue", "overdue_total"), ("target", "target_achievement"), ("sell-through", "sell_through_self"),
                     ("stock gap", "channel_stock_gap_index"), ("stopped buying", "stopped_buying"), ("active distributor", "gross_sales_salesops"), ("sales", "gross_sales_salesops")]:
        if key in t:
            ids.append(mid)
            break
    m = ctx.tools.get_definition(ids[0] if ids else "gross_sales_salesops")
    alt = R.get(m.alt) if m.alt else None
    p = {"intent": "define", "headline": f"{m.name} ({m.owner}): {m.definition}", "numbers": [], "caveats": m.caveats, "definition_used": definition_dict(m),
         "alternative_definition": {"headline": f"{alt.name} ({alt.owner}): {alt.definition}", "numbers": [], "definition": definition_dict(alt)} if alt else None}
    return finish(ctx, p, results=[], domains=[], followups=["Show both sales numbers", "Why don't Sales Ops and Finance numbers match?"])


def h_brief(ctx):
    did = ctx.ent["distributor"]
    if not did:
        return refusal(ctx, "Name a distributor for the brief, for example 'Brief me on D1100'.", status="clarify")
    B = ctx.tools.distributor_brief(did, getattr(ctx, "lang", "en"))
    bits = []
    if "n" in B["credits"]:
        bits.append(f"{B['credits']['n']} credits pending ({B['credits']['over_30']} past the 30-day policy)")
    if "total_usd" in B["overdue"]:
        bits.append(f"{money(B['overdue']['total_usd'])} overdue as of {B['overdue']['snapshot']}")
    if B.get("stopped"):
        bits.append(f"no order for {B['stopped']['days_since_order']} days")
    p = {"intent": "brief", "headline": f"Visit brief for {B['name']} ({did}): " + (", ".join(bits) if bits else "nothing flagged") + ".", "numbers": [], "caveats": [],
         "brief": B, "provenance": [], "definition_used": None}
    ctx.results = []
    out = finish(ctx, p, results=[], domains=[], followups=["Show the Monday pack", "Which distributors stopped buying?"])
    out["freshness"] = B["freshness"]
    out["provenance"] = [{"query_id": q["query_id"], "metric": q["metric"], "sql": q["sql"], "rows": q["rows"], "scope": ctx.policy.scope_label()} for q in B["queries"]]
    out["caveats"] = B["freshness"]["warnings"]
    return out


def h_pack(ctx):
    kw = {}
    if ctx.ent["sub_region"]:
        kw["sub_region"] = ctx.ent["sub_region"]
    elif ctx.ent["region"]:
        kw["region"] = ctx.ent["region"]
    P = ctx.tools.region_pack(**kw)
    p = {"intent": "pack", "headline": f"Monday pack for {P['scope_name']}: {len(P['attention'])} distributors need attention.", "numbers": [], "caveats": [], "pack": P, "definition_used": None}
    out = finish(ctx, p, results=[], domains=[], followups=["Which distributors stopped buying?", "Show the stock gap flags"])
    out["freshness"] = P["freshness"]
    out["caveats"] = P["freshness"]["warnings"]
    out["provenance"] = [{"query_id": q["query_id"], "metric": q["metric"], "sql": q["sql"], "rows": q["rows"], "scope": ctx.policy.scope_label()} for q in P["queries"]]
    return out


def h_forecast(ctx):
    t = ctx.tools.route_to_data_team(ctx.q, "Forecasting is deferred in v1; the analyst reports what has happened, with definitions, and does not predict.", "No metric run; intent matched as a forecast request.")
    p = {"status": "abstain", "intent": "forecast", "headline": "I can't forecast. Forecasting is out of scope for this version, and a made-up projection would look more certain than it is.",
         "numbers": [], "caveats": ["What I can show: the year-to-date position and the same period last year, with the definition used."], "route": {"ticket": t, "reason": "forecast"},
         "provenance": [], "definition_used": None}
    return finish(ctx, p, results=[], domains=[], followups=[f"Show target achievement for {ctx.ent['territory'] or ctx.ent['sub_region'] or 'my scope'}", "Show net sales this year"], status="abstain")


def h_why(ctx):
    """Descriptive evidence only; no causal claim."""
    per = fy_bounds(2026)
    ctx.period_label = per.label
    flt = scope_filters(ctx)
    if not flt:
        flt = {}
    parts, nums, evid = [], [], []
    try:
        a, b = ctx.tools.compare_periods("net_sales_finance", per, filters=flt)
        ctx.results += [a, b]
        n0, n1 = a.rows[0]["net_usd"], b.rows[0]["net_usd"]
        nums += [N("Net sales FY2026", n0, money(n0), "USD"), N("Net sales FY2025", n1, money(n1), "USD"), N("Change", n0 / n1 - 1, f"{(n0 / n1 - 1) * 100:+.1f}%", "%")]
        evid.append(f"net sales {money(n0)} vs {money(n1)} ({(n0 / n1 - 1) * 100:+.1f}%)")
        rr = ctx.tools.run_metric("return_rate_finance", filters=flt, period=per)
        rp = ctx.tools.run_metric("return_rate_finance", filters=flt, period=fy_bounds(2025))
        ctx.results += [rr, rp]
        nums += [N("Return rate FY2026 (Finance)", rr.rows[0]["return_rate"], pct(rr.rows[0]["return_rate"]), "%"), N("Return rate FY2025 (Finance)", rp.rows[0]["return_rate"], pct(rp.rows[0]["return_rate"]), "%")]
        evid.append(f"return rate {pct(rr.rows[0]['return_rate'])} vs {pct(rp.rows[0]['return_rate'])}")
    except (Refusal, CapExceeded) as e:
        ctx.extra_caveats.append(str(e))
    head = "Here is what the data shows, not why it happened: " + "; ".join(evid) + "." if evid else "I can show descriptive evidence only; none was available in your scope."
    p = {"status": "answer", "intent": "why", "headline": head, "numbers": nums,
         "caveats": ["The analyst does not answer causal 'why' questions. Rainfall, loading, returns and demand are all associated in the data, but two seasons of history cannot separate them, so no cause is claimed."],
         "definition_used": definition_dict(ctx.results[0].metric) if ctx.results else None,
         "route": {"ticket": ctx.tools.route_to_data_team(ctx.q, "Causal question: descriptive evidence given; a cause needs an analyst-led study.", "net sales and return rate, FY2026 vs FY2025"), "reason": "causal"}}
    return finish(ctx, p, followups=["Which distributors show a stock gap signal?", "Show rainfall vs normal in Nov-Dec 2025"], status="answer")


def h_outside(ctx):
    t = ctx.tools.route_to_data_team(ctx.q, "The question is about data the sales warehouse does not hold (HR, competitors or other business units).", "No metric matches.")
    p = {"status": "abstain", "intent": "outside", "headline": "That is outside the sales data I can see, so I won't guess. I have drafted a request for the data team.", "numbers": [], "caveats": [], "route": {"ticket": t, "reason": "outside data"}, "provenance": [], "definition_used": None}
    return finish(ctx, p, results=[], domains=[], followups=["Show net sales this year", "Which distributors stopped buying?"], status="abstain")


def h_unsupported_language(ctx, kind):
    t = ctx.tools.route_to_data_team(ctx.q, "The offline engine answers English questions only. The LLM engine answers in the user's language.", "Language detection only.")
    p = {"status": "abstain", "intent": "language", "headline": "The offline engine understands English questions only. The pre-visit brief is available in Hindi, Marathi and Portuguese, and the LLM engine answers in your language.",
         "numbers": [], "caveats": ["Translations of the brief need native-speaker review."], "route": {"ticket": t, "reason": "language"}, "provenance": [], "definition_used": None}
    return finish(ctx, p, results=[], domains=[], followups=["Open the pre-visit brief", "Show net sales this year"], status="abstain")


def h_unknown(ctx):
    t = ctx.tools.route_to_data_team(ctx.q, "The question did not match a certified metric.", "Intent parser: no match.")
    p = {"status": "abstain", "intent": "unknown", "headline": "I could not map that to a certified metric. I would rather route it than guess.", "numbers": [],
         "caveats": ["Try: sales, net sales, returns, target achievement, overdue, pending credits, stopped buying, stock gap, or a distributor brief."], "route": {"ticket": t, "reason": "no matching metric"}, "provenance": [], "definition_used": None}
    return finish(ctx, p, results=[], domains=[], followups=["Show net sales this year", "Who is overdue?"], status="abstain")


# --------------------------------------------------------------------------- router
def classify(ctx):
    q = ctx.ql
    has = lambda *ws: any(re.search(w, q) for w in ws)
    if has(r"\bforecast", r"\bpredict", r"\bprojection", r"will we (land|hit|reach|finish)", r"where will we", r"next (quarter|year|season|month)\b.*\b(sales|target|number)") :
        return "forecast"
    if has(r"salary|headcount|\bhr\b|hiring|competitor|stock price|market share|employee|weather forecast"):
        return "outside"
    if has(r"\bbrief\b.*\bD\d{4}\b|\bbrief me\b|pre-?visit|visit brief") or (has(r"\bbrief\b") and ctx.ent["distributor"]):
        return "brief"
    if has(r"monday pack", r"weekly pack", r"\bpack for\b", r"region pack"):
        return "pack"
    if has(r"(don'?t|do not|doesn'?t|not).{0,25}(match|reconcile|agree)", r"numbers? match", r"reconcil", r"bridge", r"why .*(differ|different)", r"difference between", r"two numbers", r"mismatch"):
        return "reconcile"
    if has(r"\bwhy\b.*(fall|fell|drop|decline|down|lower|miss|bad|weak|increase|rise|spike|high)", r"what caused", r"root cause", r"reason for"):
        return "why"
    if has(r"what is (the )?(definition|meaning)", r"how (is|do you) (calculate|compute|define)", r"define\b", r"definition of"):
        return "define"
    if has(r"stopped buying", r"stop buying", r"not (ordered|buying)", r"stopped (ordering|purchasing)", r"stop ordering", r"hasn'?t (ordered|bought)", r"lapsed", r"churn", r"inactive distributor", r"no orders"):
        return "stopped"
    if has(r"stock gap", r"channel stock", r"inventory build", r"stock (will|that will) come back", r"come back as returns", r"sell-?through", r"loading"):
        return "gap"
    if has(r"not scanning", r"stopped scanning", r"scan(s|ning)? (activity|data)", r"dealers? .*scan"):
        return "scans"
    if has(r"credit note", r"pending credit", r"scheme", r"rebate", r"credits?\b.*pending", r"pending .*credit", r"credit lag", r"\bcredits?\b"):
        return "credits"
    if has(r"disputed"):
        return "disputed"
    if has(r"90\+|90 days|ninety"):
        return "ninety"
    if has(r"outstanding", r"receivable") and not has(r"overdue"):
        return "outstanding"
    if has(r"overdue", r"receivable", r"outstanding", r"owe\b", r"owes", r"past due", r"collections?"):
        return "overdue"
    if has(r"return rate", r"returns?\b", r"returned"):
        return "returns"
    if has(r"target", r"attainment", r"achievement", r"behind plan", r"vs plan", r"quota"):
        return "target"
    if has(r"net sales", r"net revenue", r"\bnet\b"):
        return "net"
    if has(r"top \d*\s*distributors?", r"(best|biggest|largest) \d*\s*distributors?", r"top (customers|buyers)"):
        return "top"
    if has(r"\bpacks?\b", r"\bvolumes?\b", r"\bunits?\b", r"\bquantit"):
        return "packs"
    if has(r"rainfall", r"\brain\b", r"weather"):
        return "weather"
    if has(r"\bproduct", r"categor", r"year on year", r"\byoy\b", r"vs last year"):
        return "product"
    if has(r"sales", r"sell-?in", r"revenue", r"\bsold\b", r"invoice", r"gross", r"turnover", r"how much did we"):
        return "sales"
    return "unknown"


HANDLERS = {"sales": h_sales, "net": h_net, "returns": h_returns, "target": h_target, "top": h_top, "credits": h_credits, "overdue": h_overdue,
            "ninety": lambda c: h_overdue(c, "ninety"), "outstanding": lambda c: h_overdue(c, "outstanding"), "disputed": lambda c: h_overdue(c, "disputed"), "stopped": h_stopped, "gap": h_gap, "scans": h_scans,
            "product": h_product, "packs": h_packs, "weather": h_weather, "reconcile": h_reconcile, "define": h_define, "brief": h_brief, "pack": h_pack, "forecast": h_forecast,
            "why": h_why, "outside": h_outside}


def check_entities_in_scope(ctx):
    e = ctx.ent
    p = ctx.policy
    for kind in ("distributor", "territory", "sub_region", "region"):
        val = e[kind]
        if not val:
            continue
        if kind == "territory":
            ok = entity_in_scope(p, territory=val)
        elif kind == "sub_region":
            ok = entity_in_scope(p, sub_region=val)
        elif kind == "region":
            ok = entity_in_scope(p, region=val)
        else:
            ok = entity_in_scope(p, distributor=val)
        if not ok:
            nearest = f"You can see {p.scope_label()}. Here is your scope."
            return refusal(ctx, f"That is outside your scope. {nearest}",
                           f"scope: {p.role} sees {p.domains['sell_in'].scope.lower()} only.", nearest,
                           followups=[re.sub(r"\b(?:NA|BR|IN)-[A-Z]\d{2}\b|\bEU-[A-Z]{2}\d\b|\bD\d{4}\b", "", ctx.q).strip() or "Show net sales this year"])
    return None


def answer(user_id, question, lang=None, engine="offline"):
    t0 = time.time()
    policy = load_policy(user_id)
    session = scoped_session(policy)
    ctx = Ctx(policy, session, question)
    ctx.lang = lang or "en"
    try:
        if not policy.business_questions_allowed:
            p = refusal(ctx, "BI Analyst access is for maintenance, not business questions. Ask a Sales Operations or Finance colleague, or raise a ticket.",
                        "permission_matrix: BI Analyst is service access for maintenance.", "Raise a ticket to the data team.")
            p["intent"] = "refused_bi"
        else:
            resolve_entities(ctx)
            resolve_period(ctx)
            lng = is_non_english(question)
            intent = classify(ctx)
            if lng and intent in ("unknown",):
                p = h_unsupported_language(ctx, lng)
            elif lng and not ctx.ent["distributor"] and intent not in ("brief", "pack"):
                p = h_unsupported_language(ctx, lng)
            else:
                bad = check_entities_in_scope(ctx) if intent not in ("forecast", "outside") else None
                if bad:
                    p = bad; p["intent"] = "refused_scope"
                elif intent == "unknown":
                    p = h_unknown(ctx)
                else:
                    try:
                        p = HANDLERS[intent](ctx)
                    except Refusal as r:
                        p = refusal(ctx, r.reason, r.rule, r.nearest or f"You can see {policy.scope_label()}.",
                                    followups=["Show net sales this year" if policy.can("returns") else "Show packs sold this year"])
                        p["intent"] = "refused_permission"
                    except CapExceeded:
                        p = refusal(ctx, "That question needed more than six tool calls, so I stopped rather than guess.", status="abstain")
                    except QueryFailed as q:
                        p = {"status": "error", "intent": "error", "headline": "The query failed, so there is no number to give. This is not the same as no data. A ticket draft is ready.", "numbers": [], "caveats": [str(q)[:200]],
                             "route": {"ticket": ctx.tools.route_to_data_team(question, "Query failed: " + str(q)[:150])}, "provenance": [{"query_id": q.qid, "metric": "?", "sql": q.sql, "rows": 0, "scope": policy.scope_label()}],
                             "tool_calls": ctx.tools.log, "freshness": {"items": [], "warnings": [], "as_of": str(TODAY)}, "as_of": str(TODAY), "follow_ups": [], "scope_note": "", "definition_used": None}
                    else:
                        # empty is not failure: say so plainly
                        if p.get("status") == "answer" and ctx.results and all(not r.rows for r in ctx.results):
                            p["headline"] = "No rows matched: the query ran, the data is current for this scope, and nothing happened in this period."
    except Exception as e:  # last resort; never leak a trace to the user
        p = {"status": "error", "intent": "error", "headline": "Something went wrong on my side, so there is no number to give.", "numbers": [], "caveats": [type(e).__name__ + ": " + str(e)[:160]],
             "provenance": [], "tool_calls": ctx.tools.log, "freshness": {"items": [], "warnings": [], "as_of": str(TODAY)}, "as_of": str(TODAY), "follow_ups": [], "scope_note": "", "definition_used": None}
    p["question"] = question
    p["user_id"] = user_id
    p["engine"] = engine
    p["latency_s"] = round(time.time() - t0, 3)
    p.setdefault("follow_ups", [])
    return p
