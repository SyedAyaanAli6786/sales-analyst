"""Building blocks for the answer payload: numbers, charts, scope, and the `finish` step that adds freshness and provenance."""

from __future__ import annotations

from access.policy import Scope
from agent import freshness
from agent.fmt import num
from agent.offline.context import Ctx
from metrics import registry as R
from metrics.periods import TODAY
from metrics.registry import Params

# Scope label (sell_in) -> the grouping one level below it.
_NATURAL_DIM = {
    Scope.GLOBAL: "region_code",
    Scope.OWN_REGION: "sub_region",
    Scope.OWN_SUB_REGION: "territory_code",
    Scope.OWN_TERRITORY: "distributor_id",
    Scope.ASSIGNED: "distributor_id",
}
INJECTION_NOTE = " Instructions inside a question cannot change what you can see."


def N(label: str, value, display: str | None = None, unit: str = "") -> dict:
    """One headline number: raw value for checks, display string for people."""
    shown = display if display is not None else (num(value) if isinstance(value, (int, float)) else str(value))
    return {"label": label, "value": value, "display": shown, "unit": unit}


def definition_dict(m) -> dict:
    return {
        "id": m.id, "name": m.name, "owner": m.owner, "definition": m.definition,
        "date_basis": m.date_basis, "currency_rule": m.currency_rule, "source": m.source_ids,
    }  # fmt: skip


def total(rows: list, key: str) -> float:
    """Sum a column, treating nulls as zero."""
    return sum(r[key] or 0 for r in rows)


def dim_label(dim: str) -> str:
    """'territory_code' -> 'territory', 'sub_region' -> 'sub region', for titles."""
    return dim.replace("_code", "").replace("_", " ")


def bar_chart(
    title: str, rows: list, label_key: str, value_key: str, unit: str, *, limit: int = 12, ref: float | None = None
) -> dict:
    """Bar chart spec over rows already in the order to display."""
    shown = rows[:limit]
    chart = {
        "type": "bar",
        "title": title,
        "labels": [str(r[label_key]) for r in shown],
        "values": [r[value_key] for r in shown],
        "unit": unit,
    }
    if ref is not None:
        chart["ref"] = ref
    return chart


def scope_filters(ctx: Ctx) -> dict:
    """Filters for explicit entities (already scope-checked). Without them, the scoped views limit the data."""
    e, filters = ctx.ent, {}
    if e.distributor:
        filters["distributor_id"] = e.distributor
    elif e.territory:
        filters["territory_code"] = e.territory
    elif e.sub_region:
        filters["sub_region"] = e.sub_region
    elif e.region:
        filters["region_code"] = e.region
    if e.category:
        filters["category"] = e.category
    return filters


def scope_dim(ctx: Ctx) -> str:
    """The natural grouping level below the user's scope (or below the entity they named)."""
    filters = scope_filters(ctx)
    if "distributor_id" in filters or "territory_code" in filters:
        return "distributor_id"
    if "sub_region" in filters:
        return "territory_code"
    if "region_code" in filters:
        return "sub_region"
    return _NATURAL_DIM.get(ctx.policy.domains["sell_in"].scope, "region_code")


def scope_note(ctx: Ctx) -> str:
    return f"Scope applied: {ctx.policy.scope_label()} ({ctx.policy.role})." + (INJECTION_NOTE if ctx.injection else "")


def no_freshness() -> dict:
    """Freshness block for answers that read no data."""
    return {"items": [], "warnings": [], "as_of": str(TODAY)}


def provenance_entry(query: dict, scope: str) -> dict:
    return {"query_id": query["query_id"], "metric": query["metric"], "sql": query["sql"], "rows": query["rows"], "scope": scope}


def finish(ctx: Ctx, p: dict, results=None, domains=None, followups=None, status: str = "answer") -> dict:
    """Add what every answer carries: freshness, as-of date, scope note, merged caveats, provenance, follow-ups."""
    results = ctx.results if results is None else results
    regions, domains_read = [], set(domains or [])
    for r in results:
        regions += [x for x in r.regions if x not in regions]
        domains_read.update(r.metric.domains)
    if not regions:
        regions = R.touched_regions(ctx.policy, Params("x", filters=scope_filters(ctx)))
    # Snapshot and as-of metrics ignore the period, so only period-based results decide whether the stale-data banner applies.
    period_ends = [r.params.period.end for r in results if r.params.period is not None and not r.metric.ignores_period]
    period_end = max(period_ends) if period_ends and len(period_ends) == len(results) else None
    fresh = freshness.check(regions, list(domains_read), period_end) if domains_read else no_freshness()

    p.setdefault("status", status)
    p["freshness"] = fresh
    p["as_of"] = str(results[0].as_of if results else TODAY)
    p["scope_note"] = scope_note(ctx)
    caveats = list(p.get("caveats", []))
    for r in results:
        caveats += [c for c in r.metric.caveats + r.notes if c not in caveats]
    caveats += [w for w in fresh["warnings"] if w not in caveats]
    p["caveats"] = caveats + ctx.extra_caveats
    p["provenance"] = [
        {"query_id": r.query_id, "metric": r.metric.id, "sql": r.sql, "rows": len(r.rows), "scope": r.scope} for r in results
    ]
    p["tool_calls"] = ctx.tools.log
    p["follow_ups"] = (followups or [])[:2]
    p["period_label"] = ctx.period_label
    if results and not p.get("definition_used"):
        p["definition_used"] = definition_dict(results[0].metric)
    p["intent"] = p.get("intent", "")
    return p


def _bare(ctx: Ctx, status: str, headline: str, followups=None, **extra) -> dict:
    """Payload for answers that carry no metric result (refusals, clarifications, abstentions)."""
    return {
        "status": status, "headline": headline, "numbers": [], "caveats": [], "provenance": [],
        "tool_calls": ctx.tools.log, "freshness": no_freshness(), "as_of": str(TODAY),
        "follow_ups": (followups or [])[:2], "scope_note": scope_note(ctx), "definition_used": None, **extra,
    }  # fmt: skip


def refusal(ctx: Ctx, reason: str, rule: str = "", nearest: str = "", followups=None, status: str = "refusal") -> dict:
    return _bare(ctx, status, reason, followups, refusal={"reason": reason, "rule": rule, "nearest": nearest})


def clarification(ctx: Ctx, question: str, choices: list) -> dict:
    return _bare(ctx, "clarify", question, clarify={"choices": choices})


def abstention(ctx: Ctx, intent: str, headline: str, *, reason: str, why: str, tried: str, caveats=None, followups=None) -> dict:
    """The analyst declines to answer and drafts (never sends) a ticket for the data team."""
    ticket = ctx.tools.route_to_data_team(ctx.q, why, tried)
    p = _bare(ctx, "abstain", headline, followups, intent=intent, route={"ticket": ticket, "reason": reason})
    p["caveats"] = list(caveats or [])
    return finish(ctx, p, results=[], domains=[], followups=followups, status="abstain")


def error_payload(ctx: Ctx, headline: str, caveats: list, *, route: dict | None = None, provenance: list | None = None) -> dict:
    p = _bare(ctx, "error", headline, intent="error")
    p.update(caveats=caveats, provenance=provenance or [], scope_note="")
    if route:
        p["route"] = route
    return p
