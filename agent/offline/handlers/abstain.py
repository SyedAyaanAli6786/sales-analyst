"""Handlers for questions the analyst declines: forecasts, causes, data it does not hold, other languages, the unrecognised.

Each one drafts (never sends) a data-team ticket and says plainly what it can offer instead.
"""

from __future__ import annotations

from agent.fmt import money, pct
from agent.offline.context import Ctx
from agent.offline.payload import N, abstention, definition_dict, finish, scope_filters
from agent.tools import CapExceeded
from metrics.periods import fy_bounds
from metrics.registry import Refusal


def forecast(ctx: Ctx) -> dict:
    return abstention(
        ctx, "forecast",
        "I can't forecast. Forecasting is out of scope for this version, and a made-up projection would look more certain than it is.",
        reason="forecast",
        why="Forecasting is deferred in v1; the analyst reports what has happened, with definitions, and does not predict.",
        tried="No metric run; intent matched as a forecast request.",
        caveats=["What I can show: the year-to-date position and the same period last year, with the definition used."],
        followups=[f"Show target achievement for {ctx.ent.territory or ctx.ent.sub_region or 'my scope'}", "Show net sales this year"],
    )  # fmt: skip


def outside_data(ctx: Ctx) -> dict:
    return abstention(
        ctx, "outside",
        "That is outside the sales data I can see, so I won't guess. I have drafted a request for the data team.",
        reason="outside data",
        why="The question is about data the sales warehouse does not hold (HR, competitors or other business units).",
        tried="No metric matches.",
        followups=["Show net sales this year", "Which distributors stopped buying?"],
    )  # fmt: skip


def unsupported_language(ctx: Ctx) -> dict:
    return abstention(
        ctx, "language",
        "The offline engine understands English questions only. The pre-visit brief is available in Hindi, Marathi and Portuguese, "
        "and the LLM engine answers in your language.",
        reason="language",
        why="The offline engine answers English questions only. The LLM engine answers in the user's language.",
        tried="Language detection only.",
        caveats=["Translations of the brief need native-speaker review."],
        followups=["Open the pre-visit brief", "Show net sales this year"],
    )  # fmt: skip


def unknown(ctx: Ctx) -> dict:
    return abstention(
        ctx, "unknown",
        "I could not map that to a certified metric. I would rather route it than guess.",
        reason="no matching metric",
        why="The question did not match a certified metric.",
        tried="Intent parser: no match.",
        caveats=["Try: sales, net sales, returns, target achievement, overdue, pending credits, stopped buying, stock gap, or a distributor brief."],
        followups=["Show net sales this year", "Who is overdue?"],
    )  # fmt: skip


def why(ctx: Ctx) -> dict:
    """A 'why' question: show the descriptive evidence (net sales and return rate, this year vs last), claim no cause."""
    per = fy_bounds(2026)  # fixed comparison: FY2026 against FY2025, whatever period was asked
    ctx.period_label = per.label
    filters = scope_filters(ctx)
    numbers, evidence = [], []
    try:
        now, before = ctx.tools.compare_periods("net_sales_finance", per, filters=filters)
        ctx.results += [now, before]
        net_now, net_before = now.rows[0]["net_usd"], before.rows[0]["net_usd"]
        change = net_now / net_before - 1
        numbers += [N("Net sales FY2026", net_now, money(net_now), "USD"), N("Net sales FY2025", net_before, money(net_before), "USD"),
                    N("Change", change, f"{change * 100:+.1f}%", "%")]  # fmt: skip
        evidence.append(f"net sales {money(net_now)} vs {money(net_before)} ({change * 100:+.1f}%)")
        rate_now = ctx.tools.run_metric("return_rate_finance", filters=filters, period=per)
        rate_before = ctx.tools.run_metric("return_rate_finance", filters=filters, period=fy_bounds(2025))
        ctx.results += [rate_now, rate_before]
        r_now, r_before = rate_now.rows[0]["return_rate"], rate_before.rows[0]["return_rate"]
        numbers += [
            N("Return rate FY2026 (Finance)", r_now, pct(r_now), "%"),
            N("Return rate FY2025 (Finance)", r_before, pct(r_before), "%"),
        ]
        evidence.append(f"return rate {pct(r_now)} vs {pct(r_before)}")
    except (Refusal, CapExceeded) as e:
        ctx.extra_caveats.append(str(e))
    headline = ("Here is what the data shows, not why it happened: " + "; ".join(evidence) + ".") if evidence else (
        "I can show descriptive evidence only; none was available in your scope.")  # fmt: skip
    ticket = ctx.tools.route_to_data_team(
        ctx.q,
        "Causal question: descriptive evidence given; a cause needs an analyst-led study.",
        "net sales and return rate, FY2026 vs FY2025",
    )
    payload = {
        "status": "answer", "intent": "why", "headline": headline, "numbers": numbers,
        "caveats": ["The analyst does not answer causal 'why' questions. Rainfall, loading, returns and demand are all associated in the data, "
                    "but two seasons of history cannot separate them, so no cause is claimed."],
        "definition_used": definition_dict(ctx.results[0].metric) if ctx.results else None,
        "route": {"ticket": ticket, "reason": "causal"},
    }  # fmt: skip
    return finish(
        ctx, payload, followups=["Which distributors show a stock gap signal?", "Show rainfall vs normal in Nov-Dec 2025"]
    )
