"""Handlers for sales questions: gross (both definitions), net, targets, top distributors, product mix and packs."""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent.fmt import money, num, pct
from agent.offline.context import Ctx
from agent.offline.payload import N, bar_chart, definition_dict, dim_label, finish, scope_dim, scope_filters, total
from metrics.periods import previous
from metrics.registry import Refusal

MAX_TOP = 25
DEFAULT_TOP = 10


def _scope_name(ctx: Ctx) -> str:
    return ctx.ent.narrowest() or ctx.policy.scope_label()


def _by_gross_desc(rows: list) -> list:
    return sorted(rows, key=lambda r: -(r["gross_usd"] or 0))


def _join_sales_rows(dim: str, salesops: list, finance: list, net: list) -> list:
    """One table row per `dim` value: Sales Ops gross, Finance gross, Finance net."""
    by_key: dict = {}

    def entry(key):
        return by_key.setdefault(key, {"so": 0, "fin": 0, "net": None})

    for r in salesops:
        entry(r[dim])["so"] += r["gross_usd_display"] or 0
    for r in finance:
        entry(r[dim])["fin"] = r["gross_usd"] or 0
    for r in net:
        entry(r[dim])["net"] = r["net_usd"]
    ordered = sorted(by_key.items(), key=lambda kv: -kv[1]["fin"])
    return [[k, money(v["so"]), money(v["fin"]), money(v["net"]) if v["net"] is not None else "n/a"] for k, v in ordered]


@dataclass
class SalesTotals:
    """The same sales question answered on each team's basis."""

    finance_usd: float
    ops_usd: float
    ops_local: dict  # currency -> Sales Ops gross in that currency
    net_usd: float | None  # None when the role may not see net sales

    @property
    def currencies(self) -> list:
        return sorted(self.ops_local)

    @property
    def mixed_sum(self) -> float | None:
        """What a plain sum of local amounts would show: only meaningful (and only computed) when currencies are mixed."""
        return sum(self.ops_local.values()) if len(self.ops_local) > 1 else None


def _totals(finance, salesops, net) -> SalesTotals:
    ops_local: dict = {}
    for r in salesops.rows:
        ops_local[r["currency"]] = ops_local.get(r["currency"], 0) + (r["gross_local"] or 0)
    return SalesTotals(
        finance_usd=total(finance.rows, "gross_usd"),
        ops_usd=total(salesops.rows, "gross_usd_display"),
        ops_local=ops_local,
        net_usd=total(net.rows, "net_usd") if net else None,
    )


def _sales_numbers(t: SalesTotals) -> list:
    numbers = [
        N("Gross invoiced, Finance basis (USD)", t.finance_usd, money(t.finance_usd), "USD"),
        N("Gross sales, Sales Ops basis (converted to USD for display)", t.ops_usd, money(t.ops_usd), "USD"),
    ]
    if t.net_usd is not None:
        numbers.append(N("Net sales, Finance", t.net_usd, money(t.net_usd), "USD"))
    if len(t.currencies) == 1:
        cur = t.currencies[0]
        numbers.insert(2, N(f"Gross sales, Sales Ops basis (local, {cur})", t.ops_local[cur], money(t.ops_local[cur], cur), cur))
    return numbers


def _sales_caveats(t: SalesTotals) -> list:
    caveats = []
    if t.mixed_sum is not None:
        ratio = t.mixed_sum / t.finance_usd if t.finance_usd else None
        caveats.append(
            f"Adding local-currency amounts across currencies would show {t.mixed_sum / 1e6:,.1f}M, about {ratio:.0f} times the USD figure. "
            "That is how the 2025 bot went wrong; it is never computed here."
        )
    caveats.append(
        "Use Sales Ops for targets and the incentive plan, and Finance for reported revenue. "
        "Both are shown because the two teams have not agreed one definition."
    )
    return caveats


def sales(ctx: Ctx) -> dict:
    """Total sales: Finance and Sales Ops gross side by side (two teams, two definitions), plus Finance net when allowed."""
    per = ctx.use_period()
    filters, dim = scope_filters(ctx), scope_dim(ctx)
    salesops = ctx.tools.run_metric("gross_sales_salesops", dims=[dim], filters=filters, period=per)
    finance = ctx.tools.run_metric("gross_sales_usd_finance", dims=[dim], filters=filters, period=per)
    net = None
    try:
        net = ctx.tools.run_metric("net_sales_finance", dims=[dim], filters=filters, period=per)
    except Refusal as r:
        ctx.extra_caveats.append(f"Net sales not shown: {r.reason}")
    ctx.results = [finance, salesops] + ([net] if net else [])
    t = _totals(finance, salesops, net)

    headline = (
        f"{per.label} gross sales for {ctx.ent.narrowest() or ctx.policy.scope_label()}: {money(t.finance_usd)} on the Finance basis "
        f"(USD, invoice date) and {money(t.ops_usd)} on the Sales Ops basis (order date, converted to USD for display)"
    )
    if net:
        headline += f". Finance net sales are {money(t.net_usd)}"
    headline += "."
    local_txt = f" ({', '.join(money(v, c) for c, v in t.ops_local.items())} in local currency)" if len(t.currencies) <= 3 else ""
    payload = {
        "intent": "sales", "headline": headline, "numbers": _sales_numbers(t), "caveats": _sales_caveats(t),
        "chart": bar_chart(f"Gross invoiced by {dim_label(dim)}, {per.label} (USD, Finance basis)", _by_gross_desc(finance.rows), dim, "gross_usd", "USD"),
        "definition_used": definition_dict(finance.metric),
        "alternative_definition": {
            "headline": f"Sales Ops: {money(t.ops_usd)} converted for display" + local_txt,
            "numbers": [N("Gross sales, Sales Ops (USD display)", t.ops_usd, money(t.ops_usd), "USD")],
            "definition": definition_dict(salesops.metric),
        },
        "table": {
            "columns": [dim, "Sales Ops gross (USD display)", "Finance gross (USD)", "Finance net (USD)"],
            "rows": _join_sales_rows(dim, salesops.rows, finance.rows, net.rows if net else []),
        },
        "bridge_link": {"region": ctx.ent.region, "period": per.label},
    }  # fmt: skip
    return finish(
        ctx,
        payload,
        followups=[
            f"Why don't Sales Ops and Finance numbers match for {per.label}?",
            f"What is the return rate for {per.label}?",
        ],
    )


def net(ctx: Ctx) -> dict:
    per = ctx.use_period()
    filters, dim = scope_filters(ctx), scope_dim(ctx)
    current, prior = ctx.tools.compare_periods("net_sales_finance", per, dims=[dim], filters=filters)
    gross_ops = ctx.tools.run_metric("gross_sales_salesops", dims=["currency"], filters=filters, period=per)
    ctx.results = [current, prior, gross_ops]
    net_usd, prior_net = total(current.rows, "net_usd"), total(prior.rows, "net_usd")
    gross, returns, credits = (total(current.rows, k) for k in ("gross_usd", "returns_usd", "credits_usd"))
    change = (net_usd / prior_net - 1) if prior_net else None
    numbers = [
        N("Net sales", net_usd, money(net_usd), "USD"),
        N("Gross invoiced (Finance)", gross, money(gross), "USD"),
        N("Returns credited", returns, money(returns), "USD"),
        N("Scheme credits accrued", credits, money(credits), "USD"),
    ]
    if change is not None:
        numbers.append(N(f"Change vs {previous(per).label}", change, f"{change * 100:+.1f}%", "%"))
    headline = f"{per.label} net sales are {money(net_usd)} (Finance): {money(gross)} gross, less {money(returns)} returns and {money(credits)} credits"
    headline += f", {change * 100:+.1f}% on the prior year." if change is not None else "."
    by_net = sorted(current.rows, key=lambda r: -r["net_usd"])
    payload = {
        "intent": "net", "headline": headline, "numbers": numbers,
        "caveats": ["Net sales deduct returns and credits; Sales Ops gross sales do not. The two are shown on the sales question."],
        "chart": bar_chart(f"Net sales by {dim_label(dim)}, {per.label} (USD)", by_net, dim, "net_usd", "USD"),
        "alternative_definition": {
            "headline": "Sales Ops gross (not net): local currency by billing currency",
            "numbers": [N(f"Sales Ops gross ({r['currency']})", r["gross_local"], money(r["gross_local"], r["currency"]), r["currency"]) for r in gross_ops.rows],
            "definition": definition_dict(gross_ops.metric),
        },
    }  # fmt: skip
    return finish(
        ctx, payload, followups=[f"Why don't Sales Ops and Finance numbers match for {per.label}?", "Show returns by sub-region"]
    )


def target(ctx: Ctx) -> dict:
    per = ctx.use_period()
    filters = scope_filters(ctx)
    dim = {"region_code": "sub_region", "distributor_id": "territory_code"}.get(scope_dim(ctx), scope_dim(ctx))
    by_dim = ctx.tools.run_metric("target_achievement", dims=[dim], filters=filters, period=per)
    prior = (
        ctx.tools.run_metric("target_achievement", dims=[dim], filters=filters, period=previous(per))
        if per.label.startswith("FY")
        else None
    )
    overall = ctx.tools.run_metric("target_achievement", dims=[], filters=filters, period=per)
    ctx.results = [by_dim] + ([prior] if prior else []) + [overall]

    scope_txt = ctx.ent.narrowest() or ctx.policy.scope_label()
    top = overall.rows[0] if overall.rows else None
    rows = sorted(by_dim.rows, key=lambda x: x["attainment"] if x["attainment"] is not None else 9)
    prior_by_key = {x[dim]: x["attainment"] for x in (prior.rows if prior else [])}
    table = [
        [
            x[dim],
            pct(x["attainment"]),
            pct(prior_by_key.get(x[dim])) if prior else "n/a",
            "converted for display" if x["n_cur"] > 1 else x["currency"],
        ]
        for x in rows
    ]
    lowest = rows[0] if rows else None
    numbers = [N(f"Attainment, {x[dim]}", x["attainment"], pct(x["attainment"]), "%") for x in rows[:4]]
    first_three = ", ".join(f"{x[dim]} {pct(x['attainment'], 0)}" for x in rows[:3])
    headline = f"{per.label} target achievement (Sales Ops basis): {first_three}" + (
        f"; lowest is {lowest[dim]}." if lowest and len(rows) > 3 else "."
    )
    if top and top["attainment"] is not None and len(rows) > 1:
        numbers.insert(0, N(f"Attainment, {scope_txt} (total)", top["attainment"], pct(top["attainment"]), "%"))
        basis = ", currency basis: converted for display" if top["n_cur"] > 1 else f" ({top['currency']}, local)"
        headline = (
            f"{per.label} target achievement (Sales Ops basis) for {scope_txt}: {pct(top['attainment'])}{basis}. "
            f"By {dim_label(dim)}: {first_three}."
        )
    payload = {
        "intent": "target", "headline": headline, "numbers": numbers,
        "caveats": ["Targets are gross sales on the Sales Ops definition; the incentive pays 90% to 130% on this ratio, which rewards loading."],
        "chart": bar_chart(f"Target attainment by {dim_label(dim)}, {per.label}", rows, dim, "attainment", "%", limit=len(rows), ref=1.0),
        "table": {"columns": [dim, per.label, previous(per).label if prior else "Prior year", "Currency basis"], "rows": table},
        "definition_used": definition_dict(by_dim.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Show net sales for the same period", "Which distributors stopped buying?"])


def top_distributors(ctx: Ctx) -> dict:
    per = ctx.use_period()
    n = DEFAULT_TOP
    if m := re.search(r"(?:top|best|biggest|largest) (\d+)", ctx.ql):
        n = min(int(m.group(1)), MAX_TOP)
    result = ctx.tools.run_metric("gross_sales_usd_finance", dims=["distributor_id"], filters=scope_filters(ctx), period=per)
    ctx.results = [result]
    rows = _by_gross_desc(result.rows)[:n]
    everything, shown = total(result.rows, "gross_usd"), total(rows, "gross_usd")
    if rows:
        headline = (
            f"Top {len(rows)} distributors by {per.label} gross invoiced (USD, Finance basis): {rows[0]['distributor_name']} leads with "
            f"{money(rows[0]['gross_usd'])}; together the top {len(rows)} are {pct(shown / everything if everything else None, 0)} of {money(everything)}."
        )
    else:
        headline = "No sales in this scope and period."
    payload = {
        "intent": "top", "headline": headline,
        "numbers": [N(x["distributor_name"], x["gross_usd"], money(x["gross_usd"]), "USD") for x in rows[:5]],
        "caveats": ["Ranked on USD gross (Finance basis) so currencies compare. Targets and incentives use the Sales Ops basis."],
        "chart": bar_chart(f"Top distributors, {per.label} (USD)", rows, "distributor_id", "gross_usd", "USD", limit=len(rows)),
        "table": {"columns": ["Distributor", "Name", "Gross (USD)"], "rows": [[x["distributor_id"], x["distributor_name"], money(x["gross_usd"])] for x in rows]},
        "definition_used": definition_dict(result.metric),
        "alternative_definition": None,
    }  # fmt: skip
    return finish(ctx, payload, followups=["Which distributors stopped buying?", "Who is overdue?"])


def product(ctx: Ctx) -> dict:
    per = ctx.use_period()
    current, prior = ctx.tools.compare_periods("gross_sales_usd_finance", per, dims=["category"], filters=scope_filters(ctx))
    ctx.results = [current, prior]
    prior_by_cat = {x["category"]: x["gross_usd"] for x in prior.rows}
    rows = _by_gross_desc(current.rows)

    def change(x):
        before = prior_by_cat.get(x["category"])
        return f"{(x['gross_usd'] / before - 1) * 100:+.1f}%" if before else "n/a"

    table = [[x["category"], money(x["gross_usd"]), money(prior_by_cat.get(x["category"])), change(x)] for x in rows]
    now, before = total(current.rows, "gross_usd"), sum(prior_by_cat.values())
    headline = (
        f"{per.label} gross invoiced is {money(now)} against {money(before)} a year earlier ({(now / before - 1) * 100:+.1f}%). "
        + "; ".join(f"{t[0]} {t[3]}" for t in table[:3]) + "."
    )  # fmt: skip
    payload = {
        "intent": "product", "headline": headline,
        "numbers": [N(x["category"], x["gross_usd"], money(x["gross_usd"]), "USD") for x in rows],
        "caveats": ["Year on year on the Finance basis (invoice date, USD). Brazil FY26 stops at 21 Sep 2026, so growth is understated where Brazil is in scope."],
        "chart": bar_chart(f"Gross invoiced by category, {per.label} (USD)", rows, "category", "gross_usd", "USD", limit=len(rows)),
        "table": {"columns": ["Category", per.label, previous(per).label, "Change"], "rows": table},
        "definition_used": definition_dict(current.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Show net sales for the same period", "Top distributors this year"])


def packs(ctx: Ctx) -> dict:
    per = ctx.use_period()
    dim = scope_dim(ctx)
    current, prior = ctx.tools.compare_periods("packs_sold", per, dims=[dim], filters=scope_filters(ctx))
    ctx.results = [current, prior]
    now, before = total(current.rows, "packs"), total(prior.rows, "packs")
    change = (now / before - 1) if before else None
    rows = sorted(current.rows, key=lambda x: -(x["packs"] or 0))
    headline = f"{per.label} packs sold in: {num(now)}"
    headline += f", {change * 100:+.1f}% on {previous(per).label} ({num(before)})." if change is not None else "."
    payload = {
        "intent": "packs", "headline": headline,
        "numbers": [N("Packs sold in", now, num(now), "packs"), N(previous(per).label, before, num(before), "packs")],
        "caveats": ["Quantity only: no prices or amounts."],
        "chart": bar_chart(f"Packs sold in by {dim_label(dim)}, {per.label}", rows, dim, "packs", "packs"),
        "definition_used": definition_dict(current.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Which dealers stopped scanning?", "Show rainfall vs normal in Nov-Dec 2025"])
