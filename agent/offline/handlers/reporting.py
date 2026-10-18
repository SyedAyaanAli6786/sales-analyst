"""Handlers that explain or package numbers: the Sales Ops to Finance bridge, definitions, rainfall, and the two printable pages."""

from __future__ import annotations

from datetime import date

from agent.fmt import money, pct
from agent.offline.context import Ctx
from agent.offline.payload import N, bar_chart, definition_dict, finish, provenance_entry, refusal, scope_filters
from agent.tools import CapExceeded
from metrics import registry as R
from metrics.periods import Period
from metrics.registry import Refusal

# Phrase in the question -> metric to define. First match wins, so specific phrases come before "sales".
_DEFINABLE = [
    ("net sales", "net_sales_finance"), ("return rate", "return_rate_finance"), ("overdue", "overdue_total"),
    ("target", "target_achievement"), ("sell-through", "sell_through_self"), ("stock gap", "channel_stock_gap_index"),
    ("stopped buying", "stopped_buying"), ("active distributor", "gross_sales_salesops"), ("sales", "gross_sales_salesops"),
]  # fmt: skip
_DEFAULT_WEATHER_PERIOD = Period(
    date(2025, 11, 1), date(2025, 12, 31), "Nov-Dec 2025"
)  # the season the Brazil returns event follows


def _bridge_steps(b: dict) -> list:
    """Waterfall steps from Sales Ops gross to Finance net. `b` is the one row of the bridge metric."""
    ops_gross, invoice_basis, all_lines = b["s1_salesops_usd_display"], b["s2_invoice_date_basis"], b["s3_gross_all_lines"]
    return [
        {"label": "Sales Ops gross (USD display)", "value": ops_gross, "kind": "total"},
        {"label": "Date basis: order to invoice", "value": invoice_basis - ops_gross, "kind": "delta"},
        {"label": "Negative lines", "value": all_lines - invoice_basis, "kind": "delta"},
        {"label": "Returns", "value": -b["returns_usd"], "kind": "delta"},
        {"label": "Scheme credits", "value": -b["credits_usd"], "kind": "delta"},
        {"label": "Finance net", "value": all_lines - b["returns_usd"] - b["credits_usd"], "kind": "total"},
    ]  # fmt: skip


def _attainment_numbers(attainment) -> list:
    """Sales Ops attainment (and gross vs target in local currency when there is one currency), if targets are available."""
    if not (attainment and attainment.rows and attainment.rows[0]["attainment"] is not None):
        return []
    t = attainment.rows[0]
    single_currency = t["n_cur"] == 1
    label = "Sales Ops attainment (local)" if single_currency else "Sales Ops attainment (USD display)"
    numbers = [N(label, t["attainment"], pct(t["attainment"]), "%")]
    if single_currency:
        shown = f"{money(t['sales_local'], t['currency'])} of {money(t['target_local'], t['currency'])}"
        numbers.append(N("Sales Ops gross vs target (local)", t["sales_local"], shown, t["currency"]))
    return numbers


def reconcile(ctx: Ctx) -> dict:
    """The bridge from Sales Ops gross to Finance net, one step per reason the two numbers differ."""
    per = ctx.use_period()
    filters = scope_filters(ctx)
    bridge = ctx.tools.reconcile(filters=filters, period=per)
    ctx.results = [bridge]
    b = bridge.rows[0]
    steps = _bridge_steps(b)
    ops_gross, finance_net = steps[0]["value"], steps[-1]["value"]
    date_basis, negative_lines = steps[1]["value"], steps[2]["value"]
    currencies = b["currencies"]
    local_txt = (
        f" (local: {money(b['salesops_local_mixed_check'], currencies)})"
        if currencies and "+" not in currencies and currencies != "USD"
        else ""
    )
    headline = (
        f"{per.label}: Sales Ops gross is {money(ops_gross)}{local_txt}; Finance net is {money(finance_net)}. "
        f"The {money(ops_gross - finance_net)} gap is the date basis ({money(date_basis)}), "
        f"negative lines ({money(negative_lines)}), returns ({money(steps[3]['value'])}) and scheme credits ({money(steps[4]['value'])})."
    )
    attainment = None
    try:
        attainment = ctx.tools.run_metric("target_achievement", filters=filters, period=per)
        ctx.results.append(attainment)
    except (Refusal, CapExceeded):
        pass  # roles without targets still get the bridge
    payload = {
        "intent": "reconcile", "headline": headline,
        "numbers": [N(s["label"], s["value"], money(s["value"]), "USD") for s in steps] + _attainment_numbers(attainment),
        "chart": {"type": "waterfall", "title": f"Sales Ops gross to Finance net, {per.label} (USD)", "steps": steps},
        "caveats": [
            "The USD conversion is applied at each line's invoice-month average rate, including on the Sales Ops view, so the first step is a change of unit, not a loss.",
            "Both numbers are right for their purpose: Sales Ops for targets and incentives, Finance for reported revenue.",
        ],
        "definition_used": definition_dict(bridge.metric),
        "alternative_definition": {
            "headline": "Finance net sales (M02)",
            "numbers": [N("Finance net", finance_net, money(finance_net), "USD")],
            "definition": definition_dict(R.get("net_sales_finance")),
        },
    }  # fmt: skip
    return finish(ctx, payload, followups=["What is the return rate for the same period?", "Show both sales numbers"])


def define(ctx: Ctx) -> dict:
    metric_id = next((mid for phrase, mid in _DEFINABLE if phrase in ctx.ql), "gross_sales_salesops")
    metric = ctx.tools.get_definition(metric_id)
    other = R.get(metric.alt) if metric.alt else None
    payload = {
        "intent": "define", "headline": f"{metric.name} ({metric.owner}): {metric.definition}", "numbers": [], "caveats": metric.caveats,
        "definition_used": definition_dict(metric),
        "alternative_definition": {"headline": f"{other.name} ({other.owner}): {other.definition}", "numbers": [], "definition": definition_dict(other)} if other else None,
    }  # fmt: skip
    return finish(
        ctx,
        payload,
        results=[],
        domains=[],
        followups=["Show both sales numbers", "Why don't Sales Ops and Finance numbers match?"],
    )


def weather(ctx: Ctx) -> dict:
    per = ctx.use_period(_DEFAULT_WEATHER_PERIOD)
    result = ctx.tools.run_metric("rainfall_pct_of_normal", dims=["sub_region"], filters=scope_filters(ctx), period=per)
    ctx.results = [result]
    rows = sorted(result.rows, key=lambda x: x["pct_of_normal"] or 0)
    headline = (
        f"Rainfall in {per.label} was {pct(rows[0]['pct_of_normal'], 0)} of normal in {rows[0]['sub_region']}, the lowest sub-region."
        if rows
        else "No weather rows."
    )
    payload = {
        "intent": "weather", "headline": headline,
        "numbers": [N(x["sub_region"], x["pct_of_normal"], pct(x["pct_of_normal"], 0), "%") for x in rows[:6]],
        "caveats": ["Descriptive only. Two seasons of data; rainfall is not presented as the cause of any sales or returns movement."],
        "chart": bar_chart(f"Rainfall vs normal, {per.label}", rows, "sub_region", "pct_of_normal", "%", limit=len(rows), ref=1.0),
        "definition_used": definition_dict(result.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Why did Brazil South fall?", "Show returns by sub-region"])


def _page(ctx: Ctx, intent: str, headline: str, key: str, page: dict, followups: list) -> dict:
    """Wrap a prebuilt page (brief or pack) in the answer payload; its own freshness and queries replace the generic ones."""
    payload = {
        "intent": intent,
        "headline": headline,
        "numbers": [],
        "caveats": [],
        key: page,
        "provenance": [],
        "definition_used": None,
    }
    ctx.results = []
    out = finish(ctx, payload, results=[], domains=[], followups=followups)
    out["freshness"] = page["freshness"]
    out["caveats"] = page["freshness"]["warnings"]
    out["provenance"] = [provenance_entry(q, ctx.policy.scope_label()) for q in page["queries"]]
    return out


def brief(ctx: Ctx) -> dict:
    distributor = ctx.ent.distributor
    if not distributor:
        return refusal(ctx, "Name a distributor for the brief, for example 'Brief me on D1100'.", status="clarify")
    b = ctx.tools.distributor_brief(distributor, ctx.lang)
    bits = []
    if "n" in b["credits"]:
        bits.append(f"{b['credits']['n']} credits pending ({b['credits']['over_30']} past the 30-day policy)")
    if "total_usd" in b["overdue"]:
        bits.append(f"{money(b['overdue']['total_usd'])} overdue as of {b['overdue']['snapshot']}")
    if b.get("stopped"):
        bits.append(f"no order for {b['stopped']['days_since_order']} days")
    headline = f"Visit brief for {b['name']} ({distributor}): " + (", ".join(bits) if bits else "nothing flagged") + "."
    return _page(ctx, "brief", headline, "brief", b, ["Show the Monday pack", "Which distributors stopped buying?"])


def pack(ctx: Ctx) -> dict:
    kwargs = {}
    if ctx.ent.sub_region:
        kwargs["sub_region"] = ctx.ent.sub_region
    elif ctx.ent.region:
        kwargs["region"] = ctx.ent.region
    p = ctx.tools.region_pack(**kwargs)
    headline = f"Monday pack for {p['scope_name']}: {len(p['attention'])} distributors need attention."
    return _page(ctx, "pack", headline, "pack", p, ["Which distributors stopped buying?", "Show the stock gap flags"])
