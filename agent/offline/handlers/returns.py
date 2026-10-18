"""Handler for return-rate questions. Finance and Sales Ops measure different things, so both are always shown."""

from __future__ import annotations

import re

from agent.fmt import money, pct
from agent.offline.context import Ctx
from agent.offline.payload import N, bar_chart, clarification, definition_dict, dim_label, finish, scope_dim, scope_filters, total
from agent.tools import CapExceeded
from metrics import registry as R
from metrics.periods import SEASONS, Period, season_window
from metrics.registry import Params

FINANCE_VS_OPS = "Finance and Sales Ops use different bases (value in the period vs packs from a season's orders), so the two rates differ. Both are shown."
WORST_SUB_REGION = "BR-South"  # shown with and without, because one sub-region drives the group rate


def latest_season(region: str, names: list | None = None) -> Period:
    """The most recent season of `region` that has finished by the region's data end (Brazil: the main season)."""
    data_end = R.data_end(region)
    names = names or (["main"] if region == "BR" else list(SEASONS[region]))
    best = None
    for name in names:
        for year in (data_end.year - 1, data_end.year):
            window = season_window(region, name, year)
            if window.end <= data_end and (best is None or window.end > best.end):
                best = window
    return best


def _ask_which_season(ctx: Ctx, region: str) -> dict:
    choices = [
        {"label": f"{name} season ({season_window(region, name, 2025).label})", "question": f"{ctx.q} ({name} season)"}
        for name in SEASONS[region]
    ]
    return clarification(ctx, f"{region} has more than one season. Which one do you mean?", choices)


def _needs_season_choice(ctx: Ctx, regions: list) -> bool:
    ambiguous = len(regions) == 1 and len(SEASONS[regions[0]]) > 1
    return bool(re.search(r"\bseason", ctx.ql)) and ctx.ent.season is None and ambiguous and ctx.period is None


def _sales_ops_rates(ctx: Ctx, regions: list, filters: dict, dim: str) -> tuple:
    """Sales Ops return rates for each region's latest season: (overall for one region | None, rows by dim)."""
    season_names = [ctx.ent.season] if ctx.ent.season else None
    overall = None
    if len(regions) == 1:
        window = latest_season(regions[0], season_names)
        total_result = ctx.tools.run_metric("return_rate_salesops", dims=[], filters=filters, period=window)
        ctx.results.append(total_result)
        if total_result.rows and total_result.rows[0]["return_rate"] is not None:
            overall = (total_result.rows[0]["return_rate"], window.label)
    rows = []
    for region in regions:
        window = latest_season(region, season_names)
        region_filters = {**filters, "region_code": region} if "region_code" not in filters and len(regions) > 1 else filters
        try:
            result = ctx.tools.run_metric("return_rate_salesops", dims=[dim], filters=region_filters, period=window)
        except CapExceeded:
            break
        ctx.results.append(result)
        rows += [{**r, "_season": window.label} for r in result.rows]
    return overall, rows


def _alternative(ctx: Ctx, regions: list, dim: str, overall, ops_rows: list) -> dict:
    numbers = []
    if overall:
        where = ctx.ent.sub_region or ctx.ent.territory or ctx.ent.region or regions[0]
        numbers.append(N(f"Return rate, Sales Ops, {where} ({overall[1]})", overall[0], pct(overall[0]), "%"))
    elif ops_rows and len(ops_rows) <= 3:
        numbers += [
            N(f"Return rate, Sales Ops, {r[dim]} ({r['_season']})", r["return_rate"], pct(r["return_rate"]), "%")
            for r in ops_rows
        ]
    elif ops_rows:
        top = max(ops_rows, key=lambda r: r["return_rate"] or 0)
        numbers.append(
            N(f"Highest Sales Ops return rate: {top[dim]} ({top['_season']})", top["return_rate"], pct(top["return_rate"]), "%")
        )
    return {
        "headline": "Sales Ops: packs returned from the season's orders / packs sold in that season",
        "numbers": numbers,
        "definition": definition_dict(R.get("return_rate_salesops")),
    }


def returns(ctx: Ctx) -> dict:
    per = ctx.use_period()
    filters = scope_filters(ctx)
    dim = "sub_region" if scope_dim(ctx) in ("region_code", "sub_region") else scope_dim(ctx)
    if dim == "distributor_id" and not ctx.ent.distributor:
        dim = "territory_code"
    finance = ctx.tools.run_metric("return_rate_finance", dims=[dim], filters=filters, period=per)
    regions = R.touched_regions(ctx.policy, Params("x", filters=filters))
    if _needs_season_choice(ctx, regions):
        return _ask_which_season(ctx, regions[0])

    overall, ops_rows = _sales_ops_rates(ctx, regions, filters, dim)
    ctx.results = [finance, *ctx.results]

    returned, gross = total(finance.rows, "returns_usd"), total(finance.rows, "gross_usd")
    rate = returned / gross if gross else None
    ops_by_key = {r[dim]: r for r in ops_rows}
    ranked = sorted(finance.rows, key=lambda r: -(r["return_rate"] or 0))
    table = []
    for r in ranked:
        ops = ops_by_key.get(r[dim])
        table.append(
            [
                r[dim],
                pct(r["return_rate"]),
                money(r["returns_usd"]),
                pct(ops["return_rate"]) if ops else "n/a",
                ops["_season"] if ops else "",
            ]
        )

    headline = (
        f"{per.label} return rate is {pct(rate)} on the Finance basis ({money(returned)} credited against {money(gross)} gross)"
    )
    if ranked and len(ranked) > 1:
        headline += f"; highest is {ranked[0][dim]} at {pct(ranked[0]['return_rate'])}"
    headline += "."

    caveats = [FINANCE_VS_OPS]
    if len(finance.rows) > 2 and any(r[dim] == WORST_SUB_REGION for r in finance.rows):
        others = [r for r in finance.rows if r[dim] != WORST_SUB_REGION]
        if others:
            without = total(others, "returns_usd") / total(others, "gross_usd")
            caveats.append(
                f"Excluding {WORST_SUB_REGION} the Finance return rate is {pct(without, 2)}; including it, {pct(rate, 2)}."
            )

    payload = {
        "intent": "returns", "headline": headline,
        "numbers": [N("Return rate, Finance (returns credited / gross, USD)", rate, pct(rate), "%"), N("Returns credited", returned, money(returned), "USD")],
        "caveats": caveats,
        "chart": bar_chart(f"Return rate by {dim_label(dim)}, {per.label} (Finance)", ranked, dim, "return_rate", "%"),
        "table": {"columns": [dim, "Finance rate", "Returns credited (USD)", "Sales Ops rate", "Season used"], "rows": table},
        "definition_used": definition_dict(finance.metric),
        "alternative_definition": _alternative(ctx, regions, dim, overall, ops_rows),
    }  # fmt: skip
    return finish(ctx, payload, followups=["Which distributors show a stock gap signal?", "Why did Brazil South fall?"])
