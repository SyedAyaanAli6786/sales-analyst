"""Handlers for the distribution channel: distributors who stopped buying, the stock-gap screen, dealers who stopped scanning."""

from __future__ import annotations

from agent.fmt import num
from agent.offline.context import Ctx
from agent.offline.payload import N, bar_chart, definition_dict, finish, scope_filters
from metrics.thresholds import DEALER_SCAN_GAP_DAYS, GAP_FLAG_THRESHOLD, STOPPED_BUYING_DAYS

MAX_TABLE_ROWS = 25


def stopped(ctx: Ctx) -> dict:
    result = ctx.tools.run_metric("stopped_buying", filters=scope_filters(ctx))
    ctx.results = [result]
    rows = result.rows
    where = ctx.ent.narrowest() or ctx.policy.scope_label()
    if rows:
        headline = (
            f"{len(rows)} distributors have stopped buying in {where}: no order for {STOPPED_BUYING_DAYS}+ days "
            "although they ordered in the same window last year."
        )
    else:
        headline = (
            f"No distributor in {where} meets the stopped-buying rule ({STOPPED_BUYING_DAYS}+ days without an order "
            "after ordering in the same window last year)."
        )
    payload = {
        "intent": "stopped", "headline": headline, "numbers": [N("Distributors stopped buying", len(rows), num(len(rows)))],
        "caveats": ["A gap is compared with the distributor's own prior-year buying window, so a normal off-season is not flagged."],
        "table": {
            "columns": ["Distributor", "Name", "Territory", "Last order", "Days since", "Packs same window last year"],
            "rows": [
                [x["distributor_id"], x["distributor_name"], x["territory_code"], str(x["last_order_date"]), num(x["days_since_order"]), num(x["prior_year_window_packs"])]
                for x in rows
            ],
        },
        "definition_used": definition_dict(result.metric),
        "chart": None,
    }  # fmt: skip
    example = rows[0]["distributor_id"] if rows else None
    return finish(
        ctx, payload, followups=([f"Brief me on {example}"] if example else []) + ["Which distributors show a stock gap signal?"]
    )


def stock_gap(ctx: Ctx) -> dict:
    result = ctx.tools.run_metric("channel_stock_gap_index", dims=["distributor_id"], filters=scope_filters(ctx))
    ctx.results = [result]
    flagged = [x for x in result.rows if x["gap_index"] is not None and x["gap_index"] >= GAP_FLAG_THRESHOLD]
    if flagged:
        headline = (
            f"{len(flagged)} distributors are flagged by the stock gap index ({GAP_FLAG_THRESHOLD} or more): "
            "sell-in is rising faster than dealer scans against the same weeks last year."
        )
    else:
        headline = "No distributor is flagged by the stock gap index in this scope."
    payload = {
        "intent": "gap", "headline": headline, "numbers": [N("Distributors flagged", len(flagged), num(len(flagged)))],
        "caveats": [
            "Screening signal, not a prediction. Tested once, on Brazil in Oct 2025 (one event, threshold chosen after seeing the data). "
            "It makes a pattern visible; it does not prove stock will come back."
        ],
        "table": {
            "columns": ["Distributor", "Name", "Index", "Sell-in vs last year", "Scans vs last year"],
            "rows": [
                [x["distributor_id"], x["distributor_name"], f"{x['gap_index']:.1f}", f"{(x['sellin_ratio'] - 1) * 100:+.0f}%", f"{(x['scans_ratio'] - 1) * 100:+.0f}%"]
                for x in flagged[:MAX_TABLE_ROWS]
            ],
        },
        "chart": bar_chart(f"Stock gap index (flag at {GAP_FLAG_THRESHOLD})", flagged, "distributor_id", "gap_index", "x", ref=GAP_FLAG_THRESHOLD) if flagged else None,
        "definition_used": definition_dict(result.metric),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Show the Monday pack", "Which distributors stopped buying?"])


def dealers_not_scanning(ctx: Ctx) -> dict:
    result = ctx.tools.run_metric("dealers_not_scanning", filters=scope_filters(ctx))
    ctx.results = [result]
    rows = result.rows
    payload = {
        "intent": "scans", "headline": f"{len(rows)} enrolled dealers have not scanned for {DEALER_SCAN_GAP_DAYS}+ days.",
        "numbers": [N("Dealers not scanning", len(rows), num(len(rows)))],
        "caveats": [
            "Only enrolled dealers scan, and enrolment differs by region (NA 78%, BR 65%, EU 62%, IN 27%). "
            "Compare a dealer or distributor with itself over time, not with others."
        ],
        "table": {
            "columns": ["Dealer", "Name", "Distributor", "Last scan"],
            "rows": [[x["dealer_id"], x["dealer_name"], x["distributor_id"], str(x["last_scan"])] for x in rows[:MAX_TABLE_ROWS]],
        },
        "definition_used": definition_dict(result.metric),
        "chart": None,
    }  # fmt: skip
    return finish(ctx, payload, followups=["Which distributors show a stock gap signal?", "Which distributors stopped buying?"])
