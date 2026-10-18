"""Handlers for money owed to the company: scheme credits pending, and overdue receivables."""

from __future__ import annotations

from agent.fmt import d, money, num
from agent.offline.context import Ctx
from agent.offline.payload import N, bar_chart, definition_dict, dim_label, finish, scope_dim, scope_filters, total
from metrics.periods import TODAY
from metrics.thresholds import CREDIT_ISSUE_POLICY_DAYS

TOP_DISTRIBUTORS = 10
MAX_TABLE_ROWS = 25

# overdue kind -> (metric, total column, label in the headline, per-distributor ranking column)
_RECEIVABLES = {
    "overdue": ("overdue_total", "overdue_usd", "overdue", "overdue_usd"),
    "ninety": ("overdue_90_plus", "overdue_90_plus_usd", "overdue more than 90 days", "b_90_plus"),
    "disputed": ("disputed_amount", "disputed_usd", "disputed overdue", "disputed_usd"),
    "outstanding": ("receivables_outstanding", "outstanding_usd", "total outstanding receivables", "overdue_usd"),
}


def credits(ctx: Ctx) -> dict:
    filters, dim = scope_filters(ctx), scope_dim(ctx)
    pending = ctx.tools.run_metric("pending_credits", dims=[dim], filters=filters, as_of=TODAY)
    lag = ctx.tools.run_metric("credit_lag_days", dims=["region_code"], filters=filters)
    ctx.results = [pending, lag]
    rows = sorted(pending.rows, key=lambda x: -(x["pending_usd"] or 0))
    count, value = sum(x["credits"] for x in rows), sum(x["pending_usd"] for x in rows)
    late = sum(x["over_30_count"] or 0 for x in rows)
    numbers = [
        N("Credits pending", count, num(count)),
        N("Pending value", value, money(value), "USD"),
        N(f"Pending beyond the {CREDIT_ISSUE_POLICY_DAYS}-day policy", late, num(late)),
    ]
    numbers += [
        N(f"Median lag to issue, {x['region_code']}", x["median_days"], f"{x['median_days']:.0f} days", "days") for x in lag.rows
    ]

    if count:
        headline = f"{num(count)} scheme credits worth {money(value)} are pending; {num(late)} are older than the {CREDIT_ISSUE_POLICY_DAYS}-day issue policy."
    else:
        headline = "No scheme credits are pending in this scope."
    with_lag = [x for x in lag.rows if x.get("median_days") is not None]
    if len(with_lag) == 1:
        headline += f" Credits already issued in this scope took a median {with_lag[0]['median_days']:.0f} days (policy {CREDIT_ISSUE_POLICY_DAYS})."
    elif with_lag:
        slowest = max(with_lag, key=lambda x: x["median_days"])
        headline += f" Median days to issue is highest in {slowest['region_code']} at {slowest['median_days']:.0f} (policy {CREDIT_ISSUE_POLICY_DAYS})."

    table = [
        [x[dim], num(x["credits"]), money(x["pending_usd"]), num(x["over_30_count"]), f"{x['oldest_days']:.0f}"] for x in rows
    ]
    payload = {
        "intent": "credits", "headline": headline, "numbers": numbers,
        "caveats": ["Pending = accrued and not yet issued (or issued after the as-of date). Cancelled credits excluded."],
        "chart": bar_chart(f"Pending credits by {dim_label(dim)} (USD)", rows, dim, "pending_usd", "USD") if rows else None,
        "table": {"columns": [dim, "Credits", "Value (USD)", "Over 30 days", "Oldest (days)"], "rows": table[:MAX_TABLE_ROWS]},
        "definition_used": definition_dict(pending.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Who is overdue?", "How long do credit notes take in India?"])


def overdue(ctx: Ctx, kind: str = "overdue") -> dict:
    """Receivables at the latest month-end snapshot. `kind` is one of overdue, ninety, disputed, outstanding."""
    filters, dim = scope_filters(ctx), scope_dim(ctx)
    metric, key, label, rank_key = _RECEIVABLES[kind]
    by_dim = ctx.tools.run_metric(metric, dims=[dim], filters=filters)
    by_distributor = ctx.tools.run_metric("overdue_total", dims=["distributor_id"], filters=filters)
    ctx.results = [by_dim, by_distributor]
    amount = total(by_dim.rows, key)
    snapshot = d(by_dim.rows[0]["snapshot_date"]) if by_dim.rows else "n/a"
    ranked = sorted(
        (x for x in by_distributor.rows if (x["overdue_usd"] or 0) > 0),
        key=lambda x: (-(x[rank_key] or 0), x["distributor_id"]),  # distributor id breaks ties so the top list is stable
    )[:TOP_DISTRIBUTORS]
    headline = f"{money(amount)} is {label} as of the {snapshot} snapshot (latest available)."
    if ranked:
        lead = ranked[0]
        headline += f" Largest: {lead['distributor_name']} ({lead['distributor_id']}) with {money(lead['overdue_usd'])} overdue, {money(lead['b_90_plus'])} of it 90+ days."
    by_amount = sorted(by_dim.rows, key=lambda x: -(x[key] or 0))
    payload = {
        "intent": "overdue", "headline": headline,
        "numbers": [N(f"{label.capitalize()} (USD)", amount, money(amount), "USD"), N("Snapshot date", snapshot, snapshot)],
        "caveats": ["Snapshot is month end; September runs after close, so 31 Aug 2026 is the latest for every region."],
        "chart": bar_chart(f"{label.capitalize()} by {dim_label(dim)} (USD)", by_amount, dim, key, "USD"),
        "table": {
            "columns": ["Distributor", "Name", "Overdue (USD)", "90+ days", "Disputed"],
            "rows": [[x["distributor_id"], x["distributor_name"], money(x["overdue_usd"]), money(x["b_90_plus"]), money(x["disputed_usd"])] for x in ranked],
        },
        "definition_used": definition_dict(by_dim.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Which scheme credits are pending?", "Which distributors stopped buying?"])
