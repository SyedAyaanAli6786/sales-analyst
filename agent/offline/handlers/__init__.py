"""Intent -> handler. To add an intent: write the handler in the right module and register it here and in `intents.RULES`."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from agent.offline.handlers import abstain, channel, receivables, reporting, returns, sales

HANDLERS: dict[str, Callable] = {
    "sales": sales.sales,
    "net": sales.net,
    "target": sales.target,
    "top": sales.top_distributors,
    "product": sales.product,
    "packs": sales.packs,
    "returns": returns.returns,
    "credits": receivables.credits,
    "overdue": receivables.overdue,
    "ninety": partial(receivables.overdue, kind="ninety"),
    "outstanding": partial(receivables.overdue, kind="outstanding"),
    "disputed": partial(receivables.overdue, kind="disputed"),
    "stopped": channel.stopped,
    "gap": channel.stock_gap,
    "scans": channel.dealers_not_scanning,
    "reconcile": reporting.reconcile,
    "define": reporting.define,
    "weather": reporting.weather,
    "brief": reporting.brief,
    "pack": reporting.pack,
    "forecast": abstain.forecast,
    "why": abstain.why,
    "outside": abstain.outside_data,
}
