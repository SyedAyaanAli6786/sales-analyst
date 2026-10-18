"""Optional LLM engine (needs ANTHROPIC_API_KEY). NOT exercised in this repo's tests: it was written without a key.
The model only chooses tools and parameters. Tools are the same scoped, certified tools the offline engine uses, so scope
cannot change. Numbers in the final text are checked against the structured payload; on failure the templated headline is used."""

import json
import os
import time

from access.policy import load_policy, scoped_session
from agent.claim_check import guard
from agent.offline.context import Ctx
from agent.offline.payload import N, definition_dict, finish
from agent.tools import MAX_CALLS, CapExceeded
from metrics import registry as R
from metrics.periods import fq_bounds, fy_bounds
from metrics.registry import QueryFailed, Refusal

MODEL = os.environ.get("ANALYST_MODEL", "claude-sonnet-5-5")  # configurable; check current model ids before changing
SYSTEM = (
    "You are the sales analyst. Answer only by calling the tools. Never compute or recall numbers yourself. "
    "When a sales question is ambiguous show both definitions. If a tool refuses, say why and stop. Answer in the user's language. "
    "Fiscal year runs Oct-Sep; today is 2026-09-30. Forecasts and causal 'why' questions must be routed, with descriptive evidence only."
)

METRICS = [k for k, m in R.R.items() if not m.do_not_use]
FILTERS = ("region_code", "sub_region", "territory_code", "distributor_id", "category")
TOOLS = [
    {
        "name": "get_definition",
        "description": "Definition, owner, date basis and currency rule of a certified metric.",
        "input_schema": {"type": "object", "properties": {"metric": {"type": "string", "enum": METRICS}}, "required": ["metric"]},
    },
    {
        "name": "run_metric",
        "description": "Run a certified metric within the user's scope.",
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "enum": METRICS},
                "dims": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "region_code",
                            "sub_region",
                            "territory_code",
                            "distributor_id",
                            "category",
                            "month",
                            "currency",
                        ],
                    },
                },
                "filters": {"type": "object", "properties": {k: {"type": "string"} for k in FILTERS}},
                "fiscal_year": {"type": "integer"},
                "fiscal_quarter": {"type": "integer", "minimum": 1, "maximum": 4},
            },
            "required": ["metric"],
        },
    },
    {
        "name": "distributor_brief",
        "description": "One-page pre-visit brief for a distributor in scope.",
        "input_schema": {
            "type": "object",
            "properties": {"distributor_id": {"type": "string"}, "lang": {"type": "string", "enum": ["en", "hi", "mr", "pt"]}},
            "required": ["distributor_id"],
        },
    },
    {
        "name": "region_pack",
        "description": "Monday pack for a sub-region in scope.",
        "input_schema": {"type": "object", "properties": {"sub_region": {"type": "string"}}},
    },
    {
        "name": "reconcile",
        "description": "Sales Ops to Finance bridge for a region and period.",
        "input_schema": {
            "type": "object",
            "properties": {
                "region_code": {"type": "string"},
                "fiscal_year": {"type": "integer"},
                "fiscal_quarter": {"type": "integer"},
            },
        },
    },
    {
        "name": "route_to_data_team",
        "description": "Abstain and draft a ticket for the data team.",
        "input_schema": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
    },
]


def _period(a):
    if a.get("fiscal_year") and a.get("fiscal_quarter"):
        return fq_bounds(a["fiscal_year"], a["fiscal_quarter"])
    return fy_bounds(a.get("fiscal_year") or 2026)


def _clean(row):
    return {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in row.items()}


def answer(user_id, question, lang=None):
    import anthropic  # lazy: the offline path never needs it

    t0 = time.time()
    policy = load_policy(user_id)
    session = scoped_session(policy)
    ctx = Ctx(policy, session, question)
    tb = ctx.tools
    client = anthropic.Anthropic()
    msgs = [{"role": "user", "content": question}]
    results, tin, tout, text = [], 0, 0, ""
    for _ in range(MAX_CALLS + 1):
        resp = client.messages.create(model=MODEL, max_tokens=1024, system=SYSTEM, tools=TOOLS, messages=msgs)
        tin += resp.usage.input_tokens
        tout += resp.usage.output_tokens
        msgs.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if b.type == "tool_use"]
        if not calls:
            text = "".join(b.text for b in resp.content if b.type == "text")
            break
        out = []
        for c in calls:
            a = c.input
            try:
                if c.name == "run_metric":
                    r = tb.run_metric(a["metric"], dims=a.get("dims", []), filters=a.get("filters", {}), period=_period(a))
                    results.append(r)
                    payload = {"query_id": r.query_id, "columns": r.columns, "rows": [_clean(x) for x in r.rows[:30]]}
                elif c.name == "get_definition":
                    payload = definition_dict(tb.get_definition(a["metric"]))
                elif c.name == "distributor_brief":
                    payload = {
                        k: v for k, v in tb.distributor_brief(a["distributor_id"], a.get("lang", "en")).items() if k != "queries"
                    }
                elif c.name == "region_pack":
                    payload = {
                        k: v
                        for k, v in tb.region_pack(**({"sub_region": a["sub_region"]} if a.get("sub_region") else {})).items()
                        if k != "queries"
                    }
                elif c.name == "reconcile":
                    r = tb.reconcile(filters={"region_code": a["region_code"]} if a.get("region_code") else {}, period=_period(a))
                    results.append(r)
                    payload = _clean(r.rows[0])
                else:
                    payload = tb.route_to_data_team(question, a.get("reason", ""))
                out.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(payload, default=str)})
            except Refusal as e:
                out.append(
                    {"type": "tool_result", "tool_use_id": c.id, "is_error": True, "content": f"REFUSED: {e.reason} {e.nearest}"}
                )
            except (QueryFailed, CapExceeded) as e:
                out.append({"type": "tool_result", "tool_use_id": c.id, "is_error": True, "content": f"FAILED: {e}"})
        msgs.append({"role": "user", "content": out})
    # Structured payload from the same results the model saw. Numbers never come from the model.
    p = {"status": "answer", "intent": "llm", "headline": "", "numbers": [], "caveats": [], "definition_used": None}
    for r in results:
        for row in r.rows[:6]:
            for k, v in row.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    p["numbers"].append(N(f"{r.metric.name}: {k}", v, f"{v:,.2f}"))
    templated = (
        (f"{results[0].metric.name}: " + "; ".join(n["display"] for n in p["numbers"][:3]))
        if results
        else (text.split("\n")[0] if text else "No answer.")
    )
    p["headline"] = templated
    p = finish(ctx, p, results=results)
    safe, ok, bad = guard(text or templated, p)
    p["headline"] = safe
    if not ok:
        p["caveats"].append(
            f"Model wording contained numbers not in the data ({', '.join(bad)}); showing the templated sentence instead."
        )
    p.update(
        {
            "engine": "llm",
            "latency_s": round(time.time() - t0, 3),
            "question": question,
            "user_id": user_id,
            "cost_usd": None,
            "tokens": {"in": tin, "out": tout},
        }
    )  # cost: apply current pricing when a key is available; not hard-coded
    return p
