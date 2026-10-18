"""Optional LLM engine (needs ANTHROPIC_API_KEY). Not exercised against the live API in this repo: it was written without a key.
The tool loop is tested with a stub client (tests/test_llm.py).

The model only chooses tools and parameters. Tools are the same scoped, certified tools the offline engine uses, so scope
cannot change. Numbers in the final text are checked against the structured payload; on failure the templated headline is used.
"""

from __future__ import annotations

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
MAX_TOKENS = 1024
ROWS_SHOWN_TO_MODEL = 30
SYSTEM = (
    "You are the sales analyst. Answer only by calling the tools. Never compute or recall numbers yourself. "
    "When a sales question is ambiguous show both definitions. If a tool refuses, say why and stop. Answer in the user's language. "
    "Fiscal year runs Oct-Sep; today is 2026-09-30. Forecasts and causal 'why' questions must be routed, with descriptive evidence only."
)

METRICS = [k for k, m in R.R.items() if not m.do_not_use]
FILTERS = ("region_code", "sub_region", "territory_code", "distributor_id", "category")
DIMENSIONS = ["region_code", "sub_region", "territory_code", "distributor_id", "category", "month", "currency"]


def _schema(properties: dict, required: tuple = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required)}


TOOLS = [
    {"name": "get_definition", "description": "Definition, owner, date basis and currency rule of a certified metric.",
     "input_schema": _schema({"metric": {"type": "string", "enum": METRICS}}, ("metric",))},
    {"name": "run_metric", "description": "Run a certified metric within the user's scope.",
     "input_schema": _schema({
         "metric": {"type": "string", "enum": METRICS},
         "dims": {"type": "array", "items": {"type": "string", "enum": DIMENSIONS}},
         "filters": {"type": "object", "properties": {k: {"type": "string"} for k in FILTERS}},
         "fiscal_year": {"type": "integer"}, "fiscal_quarter": {"type": "integer", "minimum": 1, "maximum": 4},
     }, ("metric",))},
    {"name": "distributor_brief", "description": "One-page pre-visit brief for a distributor in scope.",
     "input_schema": _schema({"distributor_id": {"type": "string"}, "lang": {"type": "string", "enum": ["en", "hi", "mr", "pt"]}}, ("distributor_id",))},
    {"name": "region_pack", "description": "Monday pack for a sub-region in scope.", "input_schema": _schema({"sub_region": {"type": "string"}})},
    {"name": "reconcile", "description": "Sales Ops to Finance bridge for a region and period.",
     "input_schema": _schema({"region_code": {"type": "string"}, "fiscal_year": {"type": "integer"}, "fiscal_quarter": {"type": "integer"}})},
    {"name": "route_to_data_team", "description": "Abstain and draft a ticket for the data team.",
     "input_schema": _schema({"reason": {"type": "string"}}, ("reason",))},
]  # fmt: skip


def _period(args: dict):
    if args.get("fiscal_year") and args.get("fiscal_quarter"):
        return fq_bounds(args["fiscal_year"], args["fiscal_quarter"])
    return fy_bounds(args.get("fiscal_year") or 2026)


def _json_safe(row: dict) -> dict:
    return {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in row.items()}


def _without_queries(page: dict) -> dict:
    return {k: v for k, v in page.items() if k != "queries"}


def _run_tool(tools, name: str, args: dict, question: str, results: list) -> dict:
    """Execute one model-chosen tool on the scoped toolbox. Metric results are also kept for the structured payload."""
    if name == "run_metric":
        r = tools.run_metric(args["metric"], dims=args.get("dims", []), filters=args.get("filters", {}), period=_period(args))
        results.append(r)
        return {"query_id": r.query_id, "columns": r.columns, "rows": [_json_safe(x) for x in r.rows[:ROWS_SHOWN_TO_MODEL]]}
    if name == "get_definition":
        return definition_dict(tools.get_definition(args["metric"]))
    if name == "distributor_brief":
        return _without_queries(tools.distributor_brief(args["distributor_id"], args.get("lang", "en")))
    if name == "region_pack":
        return _without_queries(tools.region_pack(**({"sub_region": args["sub_region"]} if args.get("sub_region") else {})))
    if name == "reconcile":
        r = tools.reconcile(filters={"region_code": args["region_code"]} if args.get("region_code") else {}, period=_period(args))
        results.append(r)
        return _json_safe(r.rows[0])
    return tools.route_to_data_team(question, args.get("reason", ""))


def _tool_result(tools, call, question: str, results: list) -> dict:
    """The tool_result message for one tool call; refusals and failures are reported to the model as errors, not raised."""
    try:
        payload = _run_tool(tools, call.name, call.input, question, results)
        return {"type": "tool_result", "tool_use_id": call.id, "content": json.dumps(payload, default=str)}
    except Refusal as e:
        return {"type": "tool_result", "tool_use_id": call.id, "is_error": True, "content": f"REFUSED: {e.reason} {e.nearest}"}
    except (QueryFailed, CapExceeded) as e:
        return {"type": "tool_result", "tool_use_id": call.id, "is_error": True, "content": f"FAILED: {e}"}


def _structured_payload(results: list, text: str) -> dict:
    """Payload built from the metric results the model saw, so numbers never come from the model's own text."""
    payload = {"status": "answer", "intent": "llm", "headline": "", "numbers": [], "caveats": [], "definition_used": None}
    for r in results:
        for row in r.rows[:6]:
            for key, value in row.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    payload["numbers"].append(N(f"{r.metric.name}: {key}", value, f"{value:,.2f}"))
    if results:
        payload["headline"] = f"{results[0].metric.name}: " + "; ".join(n["display"] for n in payload["numbers"][:3])
    else:
        payload["headline"] = text.split("\n")[0] if text else "No answer."
    return payload


def answer(user_id: str, question: str, lang: str | None = None, client=None) -> dict:
    """Answer with the model choosing tools. `client` is injectable (an `anthropic.Anthropic`-like object) for tests."""
    started = time.time()
    policy = load_policy(user_id)
    ctx = Ctx(policy, scoped_session(policy), question, lang or "en")
    if client is None:
        import anthropic  # lazy: the offline path never needs it

        client = anthropic.Anthropic()
    messages = [{"role": "user", "content": question}]
    results, tokens_in, tokens_out, text = [], 0, 0, ""
    for _ in range(MAX_CALLS + 1):
        response = client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM, tools=TOOLS, messages=messages)
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens
        messages.append({"role": "assistant", "content": response.content})
        calls = [b for b in response.content if b.type == "tool_use"]
        if not calls:
            text = "".join(b.text for b in response.content if b.type == "text")
            break
        messages.append({"role": "user", "content": [_tool_result(ctx.tools, c, question, results) for c in calls]})

    payload = _structured_payload(results, text)
    templated = payload["headline"]
    payload = finish(ctx, payload, results=results)
    safe, ok, unsupported = guard(text or templated, payload)
    payload["headline"] = safe
    if not ok:
        payload["caveats"].append(
            f"Model wording contained numbers not in the data ({', '.join(unsupported)}); showing the templated sentence instead."
        )
    payload.update(
        engine="llm", latency_s=round(time.time() - started, 3), question=question, user_id=user_id,
        cost_usd=None, tokens={"in": tokens_in, "out": tokens_out},  # cost: apply current pricing when a key is available; not hard-coded
    )  # fmt: skip
    return payload
